/** Build, search and settings dialogs. */

import { useMemo, useState } from "react";
import { editorApi } from "./api";
import type { BuildResult } from "./api";
import { EVENT_META, characterLabel, describeEvent, sceneLabel } from "./model";
import { useEditorPrefs } from "./prefs";
import { useProject } from "./projectContext";
import { Field, Modal } from "./ui";
import { download } from "./util";
import { useWorkspace } from "./workspaceContext";

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const [prefs, setPrefs] = useEditorPrefs();
  return (
    <Modal title="Editor settings" onClose={onClose} actions={<button className="ed-button primary" onClick={onClose}>Done</button>}>
      <h3 style={{ marginBottom: 8 }}>Comfort & accessibility</h3>
      <Field label="Theme"><select value={prefs.theme} onChange={(e) => setPrefs({ theme: e.target.value as typeof prefs.theme })}>
        <option value="system">Match the system</option><option value="light">Light</option><option value="dark">Dark</option></select></Field>
      <Field label={`Interface size ${Math.round(prefs.scale * 100)}%`}>
        <input type="range" min={0.85} max={1.4} step={0.05} value={prefs.scale} onChange={(e) => setPrefs({ scale: Number(e.target.value) })} /></Field>
      <label className="ed-row" style={{ marginBottom: 8 }}><input type="checkbox" checked={prefs.contrast === "high"} onChange={(e) => setPrefs({ contrast: e.target.checked ? "high" : "normal" })} /> High contrast</label>
      <label className="ed-row" style={{ marginBottom: 8 }}><input type="checkbox" checked={prefs.motion === "reduced"} onChange={(e) => setPrefs({ motion: e.target.checked ? "reduced" : "full" })} /> Reduce motion (no transitions, text appears at once)</label>
      <h3 style={{ margin: "14px 0 8px" }}>Keyboard shortcuts</h3>
      <table className="ed-files"><tbody>
        {[["⌘/Ctrl S", "Save now"], ["⌘/Ctrl Z", "Undo"], ["⌘/Ctrl ⇧ Z", "Redo"], ["⌘/Ctrl F", "Search the project"], ["⌘/Ctrl P", "Play from the selected event"],
          ["N", "New dialogue line"], ["C", "New choice"], ["B", "Background"], ["A", "Music"], ["K", "Character enters"],
          ["Enter", "Next dialogue line (while writing)"], ["Space", "Preview from the selection"], ["Delete", "Delete the selected event"], ["Esc", "Close / deselect"]]
          .map(([keys, what]) => <tr key={keys}><td><span className="ed-kbd">{keys}</span></td><td>{what}</td></tr>)}
      </tbody></table>
      <p className="ed-faint">Shortcuts are fixed in this version; letter shortcuts work when no text field has focus.</p>
    </Modal>
  );
}

interface Result { kind: string; label: string; detail: string; go: () => void }

export function SearchDialog({ onClose }: { onClose: () => void }) {
  const { project } = useProject();
  const ui = useWorkspace();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const results = useMemo<Result[]>(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return [];
    const out: Result[] = [];
    const has = (text: string) => text.toLowerCase().includes(needle);
    for (const scene of project.scenes) {
      if (has(`${scene.name} ${scene.chapter}`)) out.push({ kind: "Scene", label: sceneLabel(scene), detail: scene.chapter, go: () => ui.openScene(scene.id) });
      if (scene.tags.some(has)) out.push({ kind: "Tag", label: scene.tags.join(", "), detail: sceneLabel(scene), go: () => ui.openScene(scene.id) });
      if (has(scene.notes)) out.push({ kind: "Note", label: scene.notes.slice(0, 80), detail: sceneLabel(scene), go: () => { ui.openScene(scene.id); ui.select({ kind: "scene", id: scene.id }); } });
      for (const event of scene.events) {
        const text = describeEvent(project, event);
        if (event.type === "dialogue" && has(text)) out.push({ kind: "Dialogue", label: text, detail: sceneLabel(scene), go: () => ui.openScene(scene.id, event.id) });
        else if (event.type === "choice" && has(text)) out.push({ kind: "Choice", label: text, detail: sceneLabel(scene), go: () => ui.openScene(scene.id, event.id) });
        else if (event.type !== "dialogue" && event.type !== "choice" && has(text)) out.push({ kind: EVENT_META[event.type].label, label: text, detail: sceneLabel(scene), go: () => ui.openScene(scene.id, event.id) });
        if (event.note && has(event.note)) out.push({ kind: "Note", label: event.note.slice(0, 80), detail: sceneLabel(scene), go: () => ui.openScene(scene.id, event.id) });
      }
    }
    for (const c of project.characters) if (has(`${c.name} ${c.displayName} ${c.description}`)) out.push({ kind: "Character", label: characterLabel(c), detail: c.description.slice(0, 60), go: () => ui.select({ kind: "character", id: c.id }) });
    for (const v of project.variables) if (has(`${v.name} ${v.description}`)) out.push({ kind: "Variable", label: v.name, detail: v.type, go: () => ui.select({ kind: "variable", id: v.id }) });
    for (const a of project.assets) if (has(`${a.name} ${a.tags.join(" ")}`)) out.push({ kind: "Asset", label: a.name, detail: a.category, go: () => ui.select({ kind: "asset", id: a.id }) });
    return out.slice(0, 80);
  }, [project, query, ui]);
  const pick = (result: Result) => { result.go(); onClose(); };
  return (
    <Modal title="Search the project" onClose={onClose} wide>
      <input aria-label="Search" placeholder="Scenes, dialogue, characters, variables, assets, choices, tags, notes…" value={query}
        onChange={(e) => { setQuery(e.target.value); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter" && results[active]) pick(results[active]);
        }} />
      <div className="ed-search-results" role="listbox" aria-label="Results">
        {results.map((result, index) => (
          <button key={index} role="option" aria-selected={index === active} onDoubleClick={() => pick(result)} onClick={() => pick(result)}>
            <span className="ed-badge">{result.kind}</span><span><b>{result.label}</b> <span className="ed-faint">{result.detail}</span></span>
          </button>
        ))}
        {query.trim() && !results.length && <p className="ed-muted">Nothing found.</p>}
      </div>
    </Modal>
  );
}

export function BuildDialog({ onClose }: { onClose: () => void }) {
  const { project, id, flush, issues } = useProject();
  const [target, setTarget] = useState<"web" | "renpy">("web");
  const [configuration, setConfiguration] = useState<"release" | "debug">("release");
  const [optimize, setOptimize] = useState(true);
  const [validate, setValidate] = useState(true);
  const [debugInfo, setDebugInfo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<BuildResult | null>(null);
  const [error, setError] = useState("");
  const errors = issues.filter((i) => i.severity === "error").length;

  async function build() {
    setBusy(true); setError(""); setResult(null);
    try {
      if (!(await flush())) throw new Error("Save the project first: the build uses the saved version.");
      const built = await editorApi.build(id, { target, configuration, optimize_assets: optimize, validate_story: validate, include_debug: debugInfo });
      setResult(built);
      if (built.ok && built.download) download(built.filename ?? "game.zip", await fetch(editorApi.downloadUrl(built.download)).then((r) => r.blob()));
    } catch (failure) { setError(failure instanceof Error ? failure.message : "The build failed."); }
    finally { setBusy(false); }
  }

  const playUrl = result?.url ? `${window.location.origin}${window.location.pathname}${result.url}` : "";
  return (
    <Modal title={`Build “${project.meta.title}”`} onClose={onClose} actions={<>
      <button className="ed-button" onClick={onClose}>Close</button>
      <button className="ed-button primary" disabled={busy} onClick={() => void build()}>{busy ? "Building…" : "Build"}</button></>}>
      <Field label="Target">
        <select value={target} onChange={(e) => setTarget(e.target.value as "web" | "renpy")}>
          <option value="web">Web — publish a playable link on this site</option>
          <option value="renpy">Desktop & mobile — Ren'Py project (.zip)</option>
        </select>
      </Field>
      <p className="ed-faint" style={{ marginTop: -4 }}>{target === "web"
        ? "A frozen release anyone with the link can play. Later edits don't change it until you build again."
        : "Open it in the Ren'Py launcher and use Build Distributions for Windows, macOS, Linux, Android or the web."}</p>
      <Field label="Configuration"><select value={configuration} onChange={(e) => setConfiguration(e.target.value as "release" | "debug")}>
        <option value="release">Release</option><option value="debug">Debug (playtest tools on)</option></select></Field>
      <label className="ed-row"><input type="checkbox" checked={optimize} onChange={(e) => setOptimize(e.target.checked)} /> Optimize assets (leave out unused files)</label>
      <label className="ed-row"><input type="checkbox" checked={validate} onChange={(e) => setValidate(e.target.checked)} /> Validate story (stop on errors){errors > 0 && <span className="ed-badge error">{errors} errors now</span>}</label>
      <label className="ed-row"><input type="checkbox" checked={debugInfo} onChange={(e) => setDebugInfo(e.target.checked)} /> Include debug information</label>
      {error && <p className="ed-banner error" role="alert" style={{ marginTop: 12 }}>{error}</p>}
      {result && (
        <>
          <ul className="ed-build-steps" aria-label="Build steps">
            {result.steps.map((step) => <li key={step.name}>{step.ok ? "✓" : "✗"} <b>{step.name}</b> <span className="ed-faint">{step.detail}</span></li>)}
          </ul>
          {!result.ok && result.issues && <div className="ed-card"><b>Fix these first:</b><ul>{result.issues.slice(0, 10).map((i, n) => <li key={n}>{i.message}</li>)}</ul></div>}
          {result.ok && playUrl && <div className="ed-card"><b>Published.</b> Share this link: <code className="ed-code">{playUrl}</code>
            <div className="ed-row" style={{ marginTop: 6 }}><a className="ed-button" href={result.url} target="_blank" rel="noreferrer">Play it</a>
              <button className="ed-button" onClick={() => void navigator.clipboard?.writeText(playUrl)}>Copy link</button></div></div>}
          {result.ok && result.download && <p className="ed-muted">Downloaded {result.filename}. <a href={editorApi.downloadUrl(result.download)}>Download again</a></p>}
          {result.warnings && result.warnings.length > 0 && <details><summary className="ed-link">{result.warnings.length} warnings</summary><ul>{result.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></details>}
        </>
      )}
    </Modal>
  );
}
