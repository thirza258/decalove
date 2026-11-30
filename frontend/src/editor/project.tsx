/**
 * One open project: its state, undo history, autosave and recovery.
 *
 * Local-first, like the writing studio: every change is applied here at once, kept as an
 * undo point, cached for crash recovery, and saved to the server shortly after typing
 * stops. Saves are compare-and-swap on the revision, so an agent's change or another tab
 * is noticed rather than overwritten.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { EditorError, editorApi } from "./api";
import type { Head, ProjectRecord } from "./api";
import { isProject } from "./model";
import type { Issue, Project, Stats } from "./model";
import { ProjectContext } from "./projectContext";
import type { ProjectContextValue, Recovery, SaveStatus } from "./projectContext";
import { recoveryKey, rememberProject, summary } from "./recent";

// -- the provider ----------------------------------------------------------------------

interface Live {
  data: Project | null;
  revision: number;
  dirty: boolean;
  saving: Promise<boolean> | null;
  loaded: boolean;
}

const HISTORY_LIMIT = 200;
const SAVE_DELAY = 800;

export function ProjectProvider({ id, children, fallback }: { id: string; children: ReactNode; fallback?: ReactNode }) {
  const [project, setProject] = useState<Project | null>(null);
  const [revision, setRevision] = useState(0);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [status, setStatus] = useState<SaveStatus>("loading");
  const [error, setError] = useState("");
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [temporary, setTemporary] = useState(false);
  const [head, setHead] = useState<Head | null>(null);
  const [notice, setNotice] = useState("");
  const [recovery, setRecovery] = useState<Recovery | null>(null);
  // Undo history lives in a ref: React may replay state updaters, and an undo must not.
  const history = useRef<{ past: Project[]; future: Project[] }>({ past: [], future: [] });
  const [historyTick, setHistoryTick] = useState(0);
  const live = useRef<Live>({ data: null, revision: 0, dirty: false, saving: null, loaded: false });
  const group = useRef<{ key: string; at: number }>({ key: "", at: 0 });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retry = useRef(0);
  const mounted = useRef(true);

  const cache = useCallback(() => {
    const state = live.current;
    try {
      if (state.dirty && state.data) {
        localStorage.setItem(recoveryKey(id), JSON.stringify({ data: state.data, revision: state.revision, savedAt: new Date().toISOString() }));
      } else {
        localStorage.removeItem(recoveryKey(id));
      }
    } catch { /* too large for browser storage: the server copy still saves */ }
  }, [id]);

  const save = useCallback(async (): Promise<boolean> => {
    const state = live.current;
    if (state.saving) return state.saving;
    if (!state.dirty || !state.data || !state.loaded) return !state.dirty;
    const attempt = (async () => {
      try {
        while (state.dirty && state.data) {
          const snapshot = state.data;
          if (mounted.current) setStatus("saving");
          const saved = await editorApi.save(id, state.revision, snapshot);
          state.revision = saved.revision;
          state.dirty = state.data !== snapshot;
          if (mounted.current) {
            setRevision(saved.revision); setIssues(saved.issues); setStats(saved.stats);
            setTemporary(saved.storage !== "mongo");
          }
          rememberProject(summary(snapshot, saved.stats, id));
        }
        retry.current = 0;
        cache();
        if (mounted.current) { setStatus("saved"); setSavedAt(Date.now()); setError(""); }
        return true;
      } catch (failure) {
        const message = failure instanceof Error ? failure.message : "Saving failed.";
        if (failure instanceof EditorError && failure.status === 409) {
          if (mounted.current) { setStatus("conflict"); setError(message); }
        } else if (failure instanceof EditorError && failure.status === 422) {
          if (mounted.current) { setStatus("error"); setError(message); }
        } else {
          if (mounted.current) { setStatus("offline"); setError(message); }
          // Keep trying with a growing pause; the edits stay in this browser meanwhile.
          retry.current = Math.min(retry.current + 1, 6);
          if (timer.current) clearTimeout(timer.current);
          timer.current = setTimeout(() => { void save(); }, 2500 * retry.current);
        }
        return false;
      } finally {
        state.saving = null;
      }
    })();
    state.saving = attempt;
    return attempt;
  }, [cache, id]);

  const schedule = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => { void save(); }, SAVE_DELAY);
  }, [save]);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const record = await editorApi.open(id, signal);
      if (!mounted.current) return;
      live.current = { data: record.data, revision: record.revision, dirty: false, saving: null, loaded: true };
      setProject(record.data); setRevision(record.revision); setIssues(record.issues); setStats(record.stats);
      setTemporary(record.storage !== "mongo"); setStatus("saved"); setError(""); setSavedAt(null);
      history.current = { past: [], future: [] };
      setHistoryTick((t) => t + 1);
      rememberProject(summary(record.data, record.stats, id));
      try {
        const cached = JSON.parse(localStorage.getItem(recoveryKey(id)) ?? "null") as Recovery | null;
        if (cached && isProject(cached.data) && JSON.stringify(cached.data) !== JSON.stringify(record.data)) setRecovery(cached);
        else localStorage.removeItem(recoveryKey(id));
      } catch { /* an unreadable recovery copy is no recovery copy */ }
    } catch (failure) {
      if (signal?.aborted || !mounted.current) return;
      setStatus("error");
      setError(failure instanceof Error ? failure.message : "The project could not be opened.");
    }
  }, [id]);

  useEffect(() => {
    mounted.current = true;
    const abort = new AbortController();
    void load(abort.signal);
    const warn = (event: BeforeUnloadEvent) => {
      if (live.current.dirty) { event.preventDefault(); event.returnValue = ""; }
    };
    window.addEventListener("beforeunload", warn);
    const pending = timer;
    return () => {
      mounted.current = false;
      abort.abort();
      window.removeEventListener("beforeunload", warn);
      if (pending.current) clearTimeout(pending.current);
      void save();
    };
  }, [load, save]);

  // Agents and other tabs change projects too. A clean editor follows them quietly; a
  // dirty one finds out on its next save and asks.
  useEffect(() => {
    const poll = setInterval(() => {
      if (document.visibilityState === "hidden" || !live.current.loaded) return;
      void editorApi.head(id).then((current) => {
        if (!mounted.current) return;
        setHead(current);
        const state = live.current;
        if (current.revision > state.revision && !state.dirty && !state.saving) {
          void load().then(() => { if (mounted.current) setNotice(`Updated by ${current.updatedBy || "another editor"}.`); });
        }
      }).catch(() => { /* the next save reports connectivity */ });
    }, 5000);
    return () => clearInterval(poll);
  }, [id, load]);

  const update = useCallback((change: (current: Project) => Project, key = "") => {
    const state = live.current;
    if (!state.data) return;
    const before = state.data;
    const next = change(before);
    if (next === before) return;
    const now = Date.now();
    const grouped = key !== "" && group.current.key === key && now - group.current.at < 1500;
    group.current = { key, at: now };
    state.data = next;
    state.dirty = true;
    setProject(next);
    const h = history.current;
    history.current = grouped ? { past: h.past, future: [] } : { past: [...h.past, before].slice(-HISTORY_LIMIT), future: [] };
    setHistoryTick((t) => t + 1);
    setStatus((s) => (s === "conflict" ? s : "unsaved"));
    cache();
    schedule();
  }, [cache, schedule]);

  const step = useCallback((direction: "undo" | "redo") => {
    const state = live.current;
    const h = history.current;
    const target = direction === "undo" ? h.past.at(-1) : h.future[0];
    if (!state.data || !target) return;
    const current = state.data;
    state.data = target;
    state.dirty = true;
    history.current = direction === "undo"
      ? { past: h.past.slice(0, -1), future: [current, ...h.future] }
      : { past: [...h.past, current], future: h.future.slice(1) };
    group.current = { key: "", at: 0 };
    setProject(target);
    setHistoryTick((t) => t + 1);
    setStatus((s) => (s === "conflict" ? s : "unsaved"));
    cache();
    schedule();
  }, [cache, schedule]);

  const adopt = useCallback((record: Pick<ProjectRecord, "data" | "revision" | "issues" | "stats">, message = "") => {
    const state = live.current;
    if (state.dirty) {
      // The author kept typing while the server applied the change. Replacing the
      // project now would drop those edits silently, so keep them and ask instead.
      if (timer.current) clearTimeout(timer.current);
      setStatus("conflict");
      setError("The change was applied on the server while you were still editing. Load the latest version to see it "
        + "(your newest edits are discarded), or keep yours (the applied change stays in Change history).");
      if (message) setNotice(message);
      return;
    }
    const before = state.data;
    live.current = { ...state, data: record.data, revision: record.revision, dirty: false };
    setProject(record.data); setRevision(record.revision); setIssues(record.issues); setStats(record.stats);
    if (before) {
      history.current = { past: [...history.current.past, before].slice(-HISTORY_LIMIT), future: [] };
      setHistoryTick((t) => t + 1);
    }
    group.current = { key: "", at: 0 };
    setStatus("saved"); setSavedAt(Date.now()); setError("");
    if (message) setNotice(message);
    cache();
    rememberProject(summary(record.data, record.stats, id));
  }, [cache, id]);

  const flush = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    if (live.current.saving) await live.current.saving;
    return save();
  }, [save]);

  const reload = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    live.current.dirty = false;
    try { localStorage.removeItem(recoveryKey(id)); } catch { /* ignore */ }
    setRecovery(null);
    await load();
  }, [id, load]);

  const overwrite = useCallback(async () => {
    try {
      const current = await editorApi.head(id);
      live.current.revision = current.revision;
      live.current.dirty = true;
      setStatus("unsaved");
      await save();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Saving failed.");
    }
  }, [id, save]);

  const restoreRecovery = useCallback(() => {
    if (!recovery) return;
    const restored = recovery.data;
    setRecovery(null);
    update(() => restored);
  }, [recovery, update]);

  const discardRecovery = useCallback(() => {
    setRecovery(null);
    try { localStorage.removeItem(recoveryKey(id)); } catch { /* ignore */ }
  }, [id]);

  const value = useMemo<ProjectContextValue | null>(() => project && {
    id, project, revision, issues, stats, status, error, savedAt, temporary, head, notice, recovery,
    canUndo: history.current.past.length > 0, canRedo: history.current.future.length > 0,
    update, undo: () => step("undo"), redo: () => step("redo"), adopt, flush, reload, overwrite,
    currentRevision: () => live.current.revision,
    restoreRecovery, discardRecovery, dismissNotice: () => setNotice(""),
    // historyTick stands in for the history ref, which changes without rendering.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, project, revision, issues, stats, status, error, savedAt, temporary, head, notice, recovery, historyTick,
    update, step, adopt, flush, reload, overwrite, restoreRecovery, discardRecovery]);

  if (!value) {
    return <>{status === "error"
      ? <div className="editor-app editor-message" role="alert"><h1>Can’t open this project</h1><p>{error}</p>
          <a className="ed-button primary" href="#/editor">Back to your projects</a></div>
      : fallback ?? <div className="editor-app editor-message" role="status">Opening your project…</div>}</>;
  }
  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>;
}
