/**
 * Interface translations for the web client.
 *
 * `src/locales/<code>.json` is generated from the repository's `locales/` by
 * `scripts/sync_locales.py`; edit those, not these. A non-English file holds only the
 * strings that language really translates, so `t()` falls back to the English for the
 * rest. English is bundled; other languages load on demand.
 */

import { createContext, useContext } from "react";
import english from "./locales/en.json";

export const LANGUAGES = [
  { code: "en", name: "English" },
  { code: "es", name: "Español" },
  { code: "hi", name: "हिन्दी" },
  { code: "id", name: "Bahasa Indonesia" },
  { code: "ja", name: "日本語" },
  { code: "ru", name: "Русский" },
  { code: "zh", name: "中文（简体）" },
] as const;

export type LanguageCode = (typeof LANGUAGES)[number]["code"];
export type Messages = Record<string, string>;

export const ENGLISH: Messages = english;
const STORAGE_KEY = "decalove.language";

const loaders = import.meta.glob<Messages>(["./locales/*.json", "!./locales/en.json"], {
  import: "default",
});

export function isLanguage(value: unknown): value is LanguageCode {
  return LANGUAGES.some((language) => language.code === value);
}

export async function loadMessages(code: LanguageCode): Promise<Messages> {
  if (code === "en") return ENGLISH;
  const load = loaders[`./locales/${code}.json`];
  return load ? load() : {};
}

/** The saved choice, else the browser's first language we have, else English. */
export function initialLanguage(): LanguageCode {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (isLanguage(saved)) return saved;
  } catch { /* storage can be off; the browser's language still applies */ }
  const preferred = typeof navigator === "undefined" ? [] : navigator.languages ?? [navigator.language];
  for (const tag of preferred) {
    const base = tag?.toLowerCase().split("-")[0];
    if (isLanguage(base)) return base;
  }
  return "en";
}

export function rememberLanguage(code: LanguageCode): void {
  try { localStorage.setItem(STORAGE_KEY, code); } catch { /* the choice lasts for this visit */ }
}

export function translate(messages: Messages, key: string): string {
  return messages[key] ?? ENGLISH[key] ?? key;
}

export interface I18n {
  lang: LanguageCode;
  setLang: (code: LanguageCode) => void;
  t: (key: string) => string;
}

export const I18nContext = createContext<I18n>({
  lang: "en",
  setLang: () => {},
  t: (key) => translate(ENGLISH, key),
});

export function useI18n(): I18n {
  return useContext(I18nContext);
}
