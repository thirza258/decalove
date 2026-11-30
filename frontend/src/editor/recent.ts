import type { Project, Stats } from "./model";

// -- recent projects, kept per browser: the project link is the key to a project ---------

export interface RecentProject {
  id: string; title: string; updatedAt: string; archived: boolean;
  stats?: Pick<Stats, "scenes" | "characters" | "dialogueLines" | "completion" | "errors" | "warnings" | "assets" | "backgrounds" | "music">;
  description?: string; version?: string; cover?: string | null;
}
export const RECENT_KEY = "decalove.editor.recent.v1";
export const recoveryKey = (id: string) => `decalove.editor.recovery.${id}`;

export function readRecent(): RecentProject[] {
  try {
    const value = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]") as RecentProject[];
    return Array.isArray(value) ? value.filter((p) => p && typeof p.id === "string") : [];
  } catch { return []; }
}

export function rememberProject(entry: Partial<RecentProject> & { id: string }) {
  try {
    const list = readRecent();
    const previous = list.find((p) => p.id === entry.id);
    const merged: RecentProject = { title: "Untitled visual novel", updatedAt: new Date().toISOString(), archived: false,
      ...previous, ...entry };
    localStorage.setItem(RECENT_KEY, JSON.stringify([merged, ...list.filter((p) => p.id !== entry.id)].slice(0, 40)));
  } catch { /* browser storage is a convenience, not where the project lives */ }
}

export function forgetProject(id: string) {
  try { localStorage.setItem(RECENT_KEY, JSON.stringify(readRecent().filter((p) => p.id !== id))); } catch { /* ignore */ }
}

export function summary(project: Project, stats: Stats | null, id: string): Partial<RecentProject> & { id: string } {
  return { id, title: project.meta.title, updatedAt: new Date().toISOString(), description: project.meta.description,
    version: project.meta.version, cover: project.meta.coverAssetId,
    ...(stats ? { stats: { scenes: stats.scenes, characters: stats.characters, dialogueLines: stats.dialogueLines,
      completion: stats.completion, errors: stats.errors, warnings: stats.warnings, assets: stats.assets,
      backgrounds: stats.backgrounds, music: stats.music } } : {}) };
}
