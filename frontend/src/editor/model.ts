/**
 * The DecaLove project schema, version 1 — the mirror of `api/app/editor/schema.py`.
 *
 * `fixtures/sample-project.json` names every field of every kind. The API's tests
 * round-trip it through the server schema and `model.test.ts` checks every factory here
 * against it, so a field added on one side and not the other fails a test, not a save.
 */

export type Transition = "none" | "fade" | "dissolve" | "slide-left" | "slide-right";
export type CharacterTransition = "none" | "fade" | "dissolve";
export type Scalar = boolean | number | string;
export type CompareOp = "==" | "!=" | ">" | ">=" | "<" | "<=";
export type EffectOp = "set" | "add" | "subtract" | "toggle";
export type AssetCategory = "background" | "sprite" | "cg" | "ui" | "music" | "sound" | "voice" | "other";
export type ContentType = "image/png" | "image/jpeg" | "image/webp" | "image/gif" | "audio/mpeg" | "audio/ogg" | "audio/wav";
export type VariableType = "boolean" | "integer" | "float" | "string" | "enum";
export type Permission = "read" | "suggest" | "edit" | "full";
export type KnowledgeRole = "auto" | "story" | "character" | "world" | "location" | "assets" | "ignore";
export type TruthField = "profile" | "personality" | "dialogue-style" | "sprites" | "scenes";

export interface SourceRef { sourceId: string; path: string; section: string }
export interface Position { x: number; y: number }
export interface Condition { variableId: string; op: CompareOp; value: Scalar }
export interface Effect { variableId: string; op: EffectOp; value: Scalar | null }

interface Base { id: string; note: string }
export interface BackgroundEvent extends Base {
  type: "background"; assetId: string | null; assetHint: string; transition: Transition; duration: number;
  tint: string | null; blur: number;
}
export interface ShowEvent extends Base {
  type: "show"; characterId: string | null; expression: string; x: number; flip: boolean; scale: number;
  layer: number; transition: CharacterTransition;
}
export interface HideEvent extends Base { type: "hide"; characterId: string | null; transition: CharacterTransition }
export interface DialogueEvent extends Base {
  type: "dialogue"; speakerId: string | null; text: string; expression: string; voiceAssetId: string | null;
  textSpeed: number | null; autoAdvance: boolean;
}
export interface ChoiceOption {
  id: string; text: string; target: string | null; conditions: Condition[]; effects: Effect[]; note: string;
}
export interface ChoiceEvent extends Base { type: "choice"; prompt: string; options: ChoiceOption[] }
export interface ConditionEvent extends Base {
  type: "condition"; conditions: Condition[]; thenTarget: string | null; elseTarget: string | null;
}
export interface SetEvent extends Base { type: "set"; variableId: string | null; op: EffectOp; value: Scalar | null }
export interface JumpEvent extends Base { type: "jump"; target: string | null }
export interface CallEvent extends Base { type: "call"; target: string | null }
export interface ReturnEvent extends Base { type: "return" }
export interface MusicEvent extends Base {
  type: "music"; action: "play" | "stop"; assetId: string | null; assetHint: string; loop: boolean; volume: number; fade: number;
}
export interface SoundEvent extends Base { type: "sound"; assetId: string | null; assetHint: string; volume: number }
export interface WaitEvent extends Base { type: "wait"; seconds: number }
export interface EndingEvent extends Base { type: "ending"; title: string; kind: "normal" | "good" | "bad" | "true" | "secret" }

export type StoryEvent = BackgroundEvent | ShowEvent | HideEvent | DialogueEvent | ChoiceEvent | ConditionEvent | SetEvent
  | JumpEvent | CallEvent | ReturnEvent | MusicEvent | SoundEvent | WaitEvent | EndingEvent;
export type EventType = StoryEvent["type"];

export interface Scene {
  id: string; name: string; chapter: string; next: string | null; events: StoryEvent[]; notes: string; tags: string[];
  position: Position | null; source: SourceRef | null;
}
export interface Expression { name: string; assetId: string | null }
export interface Character {
  id: string; name: string; displayName: string; color: string; description: string; personality: string;
  voiceStyle: string; defaultExpression: string; expressions: Expression[]; defaultX: number; notes: string;
  source: SourceRef | null;
}
export interface Variable { id: string; name: string; type: VariableType; initial: Scalar; options: string[]; description: string }
export interface Asset {
  id: string; name: string; category: AssetCategory; contentType: ContentType; size: number; tags: string[]; notes: string;
}
export interface EventTemplate { id: string; name: string; description: string; events: StoryEvent[] }
export interface KnowledgeFile {
  path: string; hash: string; size: number; modified: string; role: KnowledgeRole; entityId: string | null;
  truth: TruthField[]; syncedHash: string;
}
export interface KnowledgeSource {
  id: string; name: string; kind: "folder" | "files" | "mcp"; location: string; permission: "read" | "write";
  enabled: boolean; lastSync: string; files: KnowledgeFile[];
}
export interface ProjectMeta {
  title: string; author: string; description: string; version: string; coverAssetId: string | null; template: string;
  createdAt: string; updatedAt: string;
}
export interface ProjectSettings {
  startSceneId: string | null; textSpeed: number; sourceOfTruth: "documents" | "project" | "manual";
  agentPermission: Permission; contextSource: "local" | "cloud";
}
export interface Project {
  format: "decalove-project"; version: 1; kind: "visual-novel"; meta: ProjectMeta; settings: ProjectSettings;
  characters: Character[]; variables: Variable[]; assets: Asset[]; scenes: Scene[]; templates: EventTemplate[];
  knowledge: { sources: KnowledgeSource[] };
}

export interface Issue {
  code: string; severity: "error" | "warning" | "info"; message: string;
  sceneId?: string; eventId?: string; characterId?: string; assetId?: string; variableId?: string;
}
export interface Stats {
  scenes: number; chapters: number; characters: number; dialogueLines: number; words: number; choices: number;
  endings: number; variables: number; assets: number; backgrounds: number; music: number; completion: number;
  errors: number; warnings: number;
}

// -- identity ------------------------------------------------------------------------

export function newId(prefix: string, taken?: Set<string>): string {
  for (;;) {
    const bytes = crypto.getRandomValues(new Uint8Array(4));
    const id = `${prefix}_${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
    if (!taken?.has(id)) return id;
  }
}

export function slugify(text: string, fallback: string): string {
  const slug = text.normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40);
  if (!slug) return fallback;
  return /^\d/.test(slug) ? `${fallback}_${slug}` : slug;
}

export function uniqueId(base: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  if (!used.has(base)) return base;
  let n = 2;
  while (used.has(`${base}_${n}`)) n++;
  return `${base}_${n}`;
}

export const POSITIONS: { id: string; label: string; x: number }[] = [
  { id: "far-left", label: "Far left", x: 0.1 }, { id: "left", label: "Left", x: 0.28 },
  { id: "center", label: "Center", x: 0.5 }, { id: "right", label: "Right", x: 0.72 },
  { id: "far-right", label: "Far right", x: 0.9 },
];
export const PALETTE = ["#c2547a", "#3f7fbf", "#4f9a6a", "#b07a2a", "#7a5cc2", "#2f9a9a", "#c0623a", "#5a6c8a"];
export const IMAGE_TYPES: ContentType[] = ["image/png", "image/jpeg", "image/webp", "image/gif"];
export const AUDIO_TYPES: ContentType[] = ["audio/mpeg", "audio/ogg", "audio/wav"];
export const ASSET_CATEGORIES: { id: AssetCategory; label: string; audio: boolean }[] = [
  { id: "background", label: "Backgrounds", audio: false }, { id: "sprite", label: "Sprites", audio: false },
  { id: "cg", label: "CG", audio: false }, { id: "ui", label: "UI", audio: false },
  { id: "music", label: "Music", audio: true }, { id: "sound", label: "Sound effects", audio: true },
  { id: "voice", label: "Voice", audio: true }, { id: "other", label: "Other", audio: false },
];
export const isAudio = (asset: Pick<Asset, "contentType">) => AUDIO_TYPES.includes(asset.contentType);

// -- factories -------------------------------------------------------------------------
//
// Every factory returns every field, exactly as the server dumps it.

export function allEventIds(project: Project): Set<string> {
  return new Set(project.scenes.flatMap((s) => s.events.map((e) => e.id)));
}

export function makeEvent(type: EventType, project: Project, init: Partial<StoryEvent> = {}): StoryEvent {
  const id = newId("e", allEventIds(project));
  const base = { id, note: "" };
  const firstCharacter = project.characters[0]?.id ?? null;
  const firstVariable = project.variables[0]?.id ?? null;
  const event: StoryEvent = (() => {
    switch (type) {
      case "background": return { ...base, type, assetId: null, assetHint: "", transition: "fade", duration: 0.5, tint: null, blur: 0 };
      case "show": return { ...base, type, characterId: firstCharacter, expression: "", x: 0.5, flip: false, scale: 1, layer: 0, transition: "dissolve" };
      case "hide": return { ...base, type, characterId: firstCharacter, transition: "dissolve" };
      case "dialogue": return { ...base, type, speakerId: null, text: "", expression: "", voiceAssetId: null, textSpeed: null, autoAdvance: false };
      case "choice": return { ...base, type, prompt: "", options: [makeOption("First option"), makeOption("Second option")] };
      case "condition": return { ...base, type, conditions: firstVariable ? [makeCondition(project, firstVariable)] : [], thenTarget: null, elseTarget: null };
      case "set": return { ...base, type, variableId: firstVariable, op: "set", value: firstVariable ? defaultValue(project, firstVariable) : null };
      case "jump": return { ...base, type, target: null };
      case "call": return { ...base, type, target: null };
      case "return": return { ...base, type };
      case "music": return { ...base, type, action: "play", assetId: null, assetHint: "", loop: true, volume: 0.8, fade: 1 };
      case "sound": return { ...base, type, assetId: null, assetHint: "", volume: 1 };
      case "wait": return { ...base, type, seconds: 1 };
      case "ending": return { ...base, type, title: "The End", kind: "normal" };
    }
  })();
  return { ...event, ...init, id: init.id ?? id, type } as StoryEvent;
}

export function makeOption(text = "", target: string | null = null): ChoiceOption {
  return { id: newId("o"), text, target, conditions: [], effects: [], note: "" };
}

function defaultValue(project: Project, variableId: string): Scalar {
  const variable = project.variables.find((v) => v.id === variableId);
  if (!variable) return true;
  return initialFor(variable.type, variable.options);
}

export function makeCondition(project: Project, variableId: string): Condition {
  const variable = project.variables.find((v) => v.id === variableId);
  const numeric = variable?.type === "integer" || variable?.type === "float";
  return { variableId, op: numeric ? ">=" : "==", value: numeric ? 1 : defaultValue(project, variableId) };
}

export function makeEffect(project: Project, variableId: string): Effect {
  const variable = project.variables.find((v) => v.id === variableId);
  const numeric = variable?.type === "integer" || variable?.type === "float";
  return { variableId, op: numeric ? "add" : variable?.type === "boolean" ? "toggle" : "set",
    value: numeric ? 1 : variable?.type === "boolean" ? null : defaultValue(project, variableId) };
}

export function initialFor(type: VariableType, options: string[] = []): Scalar {
  return { boolean: false, integer: 0, float: 0, string: "", enum: options[0] ?? "" }[type];
}

export function makeScene(project: Project, name = "New scene", chapter = ""): Scene {
  const id = uniqueId(slugify(name, "scene"), project.scenes.map((s) => s.id));
  return { id, name, chapter, next: null, events: [], notes: "", tags: [], position: null, source: null };
}

export function makeCharacter(project: Project, name = "New character"): Character {
  const id = uniqueId(slugify(name, "character"), project.characters.map((c) => c.id));
  return {
    id, name, displayName: "", color: PALETTE[project.characters.length % PALETTE.length], description: "",
    personality: "", voiceStyle: "", defaultExpression: "neutral", expressions: [{ name: "neutral", assetId: null }],
    defaultX: 0.5, notes: "", source: null,
  };
}

export function makeVariable(project: Project, name = "flag", type: VariableType = "integer"): Variable {
  const clean = name.replace(/[^A-Za-z0-9_]/g, "_").replace(/^(\d)/, "_$1") || "flag";
  const id = uniqueId(slugify(clean, "var"), project.variables.map((v) => v.id));
  return { id, name: uniqueId(clean, project.variables.map((v) => v.name)), type, initial: initialFor(type), options: [], description: "" };
}

export function makeTemplate(project: Project, name: string, events: StoryEvent[]): EventTemplate {
  const id = uniqueId(slugify(name, "template"), project.templates.map((t) => t.id));
  return { id, name, description: "", events: events.map((e) => ({ ...structuredClone(e), id: newId("t") })) };
}

/** Copies events with fresh ids, so a template or a duplicate never collides. */
export function cloneEvents(events: StoryEvent[], project: Project): StoryEvent[] {
  const taken = allEventIds(project);
  return events.map((event) => {
    const copy = structuredClone(event);
    copy.id = newId("e", taken);
    taken.add(copy.id);
    if (copy.type === "choice") copy.options = copy.options.map((o) => ({ ...o, id: newId("o") }));
    return copy;
  });
}

// -- reading ---------------------------------------------------------------------------

export const characterLabel = (c: Character | undefined, fallback = "Someone") =>
  c ? c.displayName.trim() || c.name.trim() || c.id : fallback;
export const sceneLabel = (s: Scene | undefined, fallback = "(continue)") => s ? s.name.trim() || s.id : fallback;

export interface EventMeta { label: string; icon: string; key?: string; hint: string }
export const EVENT_META: Record<EventType, EventMeta> = {
  dialogue: { label: "Dialogue", icon: "💬", key: "N", hint: "A line spoken by a character, or narration." },
  choice: { label: "Choice", icon: "⑂", key: "C", hint: "The player decides; each option can lead elsewhere." },
  background: { label: "Background", icon: "🖼", key: "B", hint: "Change the scenery, with a transition." },
  show: { label: "Character enters", icon: "🧍", key: "K", hint: "Put a character on stage or change their pose." },
  hide: { label: "Character leaves", icon: "👋", hint: "Take a character off stage." },
  music: { label: "Music", icon: "♪", key: "A", hint: "Play or stop background music." },
  sound: { label: "Sound", icon: "🔔", hint: "Play a sound effect once." },
  condition: { label: "Condition", icon: "⋔", hint: "Branch on game state: true goes one way, false another." },
  set: { label: "Set variable", icon: "＝", hint: "Change game state, e.g. affection + 2." },
  jump: { label: "Jump", icon: "↪", hint: "Continue in another scene." },
  call: { label: "Call scene", icon: "↘", hint: "Play another scene, then come back." },
  return: { label: "Return", icon: "↩", hint: "Go back to the scene that called this one." },
  wait: { label: "Wait", icon: "⏱", hint: "Pause for a moment." },
  ending: { label: "Ending", icon: "🏁", hint: "End the story here, with a named ending." },
};
export const EVENT_ORDER: EventType[] = ["dialogue", "choice", "background", "show", "hide", "music", "sound", "condition",
  "set", "jump", "call", "return", "wait", "ending"];

export function formatValue(value: Scalar | null): string {
  if (value === null) return "";
  if (typeof value === "string") return JSON.stringify(value);
  return String(value);
}

export function conditionText(project: Project, conditions: Condition[]): string {
  if (!conditions.length) return "always";
  return conditions.map((c) => `${project.variables.find((v) => v.id === c.variableId)?.name ?? c.variableId} ${c.op} ${formatValue(c.value)}`).join(" and ");
}

export function effectText(project: Project, effect: { variableId: string | null; op: EffectOp; value: Scalar | null }): string {
  const name = project.variables.find((v) => v.id === effect.variableId)?.name ?? effect.variableId ?? "?";
  if (effect.op === "toggle") return `toggle ${name}`;
  return `${name} ${{ set: "=", add: "+=", subtract: "-=" }[effect.op]} ${formatValue(effect.value)}`;
}

export function describeEvent(project: Project, event: StoryEvent): string {
  const who = (id: string | null) => characterLabel(project.characters.find((c) => c.id === id), id ?? "nobody");
  const where = (id: string | null) => id ? sceneLabel(project.scenes.find((s) => s.id === id), `${id} (missing)`) : "(continue)";
  const asset = (id: string | null, hint: string) => project.assets.find((a) => a.id === id)?.name ?? (hint || "(none)");
  switch (event.type) {
    case "dialogue": return `${event.speakerId ? who(event.speakerId) : "Narration"}: ${event.text || "…"}`;
    case "choice": return `${event.prompt || "Choice"} — ${event.options.map((o) => o.text || "…").join(" / ")}`;
    case "background": return `Background: ${asset(event.assetId, event.assetHint)}`;
    case "show": return `${who(event.characterId)} enters${event.expression ? ` (${event.expression})` : ""}`;
    case "hide": return `${who(event.characterId)} leaves`;
    case "music": return event.action === "stop" ? "Stop music" : `Music: ${asset(event.assetId, event.assetHint)}`;
    case "sound": return `Sound: ${asset(event.assetId, event.assetHint)}`;
    case "condition": return `If ${conditionText(project, event.conditions)} → ${where(event.thenTarget)} | ${where(event.elseTarget)}`;
    case "set": return `Set ${effectText(project, event)}`;
    case "jump": return `Jump → ${where(event.target)}`;
    case "call": return `Call → ${where(event.target)}`;
    case "return": return "Return to caller";
    case "wait": return `Wait ${event.seconds}s`;
    case "ending": return `Ending (${event.kind}): ${event.title}`;
  }
}

export function chapters(project: Project): string[] {
  return [...new Set(project.scenes.map((s) => s.chapter))];
}

export function expressionsOf(character: Character | undefined): string[] {
  if (!character) return [];
  return [...new Set([character.defaultExpression, ...character.expressions.map((e) => e.name)].filter(Boolean))];
}

export function spriteFor(character: Character | undefined, expression: string): string | null {
  if (!character) return null;
  const wanted = expression || character.defaultExpression;
  return character.expressions.find((e) => e.name === wanted)?.assetId
    ?? character.expressions.find((e) => e.name === character.defaultExpression)?.assetId
    ?? character.expressions.find((e) => e.assetId)?.assetId ?? null;
}

export function isProject(value: unknown): value is Project {
  const p = value as Project;
  return !!p && typeof p === "object" && p.format === "decalove-project" && p.version === 1 && Array.isArray(p.scenes)
    && Array.isArray(p.characters) && Array.isArray(p.variables) && Array.isArray(p.assets) && !!p.meta && !!p.settings;
}
