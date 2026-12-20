/**
 * The workbench: project on the left, the scene or story map in the middle, the
 * inspector and DecaLove AI on the right, and problems, activity and the timeline below.
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { editorApi } from "./api";
import type { Activity } from "./api";
import { AgentPanel } from "./AgentPanel";
import { BuildDialog, SearchDialog, SettingsDialog } from "./dialogs";
import { insertEvents, removeEvents } from "./edit";
import { Inspector } from "./Inspector";
import { KnowledgeDialog } from "./KnowledgeDialog";
import { useKnowledge } from "./knowledgeContext";
import { KnowledgeProvider } from "./KnowledgeProvider";
import { LeftPanel } from "./LeftPanel";
import { EVENT_META, makeEvent } from "./model";
import type { Asset, AssetCategory, Issue, StoryEvent } from "./model";
import { Player } from "./Player";
import { useProject } from "./projectContext";
import { SceneView } from "./SceneView";
import { RoutesView, StoryMap } from "./StoryMap";
import { AssetSource, relativeTime } from "./util";
import { WorkspaceContext, guessCategory, useWorkspace } from "./workspaceContext";
import type { DialogName, PlayRequest, Selection, View, WorkspaceUI } from "./workspaceContext";

const typing = (target: EventTarget | null) => {
  const element = target as HTMLElement | null;
  return !!element && (/^(INPUT|TEXTAREA|SELECT)$/.test(element.tagName) || element.isContentEditable);
};

export function Workspace({ initialAction }: { initialAction: "play" | "build" | null }) {
  const { id } = useProject();
  const assetUrl = useMemo(() => (assetId: string) => editorApi.assetUrl(id, assetId), [id]);
  return (
    <AssetSource.Provider value={assetUrl}>
      <KnowledgeProvider>
        <Bench initialAction={initialAction} />
      </KnowledgeProvider>
    </AssetSource.Provider>
  );
}

function Bench({ initialAction }: { initialAction: "play" | "build" | null }) {
  const store = useProject();
  const { project, id, update, undo, redo, flush, status, savedAt, issues, error, recovery, notice, temporary } = store;
  const knowledge = useKnowledge();
  const [selection, setSelection] = useState<Selection>({ kind: "project" });
  const [sceneId, setSceneId] = useState<string | null>(project.settings.startSceneId ?? project.scenes[0]?.id ?? null);
  const [view, setView] = useState<View>("scene");
  const [dialog, setDialog] = useState<DialogName>(initialAction === "build" ? "build" : null);
  const [player, setPlayer] = useState<PlayRequest | null>(initialAction === "play" ? {} : null);
  const [route, setRoute] = useState<string[]>([]);
  const [rightTab, setRightTab] = useState<"inspector" | "ai">("inspector");
  const [agentPrompt, setAgentPrompt] = useState<string>();
  const [drawer, setDrawer] = useState<"problems" | "activity" | "timeline" | null>(null);
  const [focusEvent, setFocusEvent] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [toasts, setToasts] = useState<{ id: number; text: string }[]>([]);
  const [mobile, setMobile] = useState<"left" | "center" | "right">("center");
  const [, tick] = useState(0);

  useEffect(() => {
    if (initialAction) window.history.replaceState(null, "", `#/editor?project=${id}`);
    const timer = setInterval(() => tick((n) => n + 1), 10000);
    return () => clearInterval(timer);
  }, [id, initialAction]);

  const toast = useCallback((text: string) => {
    const key = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-2), { id: key, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== key)), 6000);
  }, []);

  const openScene = useCallback((target: string, eventId?: string) => {
    setSceneId(target);
    setView("scene");
    setMobile("center");
    setSelection(eventId ? { kind: "event", id: eventId, sceneId: target } : { kind: "scene", id: target });
    if (eventId) setTimeout(() => document.querySelector(".ed-event.selected")?.scrollIntoView?.({ block: "center" }), 50);
  }, []);

  const upload = useCallback(async (files: File[], category?: AssetCategory): Promise<Asset[]> => {
    setUploading(true);
    const added: Asset[] = [];
    try {
      for (const file of files) {
        try {
          const kind = category ?? guessCategory(file, project.characters.map((c) => c.name));
          const { asset, duplicate } = await editorApi.upload(id, file, kind);
          added.push(asset);
          update((p) => (p.assets.some((a) => a.id === asset.id) ? p : { ...p, assets: [...p.assets, asset] }));
          if (duplicate) toast(`“${file.name}” is already in the project.`);
        } catch (failure) {
          toast(`${file.name}: ${failure instanceof Error ? failure.message : "upload failed"}`);
        }
      }
    } finally { setUploading(false); }
    return added;
  }, [id, project.characters, toast, update]);

  const ui: WorkspaceUI = {
    selection, select: setSelection, sceneId, openScene, view, setView, play: (request) => setPlayer(request ?? {}),
    openDialog: setDialog, route, setRoute, upload, uploading, focusEvent, setFocusEvent, toast,
    showAgent: (prompt) => { setRightTab("ai"); setAgentPrompt(prompt); setMobile("right"); },
  };

  function playSelection() {
    if (selection.kind === "event") {
      const scene = project.scenes.find((s) => s.id === selection.sceneId);
      const index = scene?.events.findIndex((e) => e.id === selection.id) ?? -1;
      setPlayer({ from: scene && index >= 0 ? { sceneId: scene.id, index } : undefined });
    } else if (sceneId) setPlayer({ from: { sceneId, index: 0 } });
    else setPlayer({});
  }

  function addEvent(type: StoryEvent["type"]) {
    const scene = project.scenes.find((s) => s.id === sceneId);
    if (!scene) return;
    const index = selection.kind === "event" ? scene.events.findIndex((e) => e.id === selection.id) + 1 : scene.events.length;
    const at = index <= 0 ? scene.events.length : index;
    const previous = scene.events.slice(0, at).filter((e) => e.type === "dialogue");
    const init: Partial<StoryEvent> = type === "dialogue" ? { speakerId: previous.length >= 2 ? (previous.at(-2) as { speakerId: string | null }).speakerId : project.characters[0]?.id ?? null } : {};
    const event = makeEvent(type, project, init);
    update((p) => insertEvents(p, scene.id, at, [event]));
    setSelection({ kind: "event", id: event.id, sceneId: scene.id });
    if (type === "dialogue") setFocusEvent(event.id);
    toast(`Added ${EVENT_META[type].label.toLowerCase()}.`);
  }

  // Shortcuts: modifier ones everywhere, single keys only when no text field has focus.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (player) return;
      const mod = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      if (mod && key === "s") { event.preventDefault(); void flush(); return; }
      if (mod && key === "z" && !event.shiftKey) { event.preventDefault(); undo(); return; }
      if ((mod && key === "z" && event.shiftKey) || (mod && key === "y")) { event.preventDefault(); redo(); return; }
      if (mod && key === "f") { event.preventDefault(); setDialog("search"); return; }
      if (mod && key === "p") { event.preventDefault(); playSelection(); return; }
      if (mod || event.altKey || typing(event.target) || document.querySelector(".ed-modal")) return;
      const add: Record<string, StoryEvent["type"]> = { n: "dialogue", c: "choice", b: "background", a: "music", k: "show" };
      if (add[key] && view === "scene") { event.preventDefault(); addEvent(add[key]); return; }
      if (key === " ") { event.preventDefault(); playSelection(); return; }
      if ((key === "delete" || key === "backspace") && selection.kind === "event") {
        event.preventDefault();
        update((p) => removeEvents(p, [selection.id]));
        setSelection({ kind: "scene", id: selection.sceneId });
        return;
      }
      if (key === "escape") setSelection(sceneId ? { kind: "scene", id: sceneId } : { kind: "project" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const errors = issues.filter((i) => i.severity === "error").length;
  const warnings = issues.filter((i) => i.severity === "warning").length;
  const changedDocs = Object.values(knowledge.changes).reduce((n, c) => n + c.changed.length, 0);
  const saveText = { loading: "Opening…", saving: "Saving…", unsaved: "Unsaved changes", offline: "Offline — kept in this browser",
    conflict: "Changed elsewhere", error: "Not saved", saved: savedAt ? `Saved ${relativeTime(savedAt)}` : "All changes saved" }[status];

  return (
    <WorkspaceContext.Provider value={ui}>
      <header className="ed-toolbar">
        <a className="ed-brand" href="#/editor" title="All projects"><img className="ed-brand-mark" src="/favicon.png" alt="" width={26} height={26} /><span className="sr-only">All projects</span></a>
        <input className="ed-title-input" aria-label="Project title" value={project.meta.title} maxLength={120}
          onChange={(e) => update((p) => ({ ...p, meta: { ...p.meta, title: e.target.value } }), "title")} />
        <span className={`ed-save${["offline", "conflict", "error"].includes(status) ? " problem" : ""}`} role="status">{saveText}</span>
        <div className="ed-tabs" role="group" aria-label="View">
          {([["scene", "Scene"], ["map", "Story map"], ["routes", "Routes"]] as const).map(([key, label]) => (
            <button key={key} aria-pressed={view === key} onClick={() => { setView(key); setMobile("center"); }}>{label}</button>
          ))}
        </div>
        <span className="ed-spacer" />
        <div className="ed-toolbar-group">
          <button className="ed-icon" title="Search (⌘F)" aria-label="Search" onClick={() => setDialog("search")}>🔍</button>
          <button className="ed-icon" title="Undo (⌘Z)" aria-label="Undo" disabled={!store.canUndo} onClick={undo}>↶</button>
          <button className="ed-icon" title="Redo (⌘⇧Z)" aria-label="Redo" disabled={!store.canRedo} onClick={redo}>↷</button>
          <span className="ed-sep" />
          <button className="ed-button small" onClick={() => setDrawer(drawer === "problems" ? null : "problems")} title="Project health">
            {errors ? <span className="ed-badge error">{errors}</span> : null}{warnings ? <span className="ed-badge warning">{warnings}</span> : null}{!errors && !warnings ? "✓ Healthy" : "Health"}
          </button>
          <button className="ed-button small" aria-pressed={rightTab === "ai"} onClick={() => { setRightTab(rightTab === "ai" ? "inspector" : "ai"); setMobile("right"); }}>
            ✦ AI{store.head?.pendingProposals ? <span className="ed-badge warning">{store.head.pendingProposals}</span> : null}</button>
          <button className="ed-button small" onClick={() => setDialog("knowledge")}>MCP & Knowledge{changedDocs ? <span className="ed-badge warning">{changedDocs}</span> : null}</button>
          <button className="ed-icon" title="Settings" aria-label="Settings" onClick={() => setDialog("settings")}>⚙</button>
          <span className="ed-sep" />
          <button className="ed-button small" onClick={() => setDialog("build")}>Build</button>
          <button className="ed-button small primary" title="Play the story from the start" onClick={() => setPlayer({})}>▶ Play</button>
        </div>
      </header>

      <div>
        {recovery && <div className="ed-banner warning" role="alert"><p>A recovered version of your project is available (from {relativeTime(recovery.savedAt)}), with changes that never reached the server.</p>
          <button className="ed-button small primary" onClick={store.restoreRecovery}>Restore</button><button className="ed-button small" onClick={store.discardRecovery}>Discard</button></div>}
        {status === "conflict" && <div className="ed-banner warning" role="alert"><p>{error}</p>
          <button className="ed-button small" onClick={() => void store.reload()}>Load latest</button>
          <button className="ed-button small" onClick={() => { if (window.confirm("Save your version over the newer one? The other changes stay in Change history and can be re-applied by reverting.")) void store.overwrite(); }}>Keep mine</button></div>}
        {(status === "offline" || status === "error") && <div className="ed-banner error" role="alert"><p>{error}</p><button className="ed-button small" onClick={() => void flush()}>Retry</button></div>}
        {notice && <div className="ed-banner" role="status"><p>{notice}</p><button className="ed-link" onClick={store.dismissNotice}>Dismiss</button></div>}
        {changedDocs > 0 && project.settings.sourceOfTruth !== "project" && <div className="ed-banner warning"><p>⚠ {changedDocs} connected document{changedDocs === 1 ? "" : "s"} changed since the last sync.</p>
          <button className="ed-button small" onClick={() => setDialog("knowledge")}>Review changes</button></div>}
        {temporary && <div className="ed-banner"><p>This server keeps projects in memory. Export a backup (Dashboard › ⋯ › Export) before it restarts.</p></div>}
        <nav className="ed-mobile-tabs" aria-label="Panels">
          {([["left", "Project"], ["center", "Scene"], ["right", rightTab === "ai" ? "AI" : "Inspector"]] as const).map(([key, label]) =>
            <button key={key} className="ed-button small" aria-pressed={mobile === key} onClick={() => setMobile(key)}>{label}</button>)}
        </nav>
      </div>

      <main className="ed-main" data-panel={mobile}>
        <LeftPanel />
        <section className="ed-center" aria-label={view === "scene" ? "Scene" : view === "map" ? "Story map" : "Routes"}>
          <div />
          {view === "scene" && <SceneView />}
          {view === "map" && <StoryMap />}
          {view === "routes" && <RoutesView />}
        </section>
        <aside className="ed-right" aria-label={rightTab === "ai" ? "DecaLove AI" : "Inspector"}>
          <div className="ed-panel-tabs" role="tablist">
            <button role="tab" aria-selected={rightTab === "inspector"} onClick={() => setRightTab("inspector")}>Inspector</button>
            <button role="tab" aria-selected={rightTab === "ai"} onClick={() => setRightTab("ai")}>✦ DecaLove AI</button>
          </div>
          {/* Both stay mounted: switching tabs must never abandon an AI request in flight. */}
          <div className="ed-panel-body" hidden={rightTab !== "inspector"}><Inspector /></div>
          <div className="ed-panel-body" hidden={rightTab !== "ai"}><AgentPanel prompt={agentPrompt} /></div>
        </aside>
      </main>

      <Drawer open={drawer} onOpen={setDrawer} issues={issues} />

      {toasts.length > 0 && <div style={{ position: "fixed", bottom: 16, left: "50%", transform: "translateX(-50%)", zIndex: 80, display: "grid", gap: 6 }} role="status">
        {toasts.map((t) => <div key={t.id} className="ed-card" style={{ boxShadow: "var(--ed-shadow)" }}>{t.text}</div>)}</div>}
      {dialog === "build" && <BuildDialog onClose={() => setDialog(null)} />}
      {dialog === "search" && <SearchDialog onClose={() => setDialog(null)} />}
      {dialog === "settings" && <SettingsDialog onClose={() => setDialog(null)} />}
      {dialog === "knowledge" && <KnowledgeDialog onClose={() => setDialog(null)} />}
      {player && <Player project={project} from={player.from} values={player.values} debug title={project.meta.title}
        onClose={() => setPlayer(null)}
        onEdit={(at) => { setPlayer(null); openScene(at.sceneId, project.scenes.find((s) => s.id === at.sceneId)?.events[at.index]?.id); }}
        onRoute={(ids) => { setRoute(ids); setPlayer(null); setView("map"); }} />}
    </WorkspaceContext.Provider>
  );
}

function Drawer({ open, onOpen, issues }: { open: "problems" | "activity" | "timeline" | null; onOpen: (d: "problems" | "activity" | "timeline" | null) => void; issues: Issue[] }) {
  const { id } = useProject();
  const [activity, setActivity] = useState<Activity[]>([]);
  useEffect(() => {
    if (open !== "activity") return;
    const load = () => editorApi.activity(id).then((r) => setActivity(r.activity)).catch(() => undefined);
    void load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [open, id]);
  return (
    <footer className="ed-drawer" data-open={open !== null}>
      <div className="ed-drawer-bar" role="tablist" aria-label="Bottom panel">
        {([["problems", `Problems (${issues.filter((i) => i.severity !== "info").length})`], ["activity", "Activity"], ["timeline", "Timeline"]] as const).map(([key, label]) => (
          <button key={key} role="tab" className="ed-button small ghost" aria-selected={open === key} aria-pressed={open === key} onClick={() => onOpen(open === key ? null : key)}>{label}</button>
        ))}
        <span className="ed-spacer" />
        {open && <button className="ed-icon" aria-label="Close panel" onClick={() => onOpen(null)}>⌄</button>}
      </div>
      {open && <div className="ed-drawer-body">
        {open === "problems" && <Problems issues={issues} />}
        {open === "activity" && (activity.length ? activity.map((row, i) => (
          <div key={i} className="ed-activity">
            <span className="ed-faint">{new Date(row.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
            <span>{row.actor}</span><span><code>{row.action}</code></span>
            <span className={row.status === "ok" ? "" : row.status}>{row.status === "error" ? "✗ " : row.status === "proposed" ? "◌ " : ""}{row.summary}</span>
          </div>
        )) : <p className="ed-muted">What agents, the importer and DecaLove do to this project is listed here: reads, searches, proposals, applied changes and validation.</p>)}
        {open === "timeline" && <Timeline />}
      </div>}
    </footer>
  );
}

function Problems({ issues }: { issues: Issue[] }) {
  const ui = useWorkspace();
  if (!issues.length) return <p className="ed-muted">✓ No problems found.</p>;
  const go = (issue: Issue) => {
    if (issue.sceneId) ui.openScene(issue.sceneId, issue.eventId);
    else if (issue.characterId) ui.select({ kind: "character", id: issue.characterId });
    else if (issue.assetId) ui.select({ kind: "asset", id: issue.assetId });
    else if (issue.variableId) ui.select({ kind: "variable", id: issue.variableId });
    else ui.select({ kind: "project" });
  };
  return <>{issues.map((issue, index) => (
    <button key={index} className="ed-issue" onClick={() => go(issue)}>
      <span className={`ed-badge ${issue.severity === "info" ? "info" : issue.severity}`}>{issue.severity}</span><span>{issue.message}</span>
    </button>
  ))}</>;
}

function Timeline() {
  const { project } = useProject();
  const ui = useWorkspace();
  const scene = project.scenes.find((s) => s.id === ui.sceneId);
  if (!scene) return <p className="ed-muted">Open a scene to see its timeline.</p>;
  let time = 0;
  const blocks = scene.events.map((event) => {
    const length = event.type === "dialogue" ? Math.max(1.2, event.text.length / (event.textSpeed ?? project.settings.textSpeed) + 0.8)
      : event.type === "wait" ? event.seconds : event.type === "background" ? event.duration : event.type === "choice" ? 2 : 0.4;
    const block = { event, start: time, length };
    time += length;
    return block;
  });
  const total = Math.max(time, 1);
  const lanes: [string, (e: StoryEvent) => boolean][] = [
    ["Background", (e) => e.type === "background"], ["Characters", (e) => e.type === "show" || e.type === "hide"],
    ["Audio", (e) => e.type === "music" || e.type === "sound"], ["Dialogue", (e) => e.type === "dialogue"],
    ["Flow", (e) => ["choice", "condition", "set", "jump", "call", "return", "wait", "ending"].includes(e.type)],
  ];
  const selected = ui.selection.kind === "event" ? ui.selection.id : null;
  return (
    <div className="ed-timeline" aria-label={`Timeline of ${scene.name}, about ${Math.round(total)} seconds`}>
      {lanes.map(([label, match]) => (
        <div key={label} style={{ display: "contents" }}>
          <span className="ed-faint">{label}</span>
          <div className="ed-lane">{blocks.filter((b) => match(b.event)).map((b) => (
            <span key={b.event.id} className={selected === b.event.id ? "selected" : undefined} title={`${EVENT_META[b.event.type].label} at ${b.start.toFixed(1)}s`}
              style={{ left: `${(b.start / total) * 100}%`, width: `${(b.length / total) * 100}%` }}
              onClick={() => ui.select({ kind: "event", id: b.event.id, sceneId: scene.id })} />
          ))}</div>
        </div>
      ))}
      <span /><span className="ed-faint">≈ {Math.round(total)} s at the project's text speed · click a block to select its event</span>
    </div>
  );
}
