/**
 * The story map's geometry: which scene leads where, through which port, and where each
 * scene sits when the author has not placed it. Mirrors `outgoing()` in the API schema.
 */

import type { Project, Scene } from "./model";

export type PortKind = "next" | "choice" | "condition-true" | "condition-false" | "jump" | "call";
export interface Port {
  key: string;
  kind: PortKind;
  label: string;
  target: string | null;
  eventId?: string;
  optionId?: string;
  /** Jumps and calls are edited on the event itself, not by dragging. */
  draggable: boolean;
}
export interface Edge { source: string; target: string; port: Port; broken: boolean }

export const NODE_WIDTH = 210;
export const NODE_HEADER = 58;
export const PORT_HEIGHT = 22;

export function ports(scene: Scene): Port[] {
  const found: Port[] = [];
  for (const event of scene.events) {
    if (event.type === "choice") {
      for (const option of event.options) {
        found.push({ key: `${event.id}:${option.id}`, kind: "choice", label: option.text || "…", target: option.target,
          eventId: event.id, optionId: option.id, draggable: true });
      }
    } else if (event.type === "condition") {
      found.push({ key: `${event.id}:then`, kind: "condition-true", label: "if true", target: event.thenTarget, eventId: event.id, draggable: true });
      found.push({ key: `${event.id}:else`, kind: "condition-false", label: "otherwise", target: event.elseTarget, eventId: event.id, draggable: true });
    } else if (event.type === "jump" || event.type === "call") {
      found.push({ key: event.id, kind: event.type, label: event.type, target: event.target, eventId: event.id, draggable: true });
    }
  }
  if (!leaves(scene) || scene.next) {
    found.push({ key: "next", kind: "next", label: "then", target: scene.next, draggable: true });
  }
  return found;
}

/** Whether the scene always ends somewhere deliberate before its last event runs out. Mirrors validation.py. */
export function leaves(scene: Scene): boolean {
  return scene.events.some((e) => e.type === "ending" || e.type === "return" || (e.type === "jump" && !!e.target)
    || (e.type === "choice" && e.options.length > 0 && e.options.every((o) => !!o.target))
    || (e.type === "condition" && !!e.thenTarget && !!e.elseTarget));
}

export function edges(project: Project): Edge[] {
  const ids = new Set(project.scenes.map((s) => s.id));
  return project.scenes.flatMap((scene) => ports(scene).filter((p) => p.target)
    .map((port) => ({ source: scene.id, target: port.target!, port, broken: !ids.has(port.target!) })));
}

export function reachable(project: Project, start = project.settings.startSceneId): Set<string> {
  const graph = new Map<string, string[]>();
  for (const edge of edges(project)) graph.set(edge.source, [...(graph.get(edge.source) ?? []), edge.target]);
  const seen = new Set<string>();
  const queue = start && project.scenes.some((s) => s.id === start) ? [start] : [];
  while (queue.length) {
    const id = queue.shift()!;
    if (seen.has(id)) continue;
    seen.add(id);
    for (const next of graph.get(id) ?? []) if (!seen.has(next)) queue.push(next);
  }
  return seen;
}

export function nodeHeight(scene: Scene): number {
  return NODE_HEADER + ports(scene).length * PORT_HEIGHT + 8;
}

/**
 * Layered layout: columns by distance from the start scene, story order within a column,
 * and scenes the start cannot reach in a final column of their own.
 */
export function autoLayout(project: Project): Record<string, { x: number; y: number }> {
  const depth = new Map<string, number>();
  const start = project.settings.startSceneId;
  const outgoing = new Map<string, string[]>();
  for (const edge of edges(project)) if (!edge.broken) outgoing.set(edge.source, [...(outgoing.get(edge.source) ?? []), edge.target]);
  const queue: string[] = start && project.scenes.some((s) => s.id === start) ? [start] : [];
  if (queue.length) depth.set(queue[0], 0);
  while (queue.length) {
    const id = queue.shift()!;
    for (const next of outgoing.get(id) ?? []) {
      if (!depth.has(next)) {
        depth.set(next, depth.get(id)! + 1);
        queue.push(next);
      }
    }
  }
  const lastColumn = depth.size ? Math.max(...depth.values()) + 1 : 0;
  const columns = new Map<number, Scene[]>();
  for (const scene of project.scenes) {
    const column = depth.get(scene.id) ?? lastColumn;
    columns.set(column, [...(columns.get(column) ?? []), scene]);
  }
  const placed: Record<string, { x: number; y: number }> = {};
  for (const [column, scenes] of columns) {
    let y = 40;
    for (const scene of scenes) {
      placed[scene.id] = { x: 40 + column * (NODE_WIDTH + 90), y };
      y += nodeHeight(scene) + 36;
    }
  }
  return placed;
}

/** Positions for every scene: the author's where set, the layout's elsewhere. */
export function positions(project: Project): Record<string, { x: number; y: number }> {
  const layout = project.scenes.some((s) => !s.position) ? autoLayout(project) : {};
  return Object.fromEntries(project.scenes.map((s) => [s.id, s.position ?? layout[s.id] ?? { x: 40, y: 40 }]));
}
