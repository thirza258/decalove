/**
 * A scene: the stage as it looks at the selected moment, and the sequence of events.
 *
 * Writing dialogue is typing: Enter starts the next line (with the other speaker),
 * Backspace on an empty line removes it, and a pasted conversation becomes lines.
 * Everything can be dragged: events to reorder them, characters and assets from the
 * left onto the stage or into the list to create the right event.
 */

import { useLayoutEffect, useRef, useState } from "react";
import type { ClipboardEvent, DragEvent as ReactDragEvent, KeyboardEvent, PointerEvent as ReactPointerEvent } from "react";
import { DRAG, eventForDrop, nearestPosition } from "./dnd";
import { addScene, deleteScene, duplicateScene, insertEvents, insertTemplate, moveEvent, parseDialogue, removeEvents, updateEvent, updateScene } from "./edit";
import { EVENT_META, EVENT_ORDER, POSITIONS, characterLabel, cloneEvents, describeEvent, makeEvent, spriteFor } from "./model";
import type { DialogueEvent, Project, Scene, StoryEvent } from "./model";
import { useProject } from "./projectContext";
import { stageAt } from "./runtime";
import type { StageState } from "./runtime";
import { useAssetUrl } from "./util";
import { useWorkspace } from "./workspaceContext";

export function StagePreview({ project, stage, line, selectedCharacter, onDrop, onMoveCharacter, onPickCharacter, label }: {
  project: Project; stage: StageState; line: DialogueEvent | null; selectedCharacter?: string | null; label?: string;
  onDrop?: (event: ReactDragEvent, x: number) => void; onMoveCharacter?: (characterId: string, x: number) => void;
  onPickCharacter?: (characterId: string) => void;
}) {
  const url = useAssetUrl();
  const box = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState(false);
  const [dragging, setDragging] = useState<{ id: string; x: number } | null>(null);
  const background = project.assets.find((a) => a.id === stage.background);
  const fraction = (clientX: number) => {
    const rect = box.current!.getBoundingClientRect();
    return Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  };
  const speaker = project.characters.find((c) => c.id === line?.speakerId);
  return (
    <div ref={box} className={`ed-stage${over ? " over" : ""}`} aria-label={label ?? "Stage preview"} role="img"
      onDragOver={(e) => { if (onDrop) { e.preventDefault(); setOver(true); } }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { setOver(false); if (onDrop) { e.preventDefault(); onDrop(e, fraction(e.clientX)); } }}>
      {background ? (
        <img className="ed-stage-bg" src={url(background.id)} alt="" draggable={false}
          style={{ filter: stage.blur ? `blur(${stage.blur / 3}px)` : undefined }} />
      ) : (
        <div className="ed-stage-empty">
          <b>{stage.backgroundHint ? `Background: ${stage.backgroundHint}` : "No background"}</b>
          <span>{onDrop ? "Drag a picture or a character here" : ""}</span>
        </div>
      )}
      {stage.tint && <div style={{ position: "absolute", inset: 0, background: stage.tint, mixBlendMode: "multiply", opacity: .45 }} />}
      {[...stage.characters].sort((a, b) => a.layer - b.layer).map((placed) => {
        const character = project.characters.find((c) => c.id === placed.id);
        const sprite = spriteFor(character, placed.expression);
        const x = dragging?.id === placed.id ? dragging.x : placed.x;
        return (
          <div key={placed.id} className={`ed-stage-char${selectedCharacter === placed.id ? " selected" : ""}`}
            style={{ left: `${x * 100}%`, zIndex: placed.layer + 1, transform: `translateX(-50%) scale(${placed.scale}) scaleX(${placed.flip ? -1 : 1})` }}
            title={`${characterLabel(character, placed.id)} · drag to move`}
            onPointerDown={(e: ReactPointerEvent) => {
              if (!onMoveCharacter) return;
              (e.target as HTMLElement).setPointerCapture(e.pointerId);
              setDragging({ id: placed.id, x: placed.x });
              onPickCharacter?.(placed.id);
            }}
            onPointerMove={(e) => { if (dragging?.id === placed.id) setDragging({ id: placed.id, x: fraction(e.clientX) }); }}
            onPointerUp={(e) => {
              if (dragging?.id !== placed.id) return;
              const raw = fraction(e.clientX);
              onMoveCharacter?.(placed.id, e.altKey ? Math.round(raw * 100) / 100 : nearestPosition(raw));
              setDragging(null);
            }}>
            {sprite ? <img src={url(sprite)} alt={characterLabel(character)} draggable={false} /> : (
              <div className="ed-stage-silhouette" style={{ background: `linear-gradient(180deg, ${character?.color ?? "#5a6c8a"}, #10141f)` }}>
                <b>{characterLabel(character, "?").charAt(0)}</b><span>{placed.expression || "neutral"}</span>
              </div>
            )}
          </div>
        );
      })}
      {line && (
        <div className="ed-stage-box">
          {line.speakerId && <strong style={{ color: speaker?.color }}>{characterLabel(speaker, line.speakerId)}</strong>}
          <span style={{ fontStyle: line.speakerId ? undefined : "italic" }}>{line.text || "…"}</span>
        </div>
      )}
      {label && <span className="ed-stage-tag">{label}</span>}
    </div>
  );
}

function AutoText({ value, onChange, onKeyDown, onPaste, label, focus, placeholder }: {
  value: string; onChange: (value: string) => void; label: string; focus: boolean; placeholder?: string;
  onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void; onPaste: (event: ClipboardEvent<HTMLTextAreaElement>) => void;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${element.scrollHeight + 2}px`;
  }, [value]);
  useLayoutEffect(() => {
    if (focus && ref.current && document.activeElement !== ref.current) {
      ref.current.focus();
      ref.current.setSelectionRange(ref.current.value.length, ref.current.value.length);
    }
  }, [focus]);
  return <textarea ref={ref} rows={1} aria-label={label} value={value} maxLength={4000} placeholder={placeholder}
    data-dialogue="true" onChange={(e) => onChange(e.target.value)} onKeyDown={onKeyDown} onPaste={onPaste} />;
}

export function SceneView() {
  const { project, update, issues } = useProject();
  const ui = useWorkspace();
  const url = useAssetUrl();
  const scene = project.scenes.find((s) => s.id === ui.sceneId) ?? project.scenes[0];
  const [dropIndex, setDropIndex] = useState<number | null>(null);
  const [inserting, setInserting] = useState<number | null>(null);
  const [paste, setPaste] = useState("");

  if (!scene) {
    return (
      <div className="editor-message" style={{ position: "static" }}>
        <h2>No scenes yet</h2>
        <p>A scene is a place and a moment: a background, who is there, and what they say.</p>
        <button className="ed-button primary" onClick={() => {
          const [next, created] = addScene(project, "Opening", "Chapter 1");
          update(() => next);
          ui.openScene(created.id);
        }}>Add the first scene</button>
      </div>
    );
  }

  const selectedId = ui.selection.kind === "event" ? ui.selection.id : null;
  const selectedIndex = scene.events.findIndex((e) => e.id === selectedId);
  const insertAt = selectedIndex >= 0 ? selectedIndex + 1 : scene.events.length;
  const stage = stageAt(project, scene, selectedIndex >= 0 ? selectedIndex + 1 : scene.events.length);
  const selected = selectedIndex >= 0 ? scene.events[selectedIndex] : null;
  const line = selected?.type === "dialogue" ? selected : null;
  const flagged = new Map<string, "error" | "warning">();
  for (const issue of issues) if (issue.eventId && issue.severity !== "info" && flagged.get(issue.eventId) !== "error") flagged.set(issue.eventId, issue.severity as "error" | "warning");
  const sceneIssues = issues.filter((i) => i.sceneId === scene.id && i.severity !== "info");

  const select = (event: StoryEvent) => ui.select({ kind: "event", id: event.id, sceneId: scene.id });

  function nextSpeaker(before: number): string | null {
    const lines = scene.events.slice(0, before).filter((e): e is DialogueEvent => e.type === "dialogue");
    const last = lines.at(-1);
    const other = [...lines].reverse().find((l) => l.speakerId !== last?.speakerId);
    if (last && other) return other.speakerId;
    // After narration, more narration; in an empty scene, the first of the cast.
    return last ? last.speakerId : project.characters[0]?.id ?? null;
  }

  function insert(events: StoryEvent[], at = insertAt, focus = true) {
    if (!events.length) return;
    update((p) => insertEvents(p, scene.id, at, events));
    const first = events[events.length - 1];
    select(first);
    if (focus && first.type === "dialogue") ui.setFocusEvent(first.id);
  }

  function add(type: StoryEvent["type"], at = insertAt) {
    const onStage = new Set(stageAt(project, scene, at).characters.map((c) => c.id));
    const init: Partial<StoryEvent> = {};
    if (type === "dialogue") Object.assign(init, { speakerId: nextSpeaker(at) });
    if (type === "show") {
      const who = project.characters.find((c) => !onStage.has(c.id)) ?? project.characters[0];
      const used = new Set(stageAt(project, scene, at).characters.map((c) => c.x));
      Object.assign(init, { characterId: who?.id ?? null, x: POSITIONS.map((p) => p.x).find((x) => !used.has(x)) ?? 0.5 });
    }
    if (type === "hide") Object.assign(init, { characterId: [...onStage].at(-1) ?? project.characters[0]?.id ?? null });
    if (type === "music") Object.assign(init, { assetId: project.assets.find((a) => a.category === "music")?.id ?? null });
    if (type === "background") Object.assign(init, { assetId: null });
    insert([makeEvent(type, project, init)], at);
    setInserting(null);
  }

  function dropData(event: ReactDragEvent, at: number, x?: number) {
    const transfer = event.dataTransfer;
    const moved = transfer.getData(DRAG.event);
    if (moved) { update((p) => moveEvent(p, moved, scene.id, at)); return; }
    const template = project.templates.find((t) => t.id === transfer.getData(DRAG.template));
    if (template) { update((p) => insertTemplate(p, template, scene.id, at)); return; }
    const character = project.characters.find((c) => c.id === transfer.getData(DRAG.character));
    const asset = project.assets.find((a) => a.id === transfer.getData(DRAG.asset));
    if (character || asset) {
      const created = eventForDrop(project, { character, asset, x });
      if (created) insert([created], at, false);
      return;
    }
    if (transfer.files.length) {
      void ui.upload([...transfer.files]).then((assets) => {
        const events = assets.map((a) => eventForDrop(project, { asset: a, x })).filter((e): e is StoryEvent => !!e);
        if (events.length) update((p) => insertEvents(p, scene.id, at, cloneEvents(events, p)));
      });
    }
  }

  function moveCharacter(characterId: string, x: number) {
    const governing = [...scene.events.slice(0, stageIndexFor())].reverse()
      .find((e) => e.type === "show" && e.characterId === characterId);
    if (governing) update((p) => updateEvent(p, governing.id, { x } as Partial<StoryEvent>), `stage:${governing.id}`);
    function stageIndexFor() { return selectedIndex >= 0 ? selectedIndex + 1 : scene.events.length; }
  }

  function convertPaste(text: string, at: number, replace?: string) {
    const parsed = parseDialogue(text, project);
    if (!parsed.events.length) return;
    update((p) => {
      let next = parsed.characters.length ? { ...p, characters: [...p.characters, ...parsed.characters] } : p;
      if (replace) next = removeEvents(next, [replace]);
      return insertEvents(next, scene.id, replace ? at - 1 : at, parsed.events);
    });
    select(parsed.events[parsed.events.length - 1]);
    if (parsed.characters.length) ui.toast(`New characters: ${parsed.characters.map((c) => c.name).join(", ")}`);
  }

  const dialogueLines = scene.events.filter((e) => e.type === "dialogue");
  const showSelected = selected?.type === "show" ? selected : null;

  return (
    <div className="ed-scene">
      <div className="ed-scene-head">
        <h2 className="sr-only">Scene {scene.name}</h2>
        <input aria-label="Scene name" value={scene.name} maxLength={120} style={{ width: 220, fontWeight: 650 }}
          onChange={(e) => update((p) => updateScene(p, scene.id, { name: e.target.value }), `scene-name:${scene.id}`)} />
        <input aria-label="Chapter" list="ed-chapters" value={scene.chapter} maxLength={120} placeholder="Chapter" style={{ width: 150 }}
          onChange={(e) => update((p) => updateScene(p, scene.id, { chapter: e.target.value }), `scene-chapter:${scene.id}`)} />
        <datalist id="ed-chapters">{[...new Set(project.scenes.map((s) => s.chapter).filter(Boolean))].map((c) => <option key={c} value={c} />)}</datalist>
        {project.settings.startSceneId === scene.id ? <span className="ed-badge">Start</span>
          : <button className="ed-button small" onClick={() => update((p) => ({ ...p, settings: { ...p.settings, startSceneId: scene.id } }))}>Make start scene</button>}
        {sceneIssues.length > 0 && <span className={`ed-badge ${sceneIssues.some((i) => i.severity === "error") ? "error" : "warning"}`} title={sceneIssues.map((i) => i.message).join("\n")}>⚠ {sceneIssues.length}</span>}
        <span className="ed-spacer" />
        <span className="ed-faint">{scene.events.length} events · {dialogueLines.length} lines</span>
        <button className="ed-button small" onClick={() => ui.play({ from: { sceneId: scene.id, index: 0 } })}>▶ Play scene</button>
        {selectedIndex >= 0 && <button className="ed-button small" onClick={() => ui.play({ from: { sceneId: scene.id, index: selectedIndex } })}>▶ From here</button>}
        <button className="ed-icon" title="Duplicate scene" aria-label="Duplicate scene" onClick={() => {
          const [next, copy] = duplicateScene(project, scene.id);
          if (copy) { update(() => next); ui.openScene(copy.id); }
        }}>⧉</button>
        <button className="ed-icon" title="Delete scene" aria-label="Delete scene" onClick={() => {
          if (window.confirm(`Delete the scene “${scene.name}” and its ${scene.events.length} events? Links to it are cleared. You can undo this.`)) {
            update((p) => deleteScene(p, scene.id));
            ui.select({ kind: "project" });
          }
        }}>🗑</button>
      </div>

      <div className="ed-stage-wrap">
        <StagePreview project={project} stage={stage} line={line}
          selectedCharacter={showSelected?.characterId ?? (line?.speakerId ?? null)}
          label={selectedIndex >= 0 ? `After event ${selectedIndex + 1}` : "End of scene"}
          onDrop={(event, x) => dropData(event, insertAt, x)} onMoveCharacter={moveCharacter}
          onPickCharacter={(id) => {
            const show = [...scene.events.slice(0, selectedIndex >= 0 ? selectedIndex + 1 : scene.events.length)].reverse()
              .find((e) => e.type === "show" && e.characterId === id);
            if (show) select(show);
          }} />
        {showSelected && (
          <div className="ed-stage-bar" role="toolbar" aria-label="Position the character">
            {POSITIONS.map((p) => <button key={p.id} className="ed-button small" aria-pressed={Math.abs(showSelected.x - p.x) < 0.01}
              onClick={() => update((pr) => updateEvent(pr, showSelected.id, { x: p.x } as Partial<StoryEvent>))}>{p.label}</button>)}
            <button className="ed-button small" aria-pressed={showSelected.flip} onClick={() => update((pr) => updateEvent(pr, showSelected.id, { flip: !showSelected.flip } as Partial<StoryEvent>))}>Flip</button>
            <label className="ed-row ed-faint">Size <input type="range" min={0.5} max={1.6} step={0.05} value={showSelected.scale} style={{ width: 90 }}
              onChange={(e) => update((pr) => updateEvent(pr, showSelected.id, { scale: Number(e.target.value) } as Partial<StoryEvent>), `scale:${showSelected.id}`)} /></label>
            <button className="ed-button small" title="Send backward" onClick={() => update((pr) => updateEvent(pr, showSelected.id, { layer: Math.max(0, showSelected.layer - 1) } as Partial<StoryEvent>))}>▼ Layer {showSelected.layer}</button>
            <button className="ed-button small" title="Bring forward" onClick={() => update((pr) => updateEvent(pr, showSelected.id, { layer: Math.min(9, showSelected.layer + 1) } as Partial<StoryEvent>))}>▲</button>
          </div>
        )}
      </div>

      <div className="ed-events" role="list" aria-label={`Events in ${scene.name}`}
        onDragOver={(e) => { e.preventDefault(); if (dropIndex === null) setDropIndex(scene.events.length); }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDropIndex(null); }}
        onDrop={(e) => { e.preventDefault(); const at = dropIndex ?? scene.events.length; setDropIndex(null); dropData(e, at); }}>
        {scene.events.map((event, index) => (
          <div key={event.id}>
            <div className="ed-insert">
              <button aria-label={`Insert before event ${index + 1}`} onClick={() => setInserting(inserting === index ? null : index)}>+ insert</button>
            </div>
            {inserting === index && <TypePicker onPick={(type) => add(type, index)} />}
            <EventRow scene={scene} event={event} index={index} selected={event.id === selectedId}
              flag={flagged.get(event.id)} dropBefore={dropIndex === index}
              onDragOverRow={(after) => setDropIndex(after ? index + 1 : index)}
              onSelect={() => select(event)} nextSpeaker={() => nextSpeaker(index + 1)} onPaste={convertPaste} />
          </div>
        ))}
        {dropIndex === scene.events.length && scene.events.length > 0 && <div className="ed-event drop-before" style={{ minHeight: 4, padding: 0 }} />}
        {!scene.events.length && <p className="ed-muted" style={{ padding: "12px 4px" }}>This scene is empty. Add a background, bring a character on and write the first line — or drag them in from the left.</p>}

        <div className="ed-quickadd" role="toolbar" aria-label="Add an event">
          {EVENT_ORDER.map((type) => (
            <button key={type} className="ed-button small" title={`${EVENT_META[type].hint}${EVENT_META[type].key ? ` (${EVENT_META[type].key})` : ""}`} onClick={() => add(type)}>
              <span aria-hidden="true">{EVENT_META[type].icon}</span> {EVENT_META[type].label}{EVENT_META[type].key && <span className="ed-kbd">{EVENT_META[type].key}</span>}
            </button>
          ))}
          {project.templates.length > 0 && (
            <select aria-label="Insert a template" value="" style={{ width: "auto" }} onChange={(e) => {
              const template = project.templates.find((t) => t.id === e.target.value);
              if (template) update((p) => insertTemplate(p, template, scene.id, insertAt));
            }}>
              <option value="">Insert template…</option>
              {project.templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          )}
        </div>
        <details className="ed-paste">
          <summary className="ed-link">Paste a conversation</summary>
          <p className="ed-muted">One line each: <code>Alice: Hello!</code>, <code>Bob (happy): Hey.</code> Lines without a name become narration; new names become characters.</p>
          <textarea aria-label="Conversation to convert" rows={5} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={"Alice: Hello!\nBob: Hey.\nAlice: Are you coming?"} />
          <div className="ed-row" style={{ marginTop: 6 }}>
            <button className="ed-button" disabled={!paste.trim()} onClick={() => { convertPaste(paste, insertAt); setPaste(""); }}>Add as dialogue</button>
          </div>
        </details>
        {stage.background && <p className="ed-faint" style={{ marginTop: 12 }}>Showing <img alt="" src={url(stage.background)} width={18} height={12} style={{ verticalAlign: "middle", objectFit: "cover" }} /> {project.assets.find((a) => a.id === stage.background)?.name}</p>}
      </div>
    </div>
  );
}

function TypePicker({ onPick }: { onPick: (type: StoryEvent["type"]) => void }) {
  return (
    <div className="ed-quickadd" role="toolbar" aria-label="Insert an event here" style={{ borderTop: 0, marginTop: 0 }}>
      {EVENT_ORDER.map((type) => <button key={type} className="ed-button small" onClick={() => onPick(type)}>{EVENT_META[type].icon} {EVENT_META[type].label}</button>)}
    </div>
  );
}

function EventRow({ scene, event, index, selected, flag, dropBefore, onDragOverRow, onSelect, nextSpeaker, onPaste }: {
  scene: Scene; event: StoryEvent; index: number; selected: boolean; flag?: "error" | "warning"; dropBefore: boolean;
  onDragOverRow: (after: boolean) => void; onSelect: () => void; nextSpeaker: () => string | null;
  onPaste: (text: string, at: number, replace?: string) => void;
}) {
  const { project, update } = useProject();
  const ui = useWorkspace();
  const row = useRef<HTMLDivElement>(null);
  const meta = EVENT_META[event.type];

  function focusSibling(direction: -1 | 1) {
    const lines = [...document.querySelectorAll<HTMLTextAreaElement>("textarea[data-dialogue]")];
    const position = lines.findIndex((element) => element === document.activeElement);
    lines[position + direction]?.focus();
  }

  return (
    <div ref={row} role="listitem" className={`ed-event${selected ? " selected" : ""}${dropBefore ? " drop-before" : ""}${flag ? ` flagged ${flag}` : ""}`}
      onClick={onSelect}
      onDragOver={(e) => {
        e.preventDefault();
        e.stopPropagation();
        const rect = row.current!.getBoundingClientRect();
        onDragOverRow(e.clientY > rect.top + rect.height / 2);
      }}>
      <span className="ed-grip" draggable title="Drag to reorder" aria-hidden="true"
        onDragStart={(e) => {
          e.dataTransfer.setData(DRAG.event, event.id);
          e.dataTransfer.effectAllowed = "move";
          if (row.current) e.dataTransfer.setDragImage(row.current, 16, 16);
        }}>⠿</span>
      <span className="ed-event-icon" title={meta.label} aria-hidden="true">{meta.icon}</span>
      {event.type === "dialogue" ? (
        <div className="ed-event-body ed-line">
          <select aria-label={`Speaker of line ${index + 1}`} value={event.speakerId ?? ""}
            style={{ color: project.characters.find((c) => c.id === event.speakerId)?.color }}
            onChange={(e) => update((p) => updateEvent(p, event.id, { speakerId: e.target.value || null } as Partial<StoryEvent>))}>
            <option value="">Narration</option>
            {project.characters.map((c) => <option key={c.id} value={c.id}>{characterLabel(c)}</option>)}
          </select>
          <AutoText label={`Line ${index + 1}`} value={event.text} focus={ui.focusEvent === event.id}
            placeholder={event.speakerId ? "What do they say?" : "Narration…"}
            onChange={(text) => update((p) => updateEvent(p, event.id, { text } as Partial<StoryEvent>), `text:${event.id}`)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              const target = e.currentTarget;
              if (e.key === "Enter" && !e.shiftKey && !e.altKey && !e.metaKey && !e.ctrlKey) {
                e.preventDefault();
                const created = makeEvent("dialogue", project, { speakerId: nextSpeaker() });
                update((p) => insertEvents(p, scene.id, index + 1, [created]));
                ui.select({ kind: "event", id: created.id, sceneId: scene.id });
                ui.setFocusEvent(created.id);
              } else if (e.key === "Backspace" && target.value === "" && scene.events.length > 0) {
                e.preventDefault();
                const previous = [...scene.events.slice(0, index)].reverse().find((x) => x.type === "dialogue");
                update((p) => removeEvents(p, [event.id]));
                if (previous) { ui.select({ kind: "event", id: previous.id, sceneId: scene.id }); ui.setFocusEvent(previous.id); }
              } else if (e.key === "ArrowUp" && target.selectionStart === 0 && target.selectionEnd === 0) {
                e.preventDefault(); focusSibling(-1);
              } else if (e.key === "ArrowDown" && target.selectionStart === target.value.length) {
                e.preventDefault(); focusSibling(1);
              }
            }}
            onPaste={(e) => {
              const text = e.clipboardData.getData("text/plain");
              if (!text.includes("\n")) return;
              e.preventDefault();
              onPaste(text, index + 1, event.text.trim() ? undefined : event.id);
            }} />
          {event.note && <span className="note" style={{ gridColumn: "1 / -1" }}>📝 {event.note}</span>}
        </div>
      ) : (
        <div className="ed-event-body">
          <span>{describeEvent(project, event)}</span>
          {event.type === "choice" && event.options.some((o) => !o.target) && <span className="summary"> · options without a destination continue here</span>}
          {event.note && <span className="note">📝 {event.note}</span>}
        </div>
      )}
      <span className="ed-event-actions">
        <button className="ed-icon" title="Play from here" aria-label={`Play from event ${index + 1}`} onClick={(e) => { e.stopPropagation(); ui.play({ from: { sceneId: scene.id, index } }); }}>▶</button>
        <button className="ed-icon" title="Duplicate" aria-label={`Duplicate event ${index + 1}`} onClick={(e) => {
          e.stopPropagation();
          update((p) => insertEvents(p, scene.id, index + 1, cloneEvents([event], p)));
        }}>⧉</button>
        <button className="ed-icon" title="Delete (Del)" aria-label={`Delete event ${index + 1}`} onClick={(e) => { e.stopPropagation(); update((p) => removeEvents(p, [event.id])); }}>✕</button>
      </span>
    </div>
  );
}
