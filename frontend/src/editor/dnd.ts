/** Drag-and-drop between the editor's panels, and what a drop creates. */

import { addScene } from "./edit";
import { POSITIONS, isAudio, makeEvent } from "./model";
import type { Asset, Character, Project, StoryEvent } from "./model";
import { useProject } from "./projectContext";
import { useWorkspace } from "./workspaceContext";

export const DRAG = {
  event: "application/x-decalove-event",
  asset: "application/x-decalove-asset",
  character: "application/x-decalove-character",
  template: "application/x-decalove-template",
};

export const nearestPosition = (x: number) => POSITIONS.reduce((best, p) => (Math.abs(p.x - x) < Math.abs(best.x - x) ? p : best)).x;

/** The event a dropped asset or character becomes. */
export function eventForDrop(project: Project, data: { asset?: Asset; character?: Character; x?: number }): StoryEvent | null {
  if (data.character) {
    return makeEvent("show", project, { characterId: data.character.id, x: data.x ?? data.character.defaultX, expression: "" });
  }
  const asset = data.asset;
  if (!asset) return null;
  if (isAudio(asset)) {
    return asset.category === "music" ? makeEvent("music", project, { assetId: asset.id, action: "play" })
      : makeEvent("sound", project, { assetId: asset.id });
  }
  const owner = project.characters.find((c) => c.expressions.some((e) => e.assetId === asset.id));
  if (owner) {
    const expression = owner.expressions.find((e) => e.assetId === asset.id)!.name;
    return makeEvent("show", project, { characterId: owner.id, expression, x: data.x ?? owner.defaultX });
  }
  return makeEvent("background", project, { assetId: asset.id });
}

export function useAddScene() {
  const { project, update } = useProject();
  const ui = useWorkspace();
  return (chapter = "", after?: string) => {
    const name = window.prompt("Name the new scene", "New scene");
    if (name === null) return;
    const [next, created] = addScene(project, name.trim() || "New scene", chapter, after);
    update(() => next);
    ui.openScene(created.id);
  };
}
