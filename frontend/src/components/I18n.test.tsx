// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ENGLISH,
  LANGUAGES,
  initialLanguage,
  languageFromUrl,
  loadMessages,
  stripLanguagePrefix,
  translate,
} from "../i18n";
import { I18nProvider, Inline, WithArrow } from "./I18n";
import { DocsPage } from "./DocsPage";
import { LandingPage } from "./LandingPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.documentElement.lang = "";
  window.history.replaceState(null, "", "/");
});
beforeEach(() => {
  const items = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => { items.set(key, value); },
    removeItem: (key: string) => { items.delete(key); },
    clear: () => items.clear(),
  });
  window.history.replaceState(null, "", "/");
});

describe("translate", () => {
  it("falls back to English, then to the key", () => {
    expect(translate({ language: "Idioma" }, "language")).toBe("Idioma");
    expect(translate({}, "language")).toBe(ENGLISH.language);
    expect(translate({}, "no.such.key")).toBe("no.such.key");
  });

  it("has a locale file and landing translations for every language it offers", async () => {
    for (const { code } of LANGUAGES) {
      const messages = await loadMessages(code);
      expect(typeof messages).toBe("object");
      if (code !== "en") {
        expect(messages["landing.hero.h1"]).toBeTruthy();
        expect(messages["landing.meta.title"]).toBeTruthy();
      }
    }
    expect((await loadMessages("es")).language).toBe("Idioma");
  });

  it("prefers URL language over saved language, then falls back", () => {
    localStorage.setItem("decalove.language", "ja");
    expect(initialLanguage()).toBe("ja");
    window.history.replaceState(null, "", "/es/");
    expect(initialLanguage()).toBe("es");
    window.history.replaceState(null, "", "/");
    localStorage.setItem("decalove.language", "xx");
    expect(["en", ...LANGUAGES.map((l) => l.code)]).toContain(initialLanguage());
  });

  it("parses and strips language URL prefixes", () => {
    expect(languageFromUrl({ pathname: "/ja/", search: "" })).toBe("ja");
    expect(languageFromUrl({ pathname: "/", search: "?lang=id" })).toBe("id");
    expect(languageFromUrl({ pathname: "/courses", search: "" })).toBeNull();
    expect(stripLanguagePrefix("/es/privacy")).toBe("privacy");
    expect(stripLanguagePrefix("/privacy")).toBe("privacy");
  });
});

describe("Inline", () => {
  it("renders line breaks and emphasis and nothing else", () => {
    const { container } = render(
      <p><Inline text={"A place.<br />And <em>yours.</em> <b>bold</b><script>x</script>"} /></p>,
    );
    expect(container.querySelector("br")).not.toBeNull();
    expect(container.querySelector("em")?.textContent).toBe("yours.");
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<b>bold</b><script>x</script>");
  });

  it("hides a trailing arrow from screen readers", () => {
    const { container } = render(<button><WithArrow text="Play the game →" /></button>);
    expect(container.querySelector('[aria-hidden="true"]')?.textContent).toBe("→");
    expect(container.textContent).toBe("Play the game →");
  });
});

describe("LandingPage", () => {
  it("shows English by default, exposes crawlable language links, and switches language from the button", async () => {
    const { container } = render(<I18nProvider><LandingPage onPlay={() => {}} /></I18nProvider>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("A place for stories.And a place for yours.");

    // Crawlable <a href="/<code>/" hreflang="<code>"> links exist in the DOM for SEO.
    for (const { code } of LANGUAGES) {
      const expectedHref = code === "en" ? "/" : `/${code}/`;
      const anchor = container.querySelector(`a[href="${expectedHref}"][hreflang="${code}"]`);
      expect(anchor).not.toBeNull();
    }

    const button = screen.getByRole("button", { name: "Language: English" });
    fireEvent.click(button);
    const spanishLink = screen.getByRole("link", { name: "Español" });
    fireEvent.click(spanishLink);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Idioma: Español" })).toBeTruthy(),
    );
    expect(document.documentElement.lang).toBe("es");
    expect(window.location.pathname).toBe("/es/");
    expect(localStorage.getItem("decalove.language")).toBe("es");
    expect(screen.getByRole("heading", { level: 2, name: "Siéntete como en casa." })).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Documentación" }).length).toBeGreaterThanOrEqual(2);

    // Switch back to English via the button and verify cached instant switch.
    fireEvent.click(screen.getByRole("button", { name: "Idioma: Español" }));
    fireEvent.click(screen.getByRole("link", { name: "English" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Language: English" })).toBeTruthy(),
    );
    expect(window.location.pathname).toBe("/");
    expect(screen.getByRole("heading", { level: 2, name: "Make yourself at home." })).toBeTruthy();
  });

  it("renders the DocsPage with sections and localized navigation", () => {
    render(<I18nProvider><DocsPage onHome={() => {}} onPlay={() => {}} /></I18nProvider>);
    expect(screen.getByRole("heading", { level: 1, name: "Decalove Documentation" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Writing Courses/ })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Writing Studio/ })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: /Game Editor/ })).toBeTruthy();
  });
});
