import { renderToString } from "react-dom/server";
import { DocsPage } from "./components/DocsPage";
import { LandingPage } from "./components/LandingPage";
import { I18nContext, translate, type LanguageCode, type Messages } from "./i18n";

export function renderLandingHtml(lang: LanguageCode, messages: Messages): string {
  return renderToString(
    <I18nContext.Provider
      value={{
        lang,
        setLang: () => {},
        t: (key: string) => translate(messages, key),
      }}
    >
      <LandingPage onPlay={() => {}} />
    </I18nContext.Provider>,
  );
}

export function renderDocsHtml(lang: LanguageCode, messages: Messages): string {
  return renderToString(
    <I18nContext.Provider
      value={{
        lang,
        setLang: () => {},
        t: (key: string) => translate(messages, key),
      }}
    >
      <DocsPage onHome={() => {}} onPlay={() => {}} />
    </I18nContext.Provider>,
  );
}
