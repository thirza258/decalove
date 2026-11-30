/** The project panel: scenes by chapter, the cast, assets, variables and templates. */

import { useRef, useState } from "react";
import { DRAG, useAddScene } from "./dnd";
import { autoAssignSprites, insertEvents, moveScene, updateScene } from "./edit";
import { ASSET_CATEGORIES, characterLabel, makeCharacter, makeVariable } from "./model";
import type { AssetCategory, VariableType } from "./model";
import { useProject } from "./projectContext";
import { SCENE_TEMPLATES } from "./sceneTemplates";
import { AssetThumb } from "./ui";
import { useWorkspace } from "./workspaceContext";

type Tab = "story" | "cast" | "assets" | "variables" | "templates";
const SCENE_DRAG = "application/x-decalove-scene";

export function LeftPanel() {
  const [tab, setTab] = useState<Tab>("story");
  return (
    <aside className="ed-left" aria-label="Project">
      <div className="ed-panel-tabs" role="tablist" aria-label="Project panel">
        {([["story", "Story"], ["cast", "Cast"], ["assets", "Assets"], ["variables", "Variables"], ["templates", "Templates"]] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      <div className="ed-panel-body" role="tabpanel">
        {tab === "story" && <StoryTree />}
        {tab === "cast" && <Cast />}
        {tab === "assets" && <Assets />}
        {tab === "variables" && <Variables />}
        {tab === "templates" && <Templates />}
      </div>
    </aside>
  );
}

function StoryTree() {
  const { project, update, issues } = useProject();
  const ui = useWorkspace();
  const addScene = useAddScene();
  const [dropAt, setDropAt] = useState<number | null>(null);
  const chapters = [...new Set(project.scenes.map((s) => s.chapter))];
  const troubled = new Map<string, number>();
  for (const issue of issues) if (issue.sceneId && issue.severity !== "info") troubled.set(issue.sceneId, (troubled.get(issue.sceneId) ?? 0) + 1);

  return (
    <>
      <div className="ed-panel-head">
        <h3>Scenes</h3>
        <div className="ed-row">
          <button className="ed-button small" onClick={() => addScene(ui.sceneId ? project.scenes.find((s) => s.id === ui.sceneId)?.chapter ?? "" : "")}>+ Scene</button>
          <button className="ed-button small" onClick={() => {
            const name = window.prompt("Name the new chapter", `Chapter ${chapters.filter(Boolean).length + 1}`);
            if (name?.trim()) addScene(name.trim());
          }}>+ Chapter</button>
        </div>
      </div>
      {chapters.map((chapter) => (
        <div key={chapter || "(none)"}
          onDragOver={(e) => { if (e.dataTransfer.types.includes(SCENE_DRAG)) e.preventDefault(); }}
          onDrop={(e) => {
            const id = e.dataTransfer.getData(SCENE_DRAG);
            if (id && dropAt === null) update((p) => updateScene(p, id, { chapter }));
          }}>
          <div className="ed-tree-chapter">
            <span style={{ flex: 1 }}>{chapter || "No chapter"}</span>
            {chapter && <button className="ed-icon" title="Rename chapter" aria-label={`Rename chapter ${chapter}`} onClick={() => {
              const name = window.prompt("Rename the chapter", chapter);
              if (name !== null) update((p) => ({ ...p, scenes: p.scenes.map((s) => (s.chapter === chapter ? { ...s, chapter: name.trim().slice(0, 120) } : s)) }));
            }}>✎</button>}
            <button className="ed-icon" title="Add a scene to this chapter" aria-label={`Add scene to ${chapter || "no chapter"}`} onClick={() => addScene(chapter)}>+</button>
          </div>
          <ul className="ed-tree">
            {project.scenes.map((scene, index) => scene.chapter !== chapter ? null : (
              <li key={scene.id} draggable
                className={`ed-tree-item${ui.sceneId === scene.id ? " active" : ""}${dropAt === index ? " drop" : ""}`}
                onClick={() => { ui.openScene(scene.id); ui.select({ kind: "scene", id: scene.id }); }}
                onDragStart={(e) => { e.dataTransfer.setData(SCENE_DRAG, scene.id); e.dataTransfer.effectAllowed = "move"; }}
                onDragOver={(e) => { if (e.dataTransfer.types.includes(SCENE_DRAG)) { e.preventDefault(); setDropAt(index); } }}
                onDragLeave={() => setDropAt(null)}
                onDrop={(e) => {
                  const id = e.dataTransfer.getData(SCENE_DRAG);
                  setDropAt(null);
                  if (!id || id === scene.id) return;
                  e.stopPropagation();
                  update((p) => updateScene(moveScene(p, id, index), id, { chapter }));
                }}>
                {project.settings.startSceneId === scene.id && <span title="Start scene" aria-label="Start scene">▶</span>}
                <span className="name">{scene.name || scene.id}</span>
                {scene.events.some((e) => e.type === "ending") && <span title="Has an ending" aria-label="Has an ending">🏁</span>}
                {troubled.get(scene.id) ? <span className="ed-badge warning" title="Problems in this scene">{troubled.get(scene.id)}</span> : null}
                <span className="count">{scene.events.length}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {!project.scenes.length && <p className="ed-muted">No scenes yet.</p>}
    </>
  );
}

function Cast() {
  const { project, update } = useProject();
  const ui = useWorkspace();
  return (
    <>
      <div className="ed-panel-head">
        <h3>Characters</h3>
        <button className="ed-button small" onClick={() => {
          const name = window.prompt("Character name", "New character");
          if (name === null) return;
          const character = makeCharacter(project, name.trim() || "New character");
          update((p) => ({ ...p, characters: [...p.characters, character] }));
          ui.select({ kind: "character", id: character.id });
        }}>+ Character</button>
      </div>
      <p className="ed-faint" style={{ marginTop: 0 }}>Drag a character onto the stage or into the scene to bring them on.</p>
      <ul className="ed-tree">
        {project.characters.map((c) => {
          const sprites = c.expressions.filter((e) => e.assetId).length;
          return (
            <li key={c.id} draggable className={`ed-tree-item${ui.selection.kind === "character" && ui.selection.id === c.id ? " active" : ""}`}
              onDragStart={(e) => { e.dataTransfer.setData(DRAG.character, c.id); e.dataTransfer.effectAllowed = "copy"; }}
              onClick={() => ui.select({ kind: "character", id: c.id })}>
              <span className="ed-swatch" style={{ background: c.color }} />
              <span className="name">{characterLabel(c)}</span>
              <span className="count" title={`${sprites} of ${c.expressions.length} expressions have sprites`}>{sprites}/{c.expressions.length}</span>
            </li>
          );
        })}
      </ul>
      {project.characters.length > 0 && project.assets.some((a) => a.contentType.startsWith("image/")) && (
        <button className="ed-button small" onClick={() => {
          const result = autoAssignSprites(project);
          if (!result.assigned.length) { ui.toast("No unassigned pictures are named after a character (e.g. alice_happy.png)."); return; }
          update(() => result.project);
          ui.toast(`Assigned ${result.assigned.length} sprites: ${result.assigned.slice(0, 4).join("; ")}${result.assigned.length > 4 ? "…" : ""}`);
        }}>Match sprites by file name</button>
      )}
    </>
  );
}

function Assets() {
  const { project } = useProject();
  const ui = useWorkspace();
  const input = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState<AssetCategory | "auto">("auto");
  const [filter, setFilter] = useState<AssetCategory | "all">("all");
  const [query, setQuery] = useState("");
  const [over, setOver] = useState(false);
  const used = new Set<string>();
  for (const s of project.scenes) for (const e of s.events) {
    if ("assetId" in e && e.assetId) used.add(e.assetId);
    if (e.type === "dialogue" && e.voiceAssetId) used.add(e.voiceAssetId);
  }
  for (const c of project.characters) for (const e of c.expressions) if (e.assetId) used.add(e.assetId);
  const needle = query.trim().toLowerCase();
  const shown = project.assets.filter((a) => (filter === "all" || a.category === filter)
    && (!needle || `${a.name} ${a.tags.join(" ")} ${a.category}`.toLowerCase().includes(needle)));
  const upload = (files: File[]) => void ui.upload(files, category === "auto" ? undefined : category);

  return (
    <>
      <div className="ed-asset-tools">
        <div className={`ed-dropzone${over ? " over" : ""}`} role="button" tabIndex={0}
          onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") input.current?.click(); }}
          onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); upload([...e.dataTransfer.files]); }}>
          <strong>{ui.uploading ? "Uploading…" : "Import pictures and audio"}</strong>
          <span className="ed-faint">PNG, JPEG, WebP, GIF up to 8 MB · MP3, OGG, WAV up to 10 MB</span>
        </div>
        <input ref={input} hidden multiple type="file" aria-label="Import assets" accept="image/png,image/jpeg,image/webp,image/gif,audio/mpeg,audio/ogg,audio/wav,.mp3,.ogg,.wav"
          onChange={(e) => { upload([...(e.target.files ?? [])]); e.target.value = ""; }} />
        <label className="ed-field inline" style={{ margin: 0 }}><span>Import as</span>
          <select value={category} onChange={(e) => setCategory(e.target.value as AssetCategory | "auto")}>
            <option value="auto">Guess from the name</option>
            {ASSET_CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select></label>
        <input aria-label="Search assets" placeholder="Search names and tags" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select aria-label="Show category" value={filter} onChange={(e) => setFilter(e.target.value as AssetCategory | "all")}>
          <option value="all">All categories ({project.assets.length})</option>
          {ASSET_CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label} ({project.assets.filter((a) => a.category === c.id).length})</option>)}
        </select>
      </div>
      <div className="ed-asset-grid">
        {shown.map((asset) => (
          <button key={asset.id} draggable className={`ed-asset${ui.selection.kind === "asset" && ui.selection.id === asset.id ? " active" : ""}`}
            title={`${asset.name}${used.has(asset.id) ? "" : " · not used yet"}`} style={{ opacity: used.has(asset.id) ? 1 : 0.72 }}
            onDragStart={(e) => { e.dataTransfer.setData(DRAG.asset, asset.id); e.dataTransfer.effectAllowed = "copy"; }}
            onClick={() => ui.select({ kind: "asset", id: asset.id })}>
            <AssetThumb asset={asset} />
            <span>{asset.name}</span>
          </button>
        ))}
      </div>
      {!shown.length && <p className="ed-muted">{project.assets.length ? "Nothing matches." : "No assets yet. Drop files above, then drag them into a scene."}</p>}
    </>
  );
}

function Variables() {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const [type, setType] = useState<VariableType>("integer");
  return (
    <>
      <div className="ed-panel-head">
        <h3>Variables</h3>
        <div className="ed-row">
          <select aria-label="New variable type" value={type} style={{ width: 92 }} onChange={(e) => setType(e.target.value as VariableType)}>
            {["boolean", "integer", "float", "string", "enum"].map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <button className="ed-button small" onClick={() => {
            const name = window.prompt("Variable name (letters, digits, _)", type === "boolean" ? "has_key" : "affection");
            if (name === null) return;
            const variable = makeVariable(project, name.trim() || "flag", type);
            update((p) => ({ ...p, variables: [...p.variables, type === "enum" ? { ...variable, options: ["first", "second"], initial: "first" } : variable] }));
            ui.select({ kind: "variable", id: variable.id });
          }}>+ Add</button>
        </div>
      </div>
      <p className="ed-faint" style={{ marginTop: 0 }}>Game state such as affection, money or flags. Choices change them; conditions read them.</p>
      <ul className="ed-tree">
        {project.variables.map((v) => (
          <li key={v.id} className={`ed-tree-item${ui.selection.kind === "variable" && ui.selection.id === v.id ? " active" : ""}`}
            onClick={() => ui.select({ kind: "variable", id: v.id })}>
            <span className="name"><code>{v.name}</code></span><span className="count">{v.type} = {String(v.initial)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function Templates() {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const scene = project.scenes.find((s) => s.id === ui.sceneId);
  const at = (() => {
    if (!scene) return 0;
    const index = ui.selection.kind === "event" ? scene.events.findIndex((e) => e.id === (ui.selection as { id: string }).id) : -1;
    return index >= 0 ? index + 1 : scene.events.length;
  })();
  return (
    <>
      <div className="ed-panel-head"><h3>Scene templates</h3></div>
      <ul className="ed-tree">
        {SCENE_TEMPLATES.map((t) => (
          <li key={t.id} className="ed-tree-item" title={t.description} onClick={() => {
            if (!scene) { ui.toast("Open a scene first."); return; }
            update((p) => insertEvents(p, scene.id, at, t.build(p)));
            ui.toast(`Inserted “${t.name}” into ${scene.name}.`);
          }}>
            <span className="name">{t.name}</span><span className="count">insert</span>
          </li>
        ))}
      </ul>
      <div className="ed-panel-head"><h3>Your templates</h3></div>
      {!project.templates.length && <p className="ed-muted">Save a scene's events as a template from the scene inspector, then reuse them anywhere.</p>}
      <ul className="ed-tree">
        {project.templates.map((t) => (
          <li key={t.id} draggable className={`ed-tree-item${ui.selection.kind === "template" && ui.selection.id === t.id ? " active" : ""}`}
            onDragStart={(e) => e.dataTransfer.setData(DRAG.template, t.id)} onClick={() => ui.select({ kind: "template", id: t.id })}>
            <span className="name">{t.name}</span><span className="count">{t.events.length}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
