/**
 * Immutable edits to a project, the way the editor's own controls make them. Each returns
 * a new project (or the same one when nothing changed), so every edit is an undo point.
 */

import { cloneEvents, makeEvent, makeScene, newId, uniqueId } from "./model";
import type { Asset, Character, EventTemplate, EventType, Project, Scene, StoryEvent, Variable } from "./model";

export function updateScene(project: Project, id: string, patch: Partial<Scene>): Project {
  return { ...project, scenes: project.scenes.map((s) => (s.id === id ? { ...s, ...patch } : s)) };
}

export function locate(project: Project, eventId: string): { scene: Scene; index: number } | null {
  for (const scene of project.scenes) {
    const index = scene.events.findIndex((e) => e.id === eventId);
    if (index >= 0) return { scene, index };
  }
  return null;
}

export function updateEvent(project: Project, eventId: string, patch: Partial<StoryEvent>): Project {
  const found = locate(project, eventId);
  if (!found) return project;
  const events = found.scene.events.map((e) => (e.id === eventId ? ({ ...e, ...patch, id: e.id, type: e.type } as StoryEvent) : e));
  return updateScene(project, found.scene.id, { events });
}

export function insertEvents(project: Project, sceneId: string, index: number, events: StoryEvent[]): Project {
  const scene = project.scenes.find((s) => s.id === sceneId);
  if (!scene || !events.length) return project;
  const at = Math.max(0, Math.min(index, scene.events.length));
  return updateScene(project, sceneId, { events: [...scene.events.slice(0, at), ...events, ...scene.events.slice(at)] });
}

export function addEvent(project: Project, sceneId: string, index: number, type: EventType, init: Partial<StoryEvent> = {}): [Project, StoryEvent] {
  const event = makeEvent(type, project, init);
  return [insertEvents(project, sceneId, index, [event]), event];
}

export function removeEvents(project: Project, ids: string[]): Project {
  const drop = new Set(ids);
  return { ...project, scenes: project.scenes.map((s) => s.events.some((e) => drop.has(e.id))
    ? { ...s, events: s.events.filter((e) => !drop.has(e.id)) } : s) };
}

export function moveEvent(project: Project, eventId: string, sceneId: string, index: number): Project {
  const found = locate(project, eventId);
  if (!found) return project;
  const event = found.scene.events[found.index];
  const without = removeEvents(project, [eventId]);
  const adjusted = found.scene.id === sceneId && index > found.index ? index - 1 : index;
  return insertEvents(without, sceneId, adjusted, [event]);
}

export function addScene(project: Project, name: string, chapter: string, after?: string): [Project, Scene] {
  const scene = makeScene(project, name, chapter);
  const index = after ? project.scenes.findIndex((s) => s.id === after) + 1 : project.scenes.length;
  const scenes = [...project.scenes];
  scenes.splice(index <= 0 ? scenes.length : index, 0, scene);
  const settings = project.settings.startSceneId ? project.settings : { ...project.settings, startSceneId: scene.id };
  return [{ ...project, scenes, settings }, scene];
}

export function duplicateScene(project: Project, id: string): [Project, Scene | null] {
  const original = project.scenes.find((s) => s.id === id);
  if (!original) return [project, null];
  const copy: Scene = { ...structuredClone(original), id: uniqueId(`${original.id}_copy`, project.scenes.map((s) => s.id)),
    name: `${original.name} (copy)`.slice(0, 120), events: cloneEvents(original.events, project), source: null,
    position: original.position ? { x: original.position.x + 40, y: original.position.y + 40 } : null };
  const scenes = [...project.scenes];
  scenes.splice(project.scenes.indexOf(original) + 1, 0, copy);
  return [{ ...project, scenes }, copy];
}

/** Deletes a scene and clears every link to it, as the server's `scene_delete` does. */
export function deleteScene(project: Project, id: string): Project {
  const clear = (target: string | null) => (target === id ? null : target);
  const scenes = project.scenes.filter((s) => s.id !== id).map((s) => ({
    ...s, next: clear(s.next),
    events: s.events.map((e) => {
      if (e.type === "choice") return { ...e, options: e.options.map((o) => ({ ...o, target: clear(o.target) })) };
      if (e.type === "condition") return { ...e, thenTarget: clear(e.thenTarget), elseTarget: clear(e.elseTarget) };
      if (e.type === "jump" || e.type === "call") return { ...e, target: clear(e.target) };
      return e;
    }),
  }));
  const start = project.settings.startSceneId === id ? scenes[0]?.id ?? null : project.settings.startSceneId;
  return { ...project, scenes, settings: { ...project.settings, startSceneId: start } };
}

export function moveScene(project: Project, id: string, toIndex: number): Project {
  const from = project.scenes.findIndex((s) => s.id === id);
  if (from < 0) return project;
  const scenes = [...project.scenes];
  const [scene] = scenes.splice(from, 1);
  scenes.splice(Math.max(0, Math.min(from < toIndex ? toIndex - 1 : toIndex, scenes.length)), 0, scene);
  return { ...project, scenes };
}

export function splitScene(project: Project, eventId: string): [Project, Scene | null] {
  const found = locate(project, eventId);
  if (!found || found.index === 0) return [project, null];
  const { scene, index } = found;
  const rest: Scene = { ...makeScene(project, `${scene.name} (part 2)`, scene.chapter), events: scene.events.slice(index), next: scene.next };
  const scenes = project.scenes.flatMap((s) => s.id === scene.id ? [{ ...s, events: s.events.slice(0, index), next: rest.id }, rest] : [s]);
  return [{ ...project, scenes }, rest];
}

export function updateCharacter(project: Project, id: string, patch: Partial<Character>): Project {
  return { ...project, characters: project.characters.map((c) => (c.id === id ? { ...c, ...patch } : c)) };
}

export function characterUses(project: Project, id: string): number {
  return project.scenes.reduce((n, s) => n + s.events.filter((e) =>
    (e.type === "dialogue" && e.speakerId === id) || ((e.type === "show" || e.type === "hide") && e.characterId === id)).length, 0);
}

/** Removes a character: their lines become narration and their stage events go. */
export function deleteCharacter(project: Project, id: string): Project {
  return {
    ...project, characters: project.characters.filter((c) => c.id !== id),
    scenes: project.scenes.map((s) => ({ ...s, events: s.events
      .filter((e) => !((e.type === "show" || e.type === "hide") && e.characterId === id))
      .map((e) => (e.type === "dialogue" && e.speakerId === id ? { ...e, speakerId: null, expression: "" } : e)) })),
  };
}

export function updateVariable(project: Project, id: string, patch: Partial<Variable>): Project {
  return { ...project, variables: project.variables.map((v) => (v.id === id ? { ...v, ...patch } : v)) };
}

export function variableUses(project: Project, id: string): number {
  let n = 0;
  for (const s of project.scenes) for (const e of s.events) {
    if (e.type === "set" && e.variableId === id) n++;
    if (e.type === "condition") n += e.conditions.filter((c) => c.variableId === id).length;
    if (e.type === "choice") for (const o of e.options) n += [...o.conditions, ...o.effects].filter((c) => c.variableId === id).length;
  }
  return n;
}

export function updateAsset(project: Project, id: string, patch: Partial<Asset>): Project {
  return { ...project, assets: project.assets.map((a) => (a.id === id ? { ...a, ...patch } : a)) };
}

export function assetUses(project: Project, id: string): string[] {
  const where: string[] = [];
  if (project.meta.coverAssetId === id) where.push("Project cover");
  for (const c of project.characters) for (const e of c.expressions) if (e.assetId === id) where.push(`${c.name} · ${e.name}`);
  for (const s of project.scenes) for (const e of s.events) {
    if (("assetId" in e && e.assetId === id) || (e.type === "dialogue" && e.voiceAssetId === id)) where.push(s.name);
  }
  return [...new Set(where)];
}

/** Removes an asset's metadata and every reference to it. The stored file stays. */
export function deleteAsset(project: Project, id: string): Project {
  const clear = (value: string | null) => (value === id ? null : value);
  return {
    ...project, assets: project.assets.filter((a) => a.id !== id),
    meta: { ...project.meta, coverAssetId: clear(project.meta.coverAssetId) },
    characters: project.characters.map((c) => ({ ...c, expressions: c.expressions.map((e) => ({ ...e, assetId: clear(e.assetId) })) })),
    scenes: project.scenes.map((s) => ({ ...s, events: s.events.map((e) => {
      if (e.type === "background" || e.type === "music" || e.type === "sound") return { ...e, assetId: clear(e.assetId) };
      if (e.type === "dialogue") return { ...e, voiceAssetId: clear(e.voiceAssetId) };
      return e;
    }) })),
  };
}

/**
 * Sprites named after a character and expression (`alice_happy.png`, `Alice-sad.webp`)
 * are attached to that character, adding the expression when it is new.
 */
export function autoAssignSprites(project: Project): { project: Project; assigned: string[] } {
  const assigned: string[] = [];
  const normal = (text: string) => text.toLowerCase().replace(/\.[a-z0-9]{2,4}$/, "").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
  const characters = project.characters.map((character) => {
    const names = new Set([character.id, character.name, character.displayName].map(normal).filter(Boolean));
    const expressions = [...character.expressions];
    for (const asset of project.assets) {
      if (!asset.contentType.startsWith("image/") || !["sprite", "other", "cg"].includes(asset.category)) continue;
      const stem = normal(asset.name);
      const name = [...names].find((n) => stem === n || stem.startsWith(`${n}_`));
      if (!name) continue;
      const expression = stem.slice(name.length + 1) || character.defaultExpression || "neutral";
      if (!/^[a-z0-9_-]{1,40}$/.test(expression)) continue;
      const existing = expressions.findIndex((e) => e.name === expression);
      if (existing >= 0 && expressions[existing].assetId) continue;
      if (existing >= 0) expressions[existing] = { ...expressions[existing], assetId: asset.id };
      else if (expressions.length < 40) expressions.push({ name: expression, assetId: asset.id });
      assigned.push(`${character.name} · ${expression} ← ${asset.name}`);
    }
    return expressions === character.expressions ? character : { ...character, expressions };
  });
  return { project: assigned.length ? { ...project, characters } : project, assigned };
}

export function insertTemplate(project: Project, template: EventTemplate, sceneId: string, index: number): Project {
  return insertEvents(project, sceneId, index, cloneEvents(template.events, project));
}

export function newOptionId(): string { return newId("o"); }

const NOT_SPEAKERS = new Set(["note", "notes", "setting", "location", "time", "scene", "chapter", "summary", "todo", "act",
  "date", "place", "warning", "tip", "example", "author", "title", "pov", "mood", "goal", "theme"]);
const SPOKEN = /^\**([^\W\d_][\w .'’-]{0,40}?)\**(?:\s*\(([\w -]{1,40})\))?\s*\**:\**\s+(.+)$/u;

/** `Name (mood): words`, unless the name is a label or ordinary prose. Mirrors script.py. */
export function spokenLine(line: string): { name: string; expression: string; text: string } | null {
  const match = SPOKEN.exec(line.trim());
  if (!match) return null;
  const name = match[1].trim();
  const words = name.split(/\s+/);
  if (NOT_SPEAKERS.has(name.toLowerCase()) || words.length > 3 || words.some((w) => w[0] !== w[0].toUpperCase())) return null;
  return { name, expression: (match[2] ?? "").trim().toLowerCase().replace(/[^a-z0-9_-]+/g, "_"), text: match[3].trim() };
}

/**
 * Rapid authoring: pasted or typed `Alice: Hello!` lines become dialogue events, and
 * names nobody has met yet become new characters.
 */
export function parseDialogue(text: string, project: Project): { events: StoryEvent[]; characters: Character[] } {
  const characters: Character[] = [];
  const events: StoryEvent[] = [];
  let working = project;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const spoken = spokenLine(line);
    if (!spoken) {
      events.push(makeEvent("dialogue", working, { text: line.replace(/^>\s*/, "") }));
      continue;
    }
    const key = spoken.name.toLowerCase().replace(/_/g, " ");
    let character = [...working.characters].find((c) => [c.name, c.displayName, c.id.replace(/_/g, " ")].some((n) => n.toLowerCase() === key));
    if (!character) {
      const display = spoken.name === spoken.name.toUpperCase() || spoken.name === spoken.name.toLowerCase()
        ? spoken.name.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase()) : spoken.name;
      character = { ...makeCharacterFor(working, display) };
      characters.push(character);
      working = { ...working, characters: [...working.characters, character] };
    }
    events.push(makeEvent("dialogue", working, { speakerId: character.id, text: spoken.text, expression: spoken.expression }));
  }
  return { events, characters };
}

function makeCharacterFor(project: Project, name: string): Character {
  const id = uniqueId(name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "character",
    project.characters.map((c) => c.id));
  const palette = ["#c2547a", "#3f7fbf", "#4f9a6a", "#b07a2a", "#7a5cc2", "#2f9a9a", "#c0623a", "#5a6c8a"];
  return { id, name, displayName: "", color: palette[project.characters.length % palette.length], description: "", personality: "",
    voiceStyle: "", defaultExpression: "neutral", expressions: [{ name: "neutral", assetId: null }], defaultX: 0.5, notes: "", source: null };
}
