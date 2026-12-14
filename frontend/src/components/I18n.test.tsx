// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ENGLISH, LANGUAGES, initialLanguage, loadMessages, translate } from "../i18n";
import { I18nProvider, Inline, WithArrow } from "./I18n";
import { LandingPage } from "./LandingPage";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.documentElement.lang = "";
});
beforeEach(() => {
  const items = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => { items.set(key, value); },
    removeItem: (key: string) => { items.delete(key); },
    clear: () => items.clear(),
  });
});

describe("translate", () => {
  it("falls back to English, then to the key", () => {
    expect(translate({ language: "Idioma" }, "language")).toBe("Idioma");
    expect(translate({}, "language")).toBe(ENGLISH.language);
    expect(translate({}, "no.such.key")).toBe("no.such.key");
  });

  it("has a locale file for every language it offers", async () => {
    for (const { code } of LANGUAGES) {
      const messages = await loadMessages(code);
      expect(typeof messages).toBe("object");
    }
    expect((await loadMessages("es")).language).toBe("Idioma");
  });

  it("starts in the saved language", () => {
    localStorage.setItem("decalove.language", "ja");
    expect(initialLanguage()).toBe("ja");
    localStorage.setItem("decalove.language", "xx");
    expect(["en", ...LANGUAGES.map((l) => l.code)]).toContain(initialLanguage());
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
  it("shows English by default and switches language from the header", async () => {
    render(<I18nProvider><LandingPage onPlay={() => {}} /></I18nProvider>);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("A place for stories.And a place for yours.");
    const picker = screen.getByRole("combobox", { name: "Language" });
    fireEvent.change(picker, { target: { value: "es" } });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Idioma" })).toBeTruthy());
    expect(document.documentElement.lang).toBe("es");
    expect(localStorage.getItem("decalove.language")).toBe("es");
    // Untranslated strings keep their English rather than showing a key.
    expect(screen.getByRole("heading", { level: 2, name: "Make yourself at home." })).toBeTruthy();
  });
});
