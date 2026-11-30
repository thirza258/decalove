import { createContext, useContext } from "react";
import type { Head, ProjectRecord } from "./api";
import type { Issue, Project, Stats } from "./model";

export type SaveStatus = "loading" | "saved" | "saving" | "unsaved" | "offline" | "conflict" | "error";
export interface Recovery { data: Project; savedAt: string; revision: number }

export interface ProjectContextValue {
  id: string;
  project: Project;
  revision: number;
  issues: Issue[];
  stats: Stats | null;
  status: SaveStatus;
  error: string;
  savedAt: number | null;
  temporary: boolean;
  head: Head | null;
  notice: string;
  recovery: Recovery | null;
  canUndo: boolean;
  canRedo: boolean;
  update: (change: (project: Project) => Project, group?: string) => void;
  undo: () => void;
  redo: () => void;
  /** Adopts a version the server produced (an applied plan, a revert) as one undo point. */
  adopt: (record: Pick<ProjectRecord, "data" | "revision" | "issues" | "stats">, notice?: string) => void;
  flush: () => Promise<boolean>;
  /** The revision the server holds for this tab's latest save (live, not from a render). */
  currentRevision: () => number;
  reload: () => Promise<void>;
  overwrite: () => Promise<void>;
  restoreRecovery: () => void;
  discardRecovery: () => void;
  dismissNotice: () => void;
}

export const ProjectContext = createContext<ProjectContextValue | null>(null);

export function useProject(): ProjectContextValue {
  const value = useContext(ProjectContext);
  if (!value) throw new Error("Editor views need an open project");
  return value;
}
