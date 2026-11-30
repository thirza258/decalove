/** The inspector: every property of what is selected, in an author's words. */

import { useRef } from "react";
import { editorApi } from "./api";
import { eventForDrop } from "./dnd";
import {
  assetUses, characterUses, deleteAsset, deleteCharacter, insertEvents, removeEvents, splitScene, updateAsset, updateCharacter,
  updateEvent, updateScene, updateVariable, variableUses,
} from "./edit";
import { ASSET_CATEGORIES, AUDIO_TYPES, EVENT_META, IMAGE_TYPES, POSITIONS, characterLabel, cloneEvents, describeEvent, initialFor, isAudio, makeOption, makeTemplate, sceneLabel } from "./model";
import type { Asset, ChoiceOption, Project, StoryEvent, Variable, VariableType } from "./model";
import { useProject } from "./projectContext";
import { AssetSelect, AssetThumb, CharacterSelect, ConditionsEditor, EffectsEditor, ExpressionSelect, Field, SceneSelect, ValueInput } from "./ui";
import { useAssetUrl } from "./util";
import { useWorkspace } from "./workspaceContext";

export function Inspector() {
  const { project } = useProject();
  const ui = useWorkspace();
  const s = ui.selection;
  return (
    <div className="ed-inspector">
      {s.kind === "event" && <EventInspector eventId={s.id} />}
      {s.kind === "scene" && <SceneInspector sceneId={s.id} />}
      {s.kind === "character" && <CharacterInspector characterId={s.id} />}
      {s.kind === "variable" && <VariableInspector variableId={s.id} />}
      {s.kind === "asset" && <AssetInspector assetId={s.id} />}
      {s.kind === "template" && <TemplateInspector templateId={s.id} />}
      {s.kind === "project" && <ProjectInspector key={project.meta.createdAt} />}
    </div>
  );
}

function Missing({ what }: { what: string }) {
  const ui = useWorkspace();
  return <p className="ed-muted">This {what} no longer exists. <button className="ed-link" onClick={() => ui.select({ kind: "project" })}>Show project</button></p>;
}

function Notes({ value, onChange, label = "Writer note" }: { value: string; onChange: (value: string) => void; label?: string }) {
  return (
    <Field label={`📝 ${label}`} hint="Never shown to players and never exported.">
      <textarea className="ed-note" rows={2} maxLength={2000} value={value} placeholder="Foreshadow the ending here…" onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

function ProjectInspector() {
  const { project, update, id } = useProject();
  const set = (patch: Partial<Project["meta"]>, key: string) => update((p) => ({ ...p, meta: { ...p.meta, ...patch } }), `meta:${key}`);
  return (
    <>
      <h3>Project</h3>
      <Field label="Title"><input value={project.meta.title} maxLength={120} onChange={(e) => set({ title: e.target.value }, "title")} /></Field>
      <Field label="Author"><input value={project.meta.author} maxLength={120} onChange={(e) => set({ author: e.target.value }, "author")} /></Field>
      <Field label="Description"><textarea rows={3} maxLength={2000} value={project.meta.description} onChange={(e) => set({ description: e.target.value }, "description")} /></Field>
      <div className="ed-grid2">
        <Field label="Version"><input value={project.meta.version} maxLength={32} onChange={(e) => set({ version: e.target.value }, "version")} /></Field>
        <Field label="Text speed" hint="Characters per second">
          <input type="number" min={5} max={400} value={project.settings.textSpeed}
            onChange={(e) => update((p) => ({ ...p, settings: { ...p.settings, textSpeed: Math.max(5, Math.min(400, Number(e.target.value) || 45)) } }), "speed")} /></Field>
      </div>
      <Field label="Start scene"><SceneSelect project={project} value={project.settings.startSceneId} none="Choose…"
        onChange={(id) => update((p) => ({ ...p, settings: { ...p.settings, startSceneId: id } }))} /></Field>
      <Field label="Cover picture"><AssetSelect project={project} kinds={IMAGE_TYPES} value={project.meta.coverAssetId} onChange={(cover) => set({ coverAssetId: cover }, "cover")} /></Field>
      <h4>Private link</h4>
      <p className="ed-muted">Anyone with this link can edit the project. Keep it to yourself and your collaborators.</p>
      <code className="ed-code">{`${window.location.origin}${window.location.pathname}#/editor?project=${id}`}</code>
    </>
  );
}

function SceneInspector({ sceneId }: { sceneId: string }) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const scene = project.scenes.find((s) => s.id === sceneId);
  if (!scene) return <Missing what="scene" />;
  const set = (patch: Partial<typeof scene>, key = "") => update((p) => updateScene(p, scene.id, patch), key && `scene:${key}:${scene.id}`);
  const incoming = project.scenes.filter((s) => s.next === scene.id || s.events.some((e) =>
    (e.type === "choice" && e.options.some((o) => o.target === scene.id)) || ((e.type === "jump" || e.type === "call") && e.target === scene.id)
    || (e.type === "condition" && (e.thenTarget === scene.id || e.elseTarget === scene.id))));
  return (
    <>
      <h3>🎬 Scene</h3>
      <Field label="Name"><input value={scene.name} maxLength={120} onChange={(e) => set({ name: e.target.value }, "name")} /></Field>
      <Field label="Chapter"><input list="ed-chapters" value={scene.chapter} maxLength={120} onChange={(e) => set({ chapter: e.target.value }, "chapter")} /></Field>
      <Field label="When the scene ends, go to" hint="Choices, conditions and jumps inside the scene can lead elsewhere first.">
        <SceneSelect project={project} value={scene.next} none="End the story here" onChange={(next) => set({ next })} />
      </Field>
      <Field label="Tags" hint="Comma-separated; searchable.">
        <input value={scene.tags.join(", ")} onChange={(e) => set({ tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 20).map((t) => t.slice(0, 40)) }, "tags")} />
      </Field>
      <Notes value={scene.notes} onChange={(notes) => set({ notes }, "notes")} />
      <p className="ed-muted">Reached from: {incoming.length ? incoming.map((s) => sceneLabel(s)).join(", ") : project.settings.startSceneId === scene.id ? "the start" : "nowhere yet"}</p>
      {scene.source && <p className="ed-faint">From {scene.source.path}{scene.source.section ? ` › ${scene.source.section}` : ""}</p>}
      <div className="ed-row" style={{ marginTop: 10 }}>
        <button className="ed-button" onClick={() => { ui.openScene(scene.id); ui.play({ from: { sceneId: scene.id, index: 0 } }); }}>▶ Play scene</button>
        <button className="ed-button" disabled={!scene.events.length} onClick={() => {
          const name = window.prompt("Template name", scene.name);
          if (!name) return;
          update((p) => ({ ...p, templates: [...p.templates, makeTemplate(p, name, scene.events)] }));
          ui.toast(`Saved “${name}” as a reusable template.`);
        }}>Save as template</button>
      </div>
    </>
  );
}

function EventInspector({ eventId }: { eventId: string }) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const scene = project.scenes.find((s) => s.events.some((e) => e.id === eventId));
  const event = scene?.events.find((e) => e.id === eventId);
  if (!scene || !event) return <Missing what="event" />;
  const index = scene.events.indexOf(event);
  const set = (patch: Partial<StoryEvent>, key = "") => update((p) => updateEvent(p, event.id, patch), key && `event:${key}:${event.id}`);
  const meta = EVENT_META[event.type];

  return (
    <>
      <h3><span aria-hidden="true">{meta.icon}</span> {meta.label}</h3>
      <p className="ed-faint" style={{ marginTop: -6 }}>{meta.hint} Event {index + 1} of {scene.events.length} in “{scene.name}”.</p>
      {event.type === "dialogue" && <>
        <Field label="Speaker"><CharacterSelect project={project} value={event.speakerId} none="Narration" onChange={(speakerId) => set({ speakerId, expression: "" })} /></Field>
        {event.speakerId && <Field label="Expression"><ExpressionSelect project={project} characterId={event.speakerId} value={event.expression} onChange={(expression) => set({ expression })} /></Field>}
        <Field label="Dialogue"><textarea rows={4} maxLength={4000} value={event.text} onChange={(e) => set({ text: e.target.value }, "text")} /></Field>
        <Field label="Voice line"><AssetSelect project={project} kinds={AUDIO_TYPES} value={event.voiceAssetId} onChange={(voiceAssetId) => set({ voiceAssetId })} /></Field>
        <div className="ed-grid2">
          <Field label="Text speed" hint="Empty uses the project's">
            <input type="number" min={5} max={400} value={event.textSpeed ?? ""} placeholder={String(project.settings.textSpeed)}
              onChange={(e) => set({ textSpeed: e.target.value ? Math.max(5, Math.min(400, Number(e.target.value))) : null }, "speed")} /></Field>
          <label className="ed-field"><span>Auto advance</span><span className="ed-row"><input type="checkbox" checked={event.autoAdvance} onChange={(e) => set({ autoAdvance: e.target.checked })} /> Continue by itself</span></label>
        </div>
      </>}
      {event.type === "background" && <>
        <Field label="Picture"><AssetSelect project={project} kinds={IMAGE_TYPES} value={event.assetId} none={event.assetHint ? `Needs: ${event.assetHint}` : "None"} onChange={(assetId) => set({ assetId })} /></Field>
        {!event.assetId && <Field label="What it should show" hint="Kept until you pick a picture, so you and DecaLove AI know what's needed.">
          <input value={event.assetHint} maxLength={120} onChange={(e) => set({ assetHint: e.target.value }, "hint")} /></Field>}
        {!event.assetId && event.assetHint && <Suggestions hint={event.assetHint} kinds={IMAGE_TYPES} onPick={(assetId) => set({ assetId })} />}
        <div className="ed-grid2">
          <Field label="Transition"><select value={event.transition} onChange={(e) => set({ transition: e.target.value as typeof event.transition })}>
            {["none", "fade", "dissolve", "slide-left", "slide-right"].map((t) => <option key={t}>{t}</option>)}</select></Field>
          <Field label="Duration (s)"><input type="number" min={0} max={10} step={0.1} value={event.duration} onChange={(e) => set({ duration: Math.max(0, Math.min(10, Number(e.target.value))) }, "duration")} /></Field>
          <Field label="Tint"><span className="ed-row"><input type="checkbox" checked={event.tint !== null} onChange={(e) => set({ tint: e.target.checked ? "#b08a5a" : null })} />
            {event.tint !== null && <input type="color" value={event.tint} aria-label="Tint colour" style={{ width: 48, padding: 0 }} onChange={(e) => set({ tint: e.target.value }, "tint")} />}</span></Field>
          <Field label={`Blur ${event.blur}`}><input type="range" min={0} max={20} value={event.blur} onChange={(e) => set({ blur: Number(e.target.value) }, "blur")} /></Field>
        </div>
      </>}
      {event.type === "show" && <>
        <Field label="Character"><CharacterSelect project={project} value={event.characterId} onChange={(characterId) => set({ characterId, expression: "" })} /></Field>
        <Field label="Expression"><ExpressionSelect project={project} characterId={event.characterId} value={event.expression} onChange={(expression) => set({ expression })} /></Field>
        <Field label="Position">
          <div className="ed-row">{POSITIONS.map((p) => <button key={p.id} className="ed-button small" aria-pressed={Math.abs(event.x - p.x) < 0.01} onClick={() => set({ x: p.x })}>{p.label}</button>)}</div>
        </Field>
        <div className="ed-grid2">
          <Field label={`Horizontal ${Math.round(event.x * 100)}%`}><input type="range" min={0} max={1} step={0.01} value={event.x} onChange={(e) => set({ x: Number(e.target.value) }, "x")} /></Field>
          <Field label={`Size ${Math.round(event.scale * 100)}%`}><input type="range" min={0.3} max={2} step={0.05} value={event.scale} onChange={(e) => set({ scale: Number(e.target.value) }, "scale")} /></Field>
          <Field label="Layer"><input type="number" min={0} max={9} value={event.layer} onChange={(e) => set({ layer: Math.max(0, Math.min(9, Number(e.target.value))) })} /></Field>
          <Field label="Transition"><select value={event.transition} onChange={(e) => set({ transition: e.target.value as typeof event.transition })}>
            {["none", "fade", "dissolve"].map((t) => <option key={t}>{t}</option>)}</select></Field>
        </div>
        <label className="ed-row"><input type="checkbox" checked={event.flip} onChange={(e) => set({ flip: e.target.checked })} /> Mirror the sprite</label>
      </>}
      {event.type === "hide" && <>
        <Field label="Character"><CharacterSelect project={project} value={event.characterId} onChange={(characterId) => set({ characterId })} /></Field>
        <Field label="Transition"><select value={event.transition} onChange={(e) => set({ transition: e.target.value as typeof event.transition })}>
          {["none", "fade", "dissolve"].map((t) => <option key={t}>{t}</option>)}</select></Field>
      </>}
      {event.type === "choice" && <ChoiceFields event={event} set={set} />}
      {event.type === "condition" && <>
        <h4>Check</h4>
        <ConditionsEditor project={project} conditions={event.conditions} onChange={(conditions) => set({ conditions })} empty="Add something to check." />
        <Field label="If true, go to"><SceneSelect project={project} value={event.thenTarget} onChange={(thenTarget) => set({ thenTarget })} /></Field>
        <Field label="Otherwise, go to"><SceneSelect project={project} value={event.elseTarget} onChange={(elseTarget) => set({ elseTarget })} /></Field>
      </>}
      {event.type === "set" && <SetFields event={event} set={set} />}
      {(event.type === "jump" || event.type === "call") && (
        <Field label={event.type === "jump" ? "Continue in" : "Play, then come back"}><SceneSelect project={project} value={event.target} none="Choose a scene…" onChange={(target) => set({ target })} /></Field>
      )}
      {event.type === "music" && <>
        <Field label="Action"><select value={event.action} onChange={(e) => set({ action: e.target.value as "play" | "stop" })}><option value="play">Play</option><option value="stop">Stop</option></select></Field>
        {event.action === "play" && <>
          <Field label="Track"><AssetSelect project={project} kinds={AUDIO_TYPES} value={event.assetId} none={event.assetHint ? `Needs: ${event.assetHint}` : "None"} onChange={(assetId) => set({ assetId })} /></Field>
          {!event.assetId && event.assetHint && <Suggestions hint={event.assetHint} kinds={AUDIO_TYPES} onPick={(assetId) => set({ assetId })} />}
          <label className="ed-row"><input type="checkbox" checked={event.loop} onChange={(e) => set({ loop: e.target.checked })} /> Loop</label>
          <Field label={`Volume ${Math.round(event.volume * 100)}%`}><input type="range" min={0} max={1} step={0.05} value={event.volume} onChange={(e) => set({ volume: Number(e.target.value) }, "volume")} /></Field>
        </>}
        <Field label="Fade (s)"><input type="number" min={0} max={10} step={0.1} value={event.fade} onChange={(e) => set({ fade: Math.max(0, Math.min(10, Number(e.target.value))) }, "fade")} /></Field>
      </>}
      {event.type === "sound" && <>
        <Field label="Sound"><AssetSelect project={project} kinds={AUDIO_TYPES} value={event.assetId} none={event.assetHint ? `Needs: ${event.assetHint}` : "None"} onChange={(assetId) => set({ assetId })} /></Field>
        {!event.assetId && event.assetHint && <Suggestions hint={event.assetHint} kinds={AUDIO_TYPES} onPick={(assetId) => set({ assetId })} />}
        <Field label={`Volume ${Math.round(event.volume * 100)}%`}><input type="range" min={0} max={1} step={0.05} value={event.volume} onChange={(e) => set({ volume: Number(e.target.value) }, "volume")} /></Field>
      </>}
      {event.type === "wait" && <Field label="Seconds"><input type="number" min={0} max={30} step={0.1} value={event.seconds} onChange={(e) => set({ seconds: Math.max(0, Math.min(30, Number(e.target.value))) }, "seconds")} /></Field>}
      {event.type === "ending" && <>
        <Field label="Ending title"><input value={event.title} maxLength={120} onChange={(e) => set({ title: e.target.value }, "title")} /></Field>
        <Field label="Kind"><select value={event.kind} onChange={(e) => set({ kind: e.target.value as typeof event.kind })}>
          {["normal", "good", "bad", "true", "secret"].map((k) => <option key={k}>{k}</option>)}</select></Field>
      </>}
      {event.type === "return" && <p className="ed-muted">Goes back to the scene that called this one. Outside a call, it ends the story.</p>}
      <Notes value={event.note} onChange={(note) => set({ note }, "note")} />
      <div className="ed-row">
        <button className="ed-button" onClick={() => ui.play({ from: { sceneId: scene.id, index } })}>▶ Play from here</button>
        <button className="ed-button" onClick={() => update((p) => insertEvents(p, scene.id, index + 1, cloneEvents([event], p)))}>Duplicate</button>
        <button className="ed-button" disabled={index === 0} title="Move this event and everything after it into a new scene" onClick={() => {
          const [next, created] = splitScene(project, event.id);
          if (created) { update(() => next); ui.openScene(created.id); ui.toast(`Split into “${created.name}”.`); }
        }}>Split scene here</button>
        <button className="ed-button danger" onClick={() => { update((p) => removeEvents(p, [event.id])); ui.select({ kind: "scene", id: scene.id }); }}>Delete</button>
      </div>
    </>
  );
}

function Suggestions({ hint, kinds, onPick }: { hint: string; kinds: string[]; onPick: (assetId: string) => void }) {
  const { project } = useProject();
  const words = hint.toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 2);
  const ranked = project.assets.filter((a) => kinds.includes(a.contentType))
    .map((a) => ({ a, score: words.filter((w) => `${a.name} ${a.tags.join(" ")}`.toLowerCase().includes(w)).length }))
    .filter((x) => x.score > 0).sort((x, y) => y.score - x.score).slice(0, 4);
  if (!ranked.length) return <p className="ed-faint">No uploaded file matches “{hint}” yet.</p>;
  return (
    <div className="ed-field"><span>Possible matches</span>
      <div className="ed-row">{ranked.map(({ a }, i) => <button key={a.id} className="ed-button small" onClick={() => onPick(a.id)}>{i === 0 ? "✓ " : ""}{a.name}</button>)}</div>
    </div>
  );
}

function ChoiceFields({ event, set }: { event: Extract<StoryEvent, { type: "choice" }>; set: (patch: Partial<StoryEvent>, key?: string) => void }) {
  const { project } = useProject();
  const setOption = (index: number, patch: Partial<ChoiceOption>, key = "") =>
    set({ options: event.options.map((o, i) => (i === index ? { ...o, ...patch } : o)) }, key && `${key}:${index}`);
  return (
    <>
      <Field label="Prompt" hint="Optional: what the player is deciding."><input value={event.prompt} maxLength={300} onChange={(e) => set({ prompt: e.target.value }, "prompt")} /></Field>
      <h4>Options</h4>
      {event.options.map((option, index) => (
        <div className="ed-option" key={option.id}>
          <div className="ed-row">
            <strong>{index + 1}</strong>
            <input aria-label={`Option ${index + 1} text`} value={option.text} maxLength={200} placeholder="What the player can do" style={{ flex: 1 }}
              onChange={(e) => setOption(index, { text: e.target.value }, "option-text")} />
            <button className="ed-icon" aria-label={`Move option ${index + 1} up`} disabled={index === 0} onClick={() => {
              const options = [...event.options]; [options[index - 1], options[index]] = [options[index], options[index - 1]]; set({ options });
            }}>↑</button>
            <button className="ed-icon" aria-label={`Remove option ${index + 1}`} disabled={event.options.length <= 1} onClick={() => set({ options: event.options.filter((_, i) => i !== index) })}>✕</button>
          </div>
          <Field label="Leads to"><SceneSelect project={project} value={option.target} onChange={(target) => setOption(index, { target })} /></Field>
          <details open={option.conditions.length > 0 || option.effects.length > 0}>
            <summary className="ed-link">Requirements & consequences</summary>
            <h4>Only offered when</h4>
            <ConditionsEditor project={project} conditions={option.conditions} onChange={(conditions) => setOption(index, { conditions })} />
            <h4>Picking it changes</h4>
            <EffectsEditor project={project} effects={option.effects} onChange={(effects) => setOption(index, { effects })} />
          </details>
        </div>
      ))}
      {event.options.length < 8 && <button className="ed-button" onClick={() => set({ options: [...event.options, makeOption(`Option ${event.options.length + 1}`)] })}>+ Option</button>}
    </>
  );
}

function SetFields({ event, set }: { event: Extract<StoryEvent, { type: "set" }>; set: (patch: Partial<StoryEvent>, key?: string) => void }) {
  const { project } = useProject();
  const variable = project.variables.find((v) => v.id === event.variableId);
  if (!project.variables.length) return <p className="ed-muted">Create a variable in the Variables tab first.</p>;
  return (
    <>
      <Field label="Variable"><select value={event.variableId ?? ""} onChange={(e) => {
        const next = project.variables.find((v) => v.id === e.target.value);
        set({ variableId: next?.id ?? null, op: next && (next.type === "integer" || next.type === "float") ? "add" : "set",
          value: next ? (next.type === "integer" || next.type === "float" ? 1 : initialFor(next.type, next.options)) : null });
      }}>
        <option value="">Choose…</option>{project.variables.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></Field>
      <Field label="Operation"><select value={event.op} onChange={(e) => set({ op: e.target.value as typeof event.op })}>
        <option value="set">set to</option><option value="add">add</option><option value="subtract">subtract</option><option value="toggle">toggle</option></select></Field>
      {event.op !== "toggle" && <Field label="Value"><ValueInput variable={variable} value={event.value} onChange={(value) => set({ value }, "value")} /></Field>}
    </>
  );
}

function CharacterInspector({ characterId }: { characterId: string }) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const file = useRef<HTMLInputElement>(null);
  const pendingExpression = useRef<string>("");
  const character = project.characters.find((c) => c.id === characterId);
  if (!character) return <Missing what="character" />;
  const set = (patch: Partial<typeof character>, key = "") => update((p) => updateCharacter(p, character.id, patch), key && `character:${key}:${character.id}`);
  const uses = characterUses(project, character.id);
  return (
    <>
      <h3><span className="ed-swatch" style={{ background: character.color }} /> {characterLabel(character)}</h3>
      <div className="ed-grid2">
        <Field label="Name"><input value={character.name} maxLength={60} onChange={(e) => set({ name: e.target.value }, "name")} /></Field>
        <Field label="Display name" hint="In the dialogue box"><input value={character.displayName} maxLength={60} placeholder={character.name} onChange={(e) => set({ displayName: e.target.value }, "display")} /></Field>
        <Field label="Name colour"><input type="color" value={character.color} onChange={(e) => set({ color: e.target.value }, "color")} style={{ height: 32, padding: 2 }} /></Field>
        <Field label="Default position"><select value={POSITIONS.find((p) => Math.abs(p.x - character.defaultX) < 0.01)?.id ?? ""} onChange={(e) => set({ defaultX: POSITIONS.find((p) => p.id === e.target.value)?.x ?? 0.5 })}>
          {POSITIONS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</select></Field>
      </div>
      <h4>Expressions & sprites</h4>
      <div className="ed-expressions">
        {character.expressions.map((expression, index) => {
          const asset = project.assets.find((a) => a.id === expression.assetId);
          return (
            <div className="ed-expression" key={expression.name}>
              {asset ? <AssetThumb asset={asset} size={44} /> : <span className="ed-thumb" style={{ width: 44, height: 44, background: character.color, opacity: .5 }} />}
              <span><b>{expression.name}</b>{character.defaultExpression === expression.name && <span className="ed-faint"> · default</span>}</span>
              <span className="ed-row" style={{ flexWrap: "nowrap" }}>
                <AssetSelect project={project} kinds={IMAGE_TYPES} value={expression.assetId} label={`Sprite for ${expression.name}`}
                  onChange={(assetId) => set({ expressions: character.expressions.map((e, i) => (i === index ? { ...e, assetId } : e)) })} />
                <button className="ed-icon" title="Upload a sprite" aria-label={`Upload a sprite for ${expression.name}`} onClick={() => { pendingExpression.current = expression.name; file.current?.click(); }}>⇪</button>
              </span>
              <button className="ed-icon" aria-label={`Remove ${expression.name}`} disabled={character.expressions.length <= 1}
                onClick={() => set({ expressions: character.expressions.filter((_, i) => i !== index) })}>✕</button>
            </div>
          );
        })}
      </div>
      <input ref={file} hidden type="file" accept="image/png,image/jpeg,image/webp,image/gif" aria-label="Upload sprite" onChange={(e) => {
        const chosen = e.target.files?.[0];
        e.target.value = "";
        if (!chosen) return;
        void ui.upload([chosen], "sprite").then(([asset]) => {
          if (asset) update((p) => updateCharacter(p, character.id, { expressions: character.expressions.map((x) => (x.name === pendingExpression.current ? { ...x, assetId: asset.id } : x)) }));
        });
      }} />
      <div className="ed-row" style={{ margin: "8px 0" }}>
        <button className="ed-button small" disabled={character.expressions.length >= 40} onClick={() => {
          const name = window.prompt("Expression name (e.g. happy, sad, angry, surprised)", "happy");
          const clean = name?.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_").slice(0, 40);
          if (!clean || character.expressions.some((e) => e.name === clean)) return;
          set({ expressions: [...character.expressions, { name: clean, assetId: null }] });
        }}>+ Expression</button>
        <label className="ed-row ed-faint">Default <select value={character.defaultExpression} style={{ width: "auto" }} onChange={(e) => set({ defaultExpression: e.target.value })}>
          {character.expressions.map((e) => <option key={e.name}>{e.name}</option>)}</select></label>
      </div>
      <Field label="Description"><textarea rows={3} maxLength={4000} value={character.description} onChange={(e) => set({ description: e.target.value }, "description")} /></Field>
      <Field label="Personality"><textarea rows={2} maxLength={2000} value={character.personality} onChange={(e) => set({ personality: e.target.value }, "personality")} /></Field>
      <Field label="Dialogue style"><textarea rows={2} maxLength={1000} value={character.voiceStyle} onChange={(e) => set({ voiceStyle: e.target.value }, "voice")} /></Field>
      <Notes value={character.notes} onChange={(notes) => set({ notes }, "notes")} />
      {character.source && <p className="ed-faint">From {character.source.path}</p>}
      <p className="ed-muted">{uses} events use {characterLabel(character)}.</p>
      <button className="ed-button danger" onClick={() => {
        if (window.confirm(uses ? `Delete ${character.name}? Their ${uses} lines become narration and their stage events are removed. You can undo this.` : `Delete ${character.name}?`)) {
          update((p) => deleteCharacter(p, character.id));
          ui.select({ kind: "project" });
        }
      }}>Delete character</button>
    </>
  );
}

function VariableInspector({ variableId }: { variableId: string }) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const variable = project.variables.find((v) => v.id === variableId);
  if (!variable) return <Missing what="variable" />;
  const set = (patch: Partial<Variable>, key = "") => update((p) => updateVariable(p, variable.id, patch), key && `variable:${key}:${variable.id}`);
  const uses = variableUses(project, variable.id);
  return (
    <>
      <h3>＝ Variable</h3>
      <Field label="Name" hint="Letters, digits and underscores.">
        <input value={variable.name} maxLength={60} onChange={(e) => set({ name: e.target.value.replace(/[^A-Za-z0-9_]/g, "_") }, "name")} /></Field>
      <Field label="Type"><select value={variable.type} onChange={(e) => {
        const type = e.target.value as VariableType;
        const options = type === "enum" && !variable.options.length ? ["first", "second"] : variable.options;
        set({ type, options, initial: initialFor(type, options) });
      }}>{["boolean", "integer", "float", "string", "enum"].map((t) => <option key={t}>{t}</option>)}</select></Field>
      {variable.type === "enum" && <Field label="Values" hint="Comma-separated.">
        <input value={variable.options.join(", ")} onChange={(e) => {
          const options = e.target.value.split(",").map((o) => o.trim()).filter(Boolean).slice(0, 30);
          set({ options, initial: options.includes(String(variable.initial)) ? variable.initial : options[0] ?? "" }, "options");
        }} /></Field>}
      <Field label="Starts at"><ValueInput variable={variable} value={variable.initial} onChange={(initial) => set({ initial }, "initial")} /></Field>
      <Field label="Description"><textarea rows={2} maxLength={500} value={variable.description} onChange={(e) => set({ description: e.target.value }, "description")} /></Field>
      <p className="ed-muted">Used {uses} time{uses === 1 ? "" : "s"}.</p>
      <button className="ed-button danger" disabled={uses > 0} title={uses ? "Remove its uses first" : undefined} onClick={() => {
        update((p) => ({ ...p, variables: p.variables.filter((v) => v.id !== variable.id) }));
        ui.select({ kind: "project" });
      }}>Delete variable</button>
    </>
  );
}

function AssetInspector({ assetId }: { assetId: string }) {
  const { project, update, id } = useProject();
  const ui = useWorkspace();
  const url = useAssetUrl();
  const asset = project.assets.find((a) => a.id === assetId);
  if (!asset) return <Missing what="asset" />;
  const set = (patch: Partial<Asset>, key = "") => update((p) => updateAsset(p, asset.id, patch), key && `asset:${key}:${asset.id}`);
  const uses = assetUses(project, asset.id);
  const scene = project.scenes.find((s) => s.id === ui.sceneId);
  return (
    <>
      <h3>{isAudio(asset) ? "♪" : "🖼"} {asset.name}</h3>
      {isAudio(asset) ? <audio controls src={url(asset.id)} style={{ width: "100%" }} /> : <img className="ed-preview-asset" src={url(asset.id)} alt={asset.name} />}
      <Field label="Name"><input value={asset.name} maxLength={200} onChange={(e) => set({ name: e.target.value }, "name")} /></Field>
      <Field label="Category"><select value={asset.category} onChange={(e) => set({ category: e.target.value as Asset["category"] })}>
        {ASSET_CATEGORIES.filter((c) => c.audio === isAudio(asset) || c.id === "other").map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}</select></Field>
      <Field label="Tags" hint="Comma-separated, e.g. school, night"><input value={asset.tags.join(", ")} onChange={(e) => set({ tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 20).map((t) => t.slice(0, 40)) }, "tags")} /></Field>
      <Notes value={asset.notes} onChange={(notes) => set({ notes }, "notes")} />
      <p className="ed-faint">{asset.contentType} · {Math.round(asset.size / 1024)} KB · <a href={editorApi.assetUrl(id, asset.id)} target="_blank" rel="noreferrer">open file</a></p>
      <p className="ed-muted">{uses.length ? `Used in: ${uses.join(", ")}` : "Not used anywhere yet."}</p>
      {scene && <button className="ed-button" onClick={() => {
        const index = ui.selection.kind === "event" ? scene.events.findIndex((e) => e.id === (ui.selection as { id: string }).id) + 1 : scene.events.length;
        const created = eventForDrop(project, { asset });
        if (created) update((p) => insertEvents(p, scene.id, index || scene.events.length, [created]));
      }}>Use in “{scene.name}”</button>}
      <button className="ed-button danger" style={{ marginLeft: 6 }} onClick={() => {
        if (window.confirm(uses.length ? `Remove “${asset.name}” from the project? ${uses.length} places use it and will need another file. You can undo this.` : `Remove “${asset.name}” from the project?`)) {
          update((p) => deleteAsset(p, asset.id));
          ui.select({ kind: "project" });
        }
      }}>Remove</button>
    </>
  );
}

function TemplateInspector({ templateId }: { templateId: string }) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const template = project.templates.find((t) => t.id === templateId);
  if (!template) return <Missing what="template" />;
  const scene = project.scenes.find((s) => s.id === ui.sceneId);
  return (
    <>
      <h3>Template</h3>
      <Field label="Name"><input value={template.name} maxLength={80} onChange={(e) => update((p) => ({ ...p, templates: p.templates.map((t) => (t.id === template.id ? { ...t, name: e.target.value } : t)) }), `template:${template.id}`)} /></Field>
      <Field label="Description"><textarea rows={2} maxLength={300} value={template.description} onChange={(e) => update((p) => ({ ...p, templates: p.templates.map((t) => (t.id === template.id ? { ...t, description: e.target.value } : t)) }), `template-d:${template.id}`)} /></Field>
      <ol className="ed-muted">{template.events.map((e) => <li key={e.id}>{describeEvent(project, e)}</li>)}</ol>
      <div className="ed-row">
        {scene && <button className="ed-button primary" onClick={() => update((p) => insertEvents(p, scene.id, scene.events.length, cloneEvents(template.events, p)))}>Insert into “{scene.name}”</button>}
        <button className="ed-button danger" onClick={() => { update((p) => ({ ...p, templates: p.templates.filter((t) => t.id !== template.id) })); ui.select({ kind: "project" }); }}>Delete</button>
      </div>
    </>
  );
}
