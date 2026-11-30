/**
 * The DecaLove runtime: plays a project, one visible beat at a time.
 *
 * Pure functions over plain state, so the editor's preview, the playtest tools and a
 * published web build all play exactly the same story. Nothing is evaluated: conditions
 * and effects are structured values, read the way the Ren'Py export writes them.
 */

import type { ChoiceEvent, ChoiceOption, Condition, DialogueEvent, Project, Scalar, Scene, StoryEvent, Transition } from "./model";

export interface Pointer { sceneId: string; index: number }
export interface StageCharacter { id: string; expression: string; x: number; flip: boolean; scale: number; layer: number }
export interface StageState {
  background: string | null;
  backgroundHint: string;
  transition: Transition;
  tint: string | null;
  blur: number;
  characters: StageCharacter[];
  music: { assetId: string; loop: boolean; volume: number } | null;
}
export type Frame =
  | { kind: "line"; event: DialogueEvent; at: Pointer }
  | { kind: "choice"; event: ChoiceEvent; options: ChoiceOption[]; at: Pointer }
  | { kind: "wait"; seconds: number; at: Pointer }
  | { kind: "ending"; title: string; endingKind: string; at: Pointer | null; reached: boolean }
  | { kind: "error"; message: string; at: Pointer | null };

export interface RuntimeState {
  pointer: Pointer | null;
  stack: Pointer[];
  values: Record<string, Scalar>;
  stage: StageState;
  frame: Frame | null;
  /** The scenes entered, in order: the route this playthrough took. */
  route: string[];
  log: { speakerId: string | null; text: string }[];
  /** One-shot sounds started by the last step, for the player to play once. */
  sounds: { assetId: string; volume: number }[];
}

export const emptyStage = (): StageState => ({
  background: null, backgroundHint: "", transition: "none", tint: null, blur: 0, characters: [], music: null,
});

export function initialValues(project: Project): Record<string, Scalar> {
  return Object.fromEntries(project.variables.map((v) => [v.id, v.initial]));
}

const isNumber = (value: unknown): value is number => typeof value === "number";

export function evaluate(conditions: Condition[], values: Record<string, Scalar>): boolean {
  return conditions.every(({ variableId, op, value }) => {
    if (!(variableId in values)) return false;
    const left = values[variableId];
    switch (op) {
      case "==": return left === value;
      case "!=": return left !== value;
      case ">": return isNumber(left) && isNumber(value) && left > value;
      case ">=": return isNumber(left) && isNumber(value) && left >= value;
      case "<": return isNumber(left) && isNumber(value) && left < value;
      case "<=": return isNumber(left) && isNumber(value) && left <= value;
    }
  });
}

export function applyEffect(values: Record<string, Scalar>, variableId: string | null, op: string, value: Scalar | null): Record<string, Scalar> {
  if (!variableId || !(variableId in values)) return values;
  const current = values[variableId];
  if (op === "set" && value !== null) return { ...values, [variableId]: value };
  if ((op === "add" || op === "subtract") && isNumber(current) && isNumber(value)) {
    return { ...values, [variableId]: op === "add" ? current + value : current - value };
  }
  if (op === "toggle" && typeof current === "boolean") return { ...values, [variableId]: !current };
  return values;
}

function visual(project: Project, stage: StageState, event: StoryEvent): StageState {
  switch (event.type) {
    case "background":
      return { ...stage, background: event.assetId, backgroundHint: event.assetHint, transition: event.transition,
        tint: event.tint, blur: event.blur };
    case "show": {
      if (!event.characterId) return stage;
      const character = project.characters.find((c) => c.id === event.characterId);
      const entry: StageCharacter = { id: event.characterId, expression: event.expression || character?.defaultExpression || "",
        x: event.x, flip: event.flip, scale: event.scale, layer: event.layer };
      const others = stage.characters.filter((c) => c.id !== event.characterId);
      return { ...stage, characters: [...others, entry] };
    }
    case "hide":
      return { ...stage, characters: stage.characters.filter((c) => c.id !== event.characterId) };
    case "dialogue":
      if (!event.expression || !event.speakerId) return stage;
      return { ...stage, characters: stage.characters.map((c) => c.id === event.speakerId ? { ...c, expression: event.expression } : c) };
    case "music":
      if (event.action === "stop") return { ...stage, music: null };
      return event.assetId ? { ...stage, music: { assetId: event.assetId, loop: event.loop, volume: event.volume } } : stage;
    default:
      return stage;
  }
}

/** How the stage looks just before ``index`` in a scene, for previewing from there. */
export function stageAt(project: Project, scene: Scene | undefined, index: number, from: StageState = emptyStage()): StageState {
  let stage = from;
  for (const event of scene?.events.slice(0, index) ?? []) stage = visual(project, stage, event);
  return stage;
}

const MAX_STEPS = 10000;

function run(project: Project, input: RuntimeState): RuntimeState {
  const scenes = new Map(project.scenes.map((s) => [s.id, s]));
  let state: RuntimeState = { ...input, frame: null, sounds: [] };
  const enter = (sceneId: string | null, from: Pointer | null): RuntimeState | null => {
    if (!sceneId) return null;
    if (!scenes.has(sceneId)) {
      return { ...state, pointer: null, frame: { kind: "error", message: `This leads to a scene that no longer exists (${sceneId}).`, at: from } };
    }
    state = { ...state, pointer: { sceneId, index: 0 }, route: [...state.route, sceneId] };
    return state;
  };
  for (let steps = 0; steps < MAX_STEPS; steps++) {
    const pointer = state.pointer;
    if (!pointer) return { ...state, frame: state.frame ?? { kind: "ending", title: "The End", endingKind: "none", at: null, reached: false } };
    const scene = scenes.get(pointer.sceneId);
    if (!scene) return { ...state, pointer: null, frame: { kind: "error", message: `Scene ${pointer.sceneId} no longer exists.`, at: null } };
    if (pointer.index >= scene.events.length) {
      if (state.stack.length) {
        state = { ...state, pointer: state.stack.at(-1)!, stack: state.stack.slice(0, -1) };
        continue;
      }
      if (scene.next) {
        const moved = enter(scene.next, pointer);
        if (moved?.frame) return moved;
        continue;
      }
      return { ...state, pointer: null, frame: { kind: "ending", title: "The End", endingKind: "none", at: pointer, reached: false } };
    }
    const event = scene.events[pointer.index];
    const at = pointer;
    state = { ...state, pointer: { sceneId: scene.id, index: pointer.index + 1 } };
    switch (event.type) {
      case "dialogue":
        state = { ...state, stage: visual(project, state.stage, event), log: [...state.log, { speakerId: event.speakerId, text: event.text }].slice(-200) };
        return { ...state, frame: { kind: "line", event, at } };
      case "choice": {
        const options = event.options.filter((o) => evaluate(o.conditions, state.values));
        if (!options.length) continue;
        return { ...state, frame: { kind: "choice", event, options, at } };
      }
      case "wait":
        if (event.seconds > 0) return { ...state, frame: { kind: "wait", seconds: event.seconds, at } };
        continue;
      case "ending":
        return { ...state, pointer: null, frame: { kind: "ending", title: event.title, endingKind: event.kind, at, reached: true } };
      case "condition": {
        const target = evaluate(event.conditions, state.values) ? event.thenTarget : event.elseTarget;
        if (target) {
          const moved = enter(target, at);
          if (moved?.frame) return moved;
        }
        continue;
      }
      case "set":
        state = { ...state, values: applyEffect(state.values, event.variableId, event.op, event.value) };
        continue;
      case "jump": {
        if (!event.target) continue;
        const moved = enter(event.target, at);
        if (moved?.frame) return moved;
        continue;
      }
      case "call": {
        if (!event.target) continue;
        const returnTo = state.pointer!;
        const moved = enter(event.target, at);
        if (moved?.frame) return moved;
        state = { ...state, stack: [...state.stack, returnTo].slice(-50) };
        continue;
      }
      case "return":
        if (state.stack.length) {
          state = { ...state, pointer: state.stack.at(-1)!, stack: state.stack.slice(0, -1) };
          continue;
        }
        return { ...state, pointer: null, frame: { kind: "ending", title: "The End", endingKind: "none", at, reached: false } };
      case "sound":
        if (event.assetId) state = { ...state, sounds: [...state.sounds, { assetId: event.assetId, volume: event.volume }] };
        continue;
      default:
        state = { ...state, stage: visual(project, state.stage, event) };
    }
  }
  return { ...state, pointer: null, frame: { kind: "error", message: "The story loops forever without showing anything. Check its jumps.", at: state.pointer } };
}

export function start(project: Project, from?: Pointer, values?: Record<string, Scalar>): RuntimeState {
  const sceneId = from?.sceneId ?? project.settings.startSceneId ?? project.scenes[0]?.id ?? null;
  const scene = project.scenes.find((s) => s.id === sceneId);
  const base: RuntimeState = {
    pointer: scene ? { sceneId: scene.id, index: from?.index ?? 0 } : null, stack: [],
    values: { ...initialValues(project), ...values }, stage: stageAt(project, scene, from?.index ?? 0), frame: null,
    route: scene ? [scene.id] : [], log: [], sounds: [],
  };
  if (!scene) return { ...base, frame: { kind: "error", message: "There is no scene to play yet.", at: null } };
  return run(project, base);
}

export function advance(project: Project, state: RuntimeState): RuntimeState {
  if (!state.frame || state.frame.kind === "line" || state.frame.kind === "wait") return run(project, state);
  return state;
}

export function choose(project: Project, state: RuntimeState, optionId: string): RuntimeState {
  if (state.frame?.kind !== "choice") return state;
  const option = state.frame.options.find((o) => o.id === optionId);
  if (!option) return state;
  let values = state.values;
  for (const effect of option.effects) values = applyEffect(values, effect.variableId, effect.op, effect.value);
  let next: RuntimeState = { ...state, values, log: [...state.log, { speakerId: null, text: `» ${option.text}` }].slice(-200) };
  if (option.target) {
    if (!project.scenes.some((s) => s.id === option.target)) {
      return { ...next, pointer: null, frame: { kind: "error", message: `“${option.text}” leads to a scene that no longer exists.`, at: state.frame.at } };
    }
    next = { ...next, pointer: { sceneId: option.target, index: 0 }, route: [...next.route, option.target] };
  }
  return run(project, next);
}

/** Fast-forward through lines and pauses to the next decision or ending. */
export function skip(project: Project, state: RuntimeState): RuntimeState {
  let current = state;
  for (let i = 0; i < 2000 && (current.frame?.kind === "line" || current.frame?.kind === "wait"); i++) current = advance(project, current);
  return current;
}
