import { createContext, useContext } from "react";
import type { Asset, AssetCategory, Scalar } from "./model";

export type Selection =
  | { kind: "project" }
  | { kind: "scene"; id: string }
  | { kind: "event"; id: string; sceneId: string }
  | { kind: "character"; id: string }
  | { kind: "variable"; id: string }
  | { kind: "asset"; id: string }
  | { kind: "template"; id: string };
export type View = "scene" | "map" | "routes";
export type DialogName = "build" | "search" | "settings" | "knowledge" | null;
export interface PlayRequest { from?: { sceneId: string; index: number }; values?: Record<string, Scalar> }

export interface WorkspaceUI {
  selection: Selection;
  select: (selection: Selection) => void;
  sceneId: string | null;
  openScene: (sceneId: string, eventId?: string) => void;
  view: View;
  setView: (view: View) => void;
  play: (request?: PlayRequest) => void;
  openDialog: (dialog: DialogName) => void;
  route: string[];
  setRoute: (sceneIds: string[]) => void;
  upload: (files: File[], category?: AssetCategory) => Promise<Asset[]>;
  uploading: boolean;
  focusEvent: string | null;
  setFocusEvent: (eventId: string | null) => void;
  toast: (message: string) => void;
  showAgent: (prompt?: string) => void;
}

export const WorkspaceContext = createContext<WorkspaceUI | null>(null);

export function useWorkspace(): WorkspaceUI {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("Workspace views need the workspace");
  return value;
}

/** A best guess at what an uploaded file is for, from its name and the cast. */
export function guessCategory(file: File, characterNames: string[]): AssetCategory {
  const name = file.name.toLowerCase();
  if (file.type.startsWith("audio/")) {
    if (/voice|^vo[_-]|line/.test(name)) return "voice";
    if (/bgm|music|theme|song|track|loop/.test(name)) return "music";
    return "sound";
  }
  if (/^(bg|background)|[_-](bg|background)\b/.test(name)) return "background";
  if (/^cg[_-]|[_-]cg\b|event/.test(name)) return "cg";
  if (/button|frame|ui[_-]|icon|logo/.test(name)) return "ui";
  if (characterNames.some((c) => c && name.startsWith(c.toLowerCase().replace(/\s+/g, "_")))) return "sprite";
  if (/sprite|char|portrait|pose/.test(name)) return "sprite";
  return "background";
}
