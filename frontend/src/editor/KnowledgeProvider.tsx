/**
 * Connected knowledge for one open project: folders and documents read in this browser.
 *
 * The project stores each source's file list (paths and fingerprints); this provider
 * holds the text, indexes it, rescans folders it may still read, and notices changes.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { editorApi } from "./api";
import {
  KnowledgeIndex, canPickFolders, compare, ensurePermission, forgetSource, loadDocs, loadHandle, pickFolder, readFiles,
  readFolder, recordFiles, retrieve, saveDocs, saveHandle, suggestRole, writeFile,
} from "./knowledge";
import type { FileChanges, KnowledgeDoc } from "./knowledge";
import { KnowledgeContext } from "./knowledgeContext";
import type { KnowledgeValue, SourceStatus } from "./knowledgeContext";
import { newId } from "./model";
import type { KnowledgeRole, KnowledgeSource, Project, TruthField } from "./model";
import { useProject } from "./projectContext";

type Handle = Awaited<ReturnType<typeof pickFolder>>;

export function KnowledgeProvider({ children }: { children: ReactNode }) {
  const { project, update, id } = useProject();
  const index = useRef(new KnowledgeIndex());
  const handles = useRef(new Map<string, Handle>());
  const [version, setVersion] = useState(0);
  const [status, setStatus] = useState<Record<string, SourceStatus>>({});
  const [changes, setChanges] = useState<Record<string, FileChanges>>({});
  const [error, setError] = useState("");
  const latest = useRef(project);
  latest.current = project;

  const setSourceStatus = (sourceId: string, value: SourceStatus) => setStatus((s) => ({ ...s, [sourceId]: value }));

  const setSource = useCallback((sourceId: string, patch: (source: KnowledgeSource) => KnowledgeSource) => {
    update((p: Project) => ({ ...p, knowledge: { sources: p.knowledge.sources.map((s) => (s.id === sourceId ? patch(s) : s)) } }), `knowledge:${sourceId}`);
  }, [update]);

  /** Indexes a fresh scan and records what changed since the last import or sync. */
  const absorb = useCallback(async (sourceId: string, docs: KnowledgeDoc[], announce = true) => {
    index.current.setSource(sourceId, docs);
    setVersion((v) => v + 1);
    void saveDocs(id, sourceId, docs);
    const source = latest.current.knowledge.sources.find((s) => s.id === sourceId);
    if (!source) return;
    const found = compare(source.files, docs);
    setChanges((c) => ({ ...c, [sourceId]: found }));
    const files = recordFiles(source.files, docs).map((file) => file.role === "auto"
      ? { ...file, role: suggestRole(file.path, docs.find((d) => d.path === file.path)?.text ?? "") as KnowledgeRole } : file);
    if (JSON.stringify(files) !== JSON.stringify(source.files)) {
      setSource(sourceId, (s) => ({ ...s, files: files.slice(0, 2000), lastSync: new Date().toISOString() }));
    }
    if (announce) {
      void editorApi.record(id, [{ action: "knowledge_scan", summary: `Indexed ${source.name}: ${docs.length} documents`
        + (found.changed.length ? `, ${found.changed.length} changed since the last sync` : "") }]).catch(() => undefined);
    }
  }, [id, setSource]);

  // On opening: restore what this device indexed before, then rescan folders it may read.
  useEffect(() => {
    let active = true;
    void (async () => {
      for (const source of latest.current.knowledge.sources) {
        const cached = await loadDocs(id, source.id);
        if (!active) return;
        if (cached.length) await absorb(source.id, cached, false);
        const handle = await loadHandle(id, source.id);
        if (handle) {
          handles.current.set(source.id, handle);
          const granted = await (handle as FileSystemHandle & { queryPermission?: (o: object) => Promise<string> })
            .queryPermission?.({ mode: "read" }).catch(() => "prompt");
          if (!active) return;
          if (granted === "granted") {
            setSourceStatus(source.id, "scanning");
            try { await absorb(source.id, await readFolder(handle, source.id), false); setSourceStatus(source.id, "connected"); }
            catch { setSourceStatus(source.id, "needs-permission"); }
          } else setSourceStatus(source.id, "needs-permission");
        } else {
          setSourceStatus(source.id, cached.length ? "reselect" : "reselect");
        }
      }
    })();
    return () => { active = false; };
    // Runs once per open project; later sources are scanned when they are connected.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  // Connected folders are rescanned quietly, so a document edited elsewhere is noticed.
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.visibilityState === "hidden") return;
      for (const [sourceId, handle] of handles.current) {
        if (status[sourceId] !== "connected") continue;
        void readFolder(handle, sourceId).then((docs) => absorb(sourceId, docs, false)).catch(() => setSourceStatus(sourceId, "needs-permission"));
      }
    }, 30000);
    return () => clearInterval(timer);
  }, [absorb, status]);

  const addSource = useCallback((source: KnowledgeSource) => {
    update((p: Project) => ({ ...p, knowledge: { sources: [...p.knowledge.sources, source].slice(0, 20) } }));
    latest.current = { ...latest.current, knowledge: { sources: [...latest.current.knowledge.sources, source] } };
  }, [update]);

  const value = useMemo<KnowledgeValue>(() => ({
    index: index.current, version, status, changes, error, canPickFolders: canPickFolders(),
    async connectFolder(write) {
      setError("");
      try {
        const handle = await pickFolder(write);
        const source: KnowledgeSource = { id: newId("src"), name: handle.name, kind: "folder", location: handle.name,
          permission: write ? "write" : "read", enabled: true, lastSync: "", files: [] };
        addSource(source);
        handles.current.set(source.id, handle);
        void saveHandle(id, source.id, handle);
        setSourceStatus(source.id, "scanning");
        await absorb(source.id, await readFolder(handle, source.id));
        setSourceStatus(source.id, "connected");
      } catch (failure) {
        if ((failure as Error)?.name !== "AbortError") setError(failure instanceof Error ? failure.message : "The folder could not be read.");
      }
    },
    async addFiles(files, kind) {
      setError("");
      const first = files[0] as (File & { webkitRelativePath?: string }) | undefined;
      const folder = first?.webkitRelativePath?.split("/")[0];
      const source: KnowledgeSource = { id: newId("src"), name: kind === "folder" && folder ? folder : files.length === 1 ? first!.name : `${files.length} documents`,
        kind, location: folder ?? "Uploaded in this browser", permission: "read", enabled: true, lastSync: "", files: [] };
      const docs = await readFiles(files, source.id);
      if (!docs.length) { setError("None of those files are documents DecaLove can read (Markdown, text, JSON, YAML or CSV)."); return; }
      addSource(source);
      setSourceStatus(source.id, "reselect");
      await absorb(source.id, docs);
    },
    async rescan(sourceId) {
      const handle = handles.current.get(sourceId);
      if (!handle) { setSourceStatus(sourceId, "reselect"); return; }
      if (!(await ensurePermission(handle))) { setSourceStatus(sourceId, "needs-permission"); return; }
      setSourceStatus(sourceId, "scanning");
      try { await absorb(sourceId, await readFolder(handle, sourceId)); setSourceStatus(sourceId, "connected"); }
      catch { setSourceStatus(sourceId, "error"); }
    },
    async reconnect(sourceId) {
      const handle = handles.current.get(sourceId);
      const source = latest.current.knowledge.sources.find((s) => s.id === sourceId);
      if (handle && await ensurePermission(handle, source?.permission === "write")) { await value.rescan(sourceId); return; }
      setSourceStatus(sourceId, "reselect");
    },
    async disconnect(sourceId) {
      handles.current.delete(sourceId);
      index.current.removeSource(sourceId);
      setVersion((v) => v + 1);
      await forgetSource(id, sourceId);
      update((p: Project) => ({ ...p, knowledge: { sources: p.knowledge.sources.filter((s) => s.id !== sourceId) } }));
    },
    setEnabled(sourceId, enabled) { setSource(sourceId, (s) => ({ ...s, enabled })); },
    setRole(sourceId, path, role) { setSource(sourceId, (s) => ({ ...s, files: s.files.map((f) => (f.path === path ? { ...f, role } : f)) })); },
    setTruth(sourceId, path, truth: TruthField[]) { setSource(sourceId, (s) => ({ ...s, files: s.files.map((f) => (f.path === path ? { ...f, truth } : f)) })); },
    docs: (sourceId) => [...index.current.docs.values()].filter((d) => d.sourceId === sourceId),
    async importDocument(sourceId, path) {
      const doc = index.current.get(sourceId, path);
      const file = latest.current.knowledge.sources.find((s) => s.id === sourceId)?.files.find((f) => f.path === path);
      if (!doc || !file) throw new Error("Rescan the source first: this document's text is not on this device.");
      const role = file.role === "auto" ? suggestRole(path, doc.text) : file.role;
      if (role !== "story" && role !== "character") {
        throw new Error("World, location and asset documents are context for DecaLove AI. Set the document to Story or Character to import it.");
      }
      return editorApi.importDocument(id, { text: doc.text.slice(0, 200000), path, source_id: sourceId, role,
        truth: file.truth.length ? file.truth : undefined, sync: !!file.syncedHash });
    },
    markSynced(paths) {
      const wanted = new Set(paths);
      update((p: Project) => ({ ...p, knowledge: { sources: p.knowledge.sources.map((s) => ({ ...s, files: s.files.map((f) =>
        wanted.has(f.path) ? { ...f, syncedHash: index.current.get(s.id, f.path)?.hash ?? f.hash } : f) })) } }), "knowledge-sync");
      setChanges((current) => Object.fromEntries(Object.entries(current).map(([key, c]) => [key, { ...c, changed: c.changed.filter((d) => !wanted.has(d.path)) }])));
    },
    excerpts(instruction) {
      const sources = latest.current.knowledge.sources;
      const enabled = new Set(sources.filter((s) => s.enabled).map((s) => s.id));
      const ignored = new Set(sources.flatMap((s) => s.files.filter((f) => f.role === "ignore").map((f) => `${s.id}\u0000${f.path}`)));
      const names = new Map(sources.map((s) => [s.id, s.name]));
      return retrieve(index.current, instruction, enabled, names).filter((e) => {
        const owner = sources.find((s) => s.name === e.source);
        return !owner || !ignored.has(`${owner.id}\u0000${e.path}`);
      });
    },
    async writeDocs(files) {
      const target = latest.current.knowledge.sources.find((s) => s.permission === "write" && handles.current.has(s.id));
      if (!target) throw new Error("Connect a folder with write access to save documentation into it.");
      const handle = handles.current.get(target.id)!;
      if (!(await ensurePermission(handle, true))) throw new Error("Writing to the folder was not allowed.");
      for (const [name, text] of Object.entries(files)) await writeFile(handle, `decalove-docs/${name}`, text);
      void editorApi.record(id, [{ action: "knowledge_write", summary: `Wrote ${Object.keys(files).length} documents to ${target.name}/decalove-docs` }]).catch(() => undefined);
      return `${target.name}/decalove-docs`;
    },
  }), [version, status, changes, error, id, absorb, addSource, setSource, update]);

  return <KnowledgeContext.Provider value={value}>{children}</KnowledgeContext.Provider>;
}
