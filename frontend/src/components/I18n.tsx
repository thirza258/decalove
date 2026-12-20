import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ENGLISH,
  I18nContext,
  LANGUAGES,
  initialLanguage,
  languageFromUrl,
  languagePath,
  loadMessages,
  readPrerenderedMessages,
  rememberLanguage,
  switchLanguageUrl,
  syncDocumentSeo,
  translate,
  useI18n,
  type LanguageCode,
  type Messages,
} from "../i18n";

const messageCache = new Map<LanguageCode, Messages>([["en", ENGLISH]]);

function cachedMessages(code: LanguageCode): Messages | null {
  const hit = messageCache.get(code);
  if (hit) return hit;
  const prerendered = readPrerenderedMessages(code);
  if (prerendered) {
    messageCache.set(code, prerendered);
    return prerendered;
  }
  return null;
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<LanguageCode>(initialLanguage);
  const [loaded, setLoaded] = useState<{ lang: LanguageCode; messages: Messages }>(() => {
    const initial = initialLanguage();
    const cached = cachedMessages(initial);
    return cached ? { lang: initial, messages: cached } : { lang: "en", messages: ENGLISH };
  });

  useEffect(() => {
    let current = true;
    const cached = cachedMessages(lang);
    if (cached) {
      syncDocumentSeo(lang, cached);
      return () => { current = false; };
    }
    loadMessages(lang)
      .catch(() => ({}))
      .then((messages) => {
        if (!current) return;
        messageCache.set(lang, messages);
        setLoaded({ lang, messages });
        syncDocumentSeo(lang, messages);
      });
    return () => { current = false; };
  }, [lang]);

  useEffect(() => {
    const onPopState = () => {
      const fromUrl = languageFromUrl();
      const next: LanguageCode = fromUrl ?? (window.location.pathname === "/" ? "en" : initialLanguage());
      if (fromUrl) rememberLanguage(fromUrl);
      const cached = cachedMessages(next);
      if (cached) setLoaded({ lang: next, messages: cached });
      setLangState(next);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const setLang = useCallback((code: LanguageCode) => {
    rememberLanguage(code);
    const cached = cachedMessages(code);
    if (cached) {
      setLoaded({ lang: code, messages: cached });
      syncDocumentSeo(code, cached);
    }
    setLangState(code);
    if (typeof window !== "undefined") {
      const nextUrl = switchLanguageUrl(code);
      const currentUrl = `${window.location.pathname}${window.location.hash}`;
      if (nextUrl !== currentUrl) {
        window.history.pushState(null, "", nextUrl);
      }
    }
  }, []);

  const value = useMemo(() => {
    const messages = loaded.lang === lang ? loaded.messages : (cachedMessages(lang) ?? ENGLISH);
    return { lang, setLang, t: (key: string) => translate(messages, key) };
  }, [lang, loaded, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/**
 * Accessible, SEO-indexable language switcher button.
 *
 * Renders a toggle `<button>` paired with real `<a href="/<code>/">` links so search
 * engines can crawl every translated URL while users switch languages smoothly in-app.
 */
export function LanguagePicker({ className }: { className?: string }) {
  const { lang, setLang, t } = useI18n();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const current = LANGUAGES.find((item) => item.code === lang) ?? LANGUAGES[0];

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: Event) => {
      if (rootRef.current && event.target instanceof Node && !rootRef.current.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={`landing-language-picker ${className ?? ""}`.trim()}>
      <button
        type="button"
        className="landing-language-button"
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={`${t("language")}: ${current.name}`}
        onClick={() => setOpen((was) => !was)}
      >
        <svg
          className="landing-language-icon"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="10" />
          <path d="M2 12h20" />
          <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
        </svg>
        <span>{current.name}</span>
        <span aria-hidden="true" className="landing-language-caret">{open ? "▴" : "▾"}</span>
      </button>
      <ul className="landing-language-menu" hidden={!open}>
        {LANGUAGES.map((language) => {
          const active = language.code === lang;
          return (
            <li key={language.code}>
              <a
                href={languagePath(language.code)}
                hrefLang={language.code}
                lang={language.code}
                aria-current={active ? "page" : undefined}
                onClick={(event) => {
                  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                  event.preventDefault();
                  setLang(language.code);
                  setOpen(false);
                }}
              >
                <span>{language.name}</span>
                {active && <span aria-hidden="true" className="landing-language-check">✓</span>}
              </a>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * A translated string that may carry `<br />` and `<em>…</em>`. Only those two are
 * recognised; anything else stays literal text, so a locale file cannot inject markup.
 */
export function Inline({ text }: { text: string }) {
  const parts = text.split(/(<br\s*\/?>|<em>[\s\S]*?<\/em>)/);
  return (
    <>
      {parts.map((part, index) => {
        if (/^<br\s*\/?>$/.test(part)) return <br key={index} />;
        const emphasis = /^<em>([\s\S]*)<\/em>$/.exec(part);
        if (emphasis) return <em key={index}>{emphasis[1]}</em>;
        return <Fragment key={index}>{part}</Fragment>;
      })}
    </>
  );
}

/** A label whose trailing arrow is decoration: screen readers hear only the words. */
export function WithArrow({ text }: { text: string }) {
  const match = /^([\s\S]*?)\s*([→↓←↑])\s*$/.exec(text);
  if (!match) return <>{text}</>;
  return <>{match[1]} <span aria-hidden="true">{match[2]}</span></>;
}
