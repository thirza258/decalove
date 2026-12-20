/**
 * Interface translations for the web client.
 *
 * `src/locales/<code>.json` is generated from the repository's `locales/` by
 * `scripts/sync_locales.py`; edit those, not these. A non-English file holds only the
 * strings that language really translates, so `t()` falls back to the English for the
 * rest. English is bundled; other languages load on demand (or inline when prerendered).
 */

import { createContext, useContext } from "react";
import english from "./locales/en.json";

export const SITE_ORIGIN = "https://decalove.nevatal.id";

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

/** Canonical URL path for a language: `/` for English, `/<code>/` otherwise. */
export function languagePath(code: LanguageCode): string {
  return code === "en" ? "/" : `/${code}/`;
}

/** Canonical absolute URL for a language. */
export function languageUrl(code: LanguageCode): string {
  return `${SITE_ORIGIN}${languagePath(code)}`;
}

/** Language indicated by the URL path (`/es/` or `/es/...`) or `?lang=es`, if any. */
export function languageFromUrl(
  loc: Pick<Location, "pathname" | "search"> | undefined = typeof window === "undefined" ? undefined : window.location,
): LanguageCode | null {
  if (!loc) return null;
  const firstSegment = loc.pathname.replace(/^\/+/, "").split("/")[0]?.toLowerCase();
  if (isLanguage(firstSegment)) return firstSegment;
  const param = new URLSearchParams(loc.search).get("lang")?.toLowerCase();
  if (isLanguage(param)) return param;
  return null;
}

/** Strip a leading `/<code>` prefix from a pathname so sub-routes still resolve. */
export function stripLanguagePrefix(pathname: string): string {
  const parts = pathname.replace(/^\/+/, "").split("/");
  if (parts[0] && isLanguage(parts[0].toLowerCase())) {
    return parts.slice(1).join("/");
  }
  return parts.join("/");
}

/** Build the target URL when switching to `code`, keeping sub-path and hash. */
export function switchLanguageUrl(
  code: LanguageCode,
  loc: Pick<Location, "pathname" | "hash"> | undefined = typeof window === "undefined" ? undefined : window.location,
): string {
  if (!loc) return languagePath(code);
  const subPath = stripLanguagePrefix(loc.pathname);
  const base = languagePath(code);
  const path = subPath ? `${base}${subPath}` : base;
  return `${path}${loc.hash || ""}`;
}

export async function loadMessages(code: LanguageCode): Promise<Messages> {
  if (code === "en") return ENGLISH;
  const load = loaders[`./locales/${code}.json`];
  return load ? load() : {};
}

/** Synchronously read prerendered messages embedded in the HTML if they match `code`. */
export function readPrerenderedMessages(code: LanguageCode): Messages | null {
  if (code === "en") return ENGLISH;
  if (typeof document === "undefined") return null;
  const script = document.getElementById("decalove-i18n");
  if (!script?.textContent) return null;
  try {
    const parsed = JSON.parse(script.textContent) as { lang?: unknown; messages?: unknown };
    if (parsed.lang === code && parsed.messages && typeof parsed.messages === "object") {
      return parsed.messages as Messages;
    }
  } catch { /* fall back to async chunk load */ }
  return null;
}

/** URL language first, then saved choice, then browser language, else English. */
export function initialLanguage(): LanguageCode {
  const fromUrl = languageFromUrl();
  if (fromUrl) return fromUrl;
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

/** Keep document metadata (`lang`, `<title>`, description, canonical) aligned with `lang`. */
export function syncDocumentSeo(lang: LanguageCode, messages: Messages): void {
  if (typeof document === "undefined") return;
  document.documentElement.lang = lang;
  const title = translate(messages, "landing.meta.title");
  if (title && title !== "landing.meta.title") {
    document.title = title;
  }
  const desc = translate(messages, "landing.meta.description");
  const descMeta = document.querySelector('meta[name="description"]');
  if (descMeta && desc && desc !== "landing.meta.description") {
    descMeta.setAttribute("content", desc);
  }
  const canonical = document.querySelector('link[rel="canonical"]');
  if (canonical) {
    canonical.setAttribute("href", languageUrl(lang));
  }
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
