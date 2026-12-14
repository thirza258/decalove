import { Fragment, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  ENGLISH,
  I18nContext,
  LANGUAGES,
  initialLanguage,
  isLanguage,
  loadMessages,
  rememberLanguage,
  translate,
  useI18n,
  type LanguageCode,
  type Messages,
} from "../i18n";

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<LanguageCode>(initialLanguage);
  const [loaded, setLoaded] = useState<{ lang: LanguageCode; messages: Messages }>({
    lang: "en",
    messages: ENGLISH,
  });

  useEffect(() => {
    document.documentElement.lang = lang;
    let current = true;
    loadMessages(lang)
      .catch(() => ({}))
      .then((messages) => { if (current) setLoaded({ lang, messages }); });
    return () => { current = false; };
  }, [lang]);

  const setLang = useCallback((code: LanguageCode) => {
    rememberLanguage(code);
    setLangState(code);
  }, []);

  const value = useMemo(() => {
    // English shows until the chosen language has loaded.
    const messages = loaded.lang === lang ? loaded.messages : ENGLISH;
    return { lang, setLang, t: (key: string) => translate(messages, key) };
  }, [lang, loaded, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function LanguagePicker({ className }: { className?: string }) {
  const { lang, setLang, t } = useI18n();
  return (
    <select
      className={className}
      value={lang}
      aria-label={t("language")}
      onChange={(event) => { if (isLanguage(event.target.value)) setLang(event.target.value); }}
    >
      {LANGUAGES.map((language) => (
        <option key={language.code} value={language.code} lang={language.code}>
          {language.name}
        </option>
      ))}
    </select>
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
