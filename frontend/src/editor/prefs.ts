import { useEffect, useState } from "react";
import type { CSSProperties } from "react";

/** Per-browser editor preferences: comfort settings, never project data. */
export interface EditorPrefs {
  theme: "light" | "dark" | "system";
  scale: number;
  contrast: "normal" | "high";
  motion: "full" | "reduced";
  autoAdvance: boolean;
}

export const PREFS_KEY = "decalove.editor.prefs.v1";
const DEFAULTS: EditorPrefs = { theme: "system", scale: 1, contrast: "normal", motion: "full", autoAdvance: false };

function read(): EditorPrefs {
  try {
    const saved = JSON.parse(localStorage.getItem(PREFS_KEY) ?? "{}") as Partial<EditorPrefs>;
    return { ...DEFAULTS, ...saved, scale: Math.min(1.4, Math.max(0.85, Number(saved.scale) || 1)) };
  } catch { return DEFAULTS; }
}

const listeners = new Set<(prefs: EditorPrefs) => void>();

export function useEditorPrefs(): [EditorPrefs, (patch: Partial<EditorPrefs>) => void] {
  const [prefs, setPrefs] = useState(read);
  useEffect(() => {
    listeners.add(setPrefs);
    return () => { listeners.delete(setPrefs); };
  }, []);
  const update = (patch: Partial<EditorPrefs>) => {
    const next = { ...read(), ...patch };
    try { localStorage.setItem(PREFS_KEY, JSON.stringify(next)); } catch { /* still applies for this visit */ }
    for (const listener of listeners) listener(next);
  };
  return [prefs, update];
}

export function rootAttributes(prefs: EditorPrefs) {
  const dark = prefs.theme === "dark" || (prefs.theme === "system" && typeof window !== "undefined"
    && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  return {
    "data-theme": dark ? "dark" : "light",
    "data-contrast": prefs.contrast,
    "data-motion": prefs.motion,
    style: { "--ed-scale": String(prefs.scale) } as CSSProperties,
  };
}
