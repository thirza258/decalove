import type { MouseEvent } from "react";
import { useI18n } from "../i18n";
import { LanguagePicker } from "./I18n";
import "../landing.css";

interface DocsPageProps {
  onHome: () => void;
  onPlay: () => void;
}

function jumpToDocSection(event: MouseEvent<HTMLAnchorElement>, id: string) {
  event.preventDefault();
  document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
}

export function DocsPage({ onHome, onPlay }: DocsPageProps) {
  const { t } = useI18n();

  return (
    <div className="landing-page" style={{ paddingBottom: "80px" }}>
      <header className="landing-header landing-container">
        <a
          className="landing-brand"
          href="#/"
          aria-label={t("landing.brand.label")}
          onClick={(event) => {
            event.preventDefault();
            onHome();
          }}
        >
          <img className="landing-brand-mark" src="/favicon.png" alt="" width={32} height={32} />
          Decalove
        </a>
        <nav className="landing-nav" aria-label={t("landing.nav.label")}>
          <button type="button" onClick={onHome}>← {t("landing.brand.label")}</button>
          <button type="button" onClick={onPlay}>{t("landing.nav.game")}</button>
          <a href="#/courses">{t("landing.nav.courses")}</a>
          <a href="#/studio">{t("landing.nav.studio")}</a>
          <a href="#/editor">{t("landing.nav.editor")}</a>
          <LanguagePicker className="landing-language" />
        </nav>
      </header>

      <main className="landing-container docs-main">
        <p className="landing-eyebrow">{t("landing.docs.eyebrow")}</p>
        <h1 className="docs-title">{t("landing.docs.title")}</h1>
        <p className="docs-lead">{t("landing.docs.lead")}</p>

        <nav className="docs-toc" aria-label="Documentation sections">
          <a href="#docs-game" onClick={(e) => jumpToDocSection(e, "docs-game")}>{t("landing.path.game")}</a>
          <a href="#docs-courses" onClick={(e) => jumpToDocSection(e, "docs-courses")}>{t("landing.path.learn.title")}</a>
          <a href="#docs-studio" onClick={(e) => jumpToDocSection(e, "docs-studio")}>{t("landing.path.write.title")}</a>
          <a href="#docs-editor" onClick={(e) => jumpToDocSection(e, "docs-editor")}>{t("landing.nav.editor")}</a>
          <a href="#docs-api" onClick={(e) => jumpToDocSection(e, "docs-api")}>API &amp; Agent Discovery</a>
          <a href="#docs-i18n" onClick={(e) => jumpToDocSection(e, "docs-i18n")}>Languages &amp; Self-Hosting</a>
        </nav>

        <div className="docs-sections">
          <section id="docs-game" className="docs-card">
            <p className="landing-eyebrow">01 / Visual Novel Engine</p>
            <h2>The Game — Class 2-B Interactive Story</h2>
            <p>
              Decalove is an AI-directed visual novel set in Class 2-B, six weeks into the school year.
              You meet four classmates—<strong>Aiko</strong>, <strong>Ren</strong>, <strong>Mika</strong>,
              and <strong>Haruto</strong>—and shape your story through both curated choices and open
              free-text actions or dialogue.
            </p>
            <ul>
              <li><strong>Character setup:</strong> Choose your name, pronouns (she/her, he/him, they/them), story tone (Warm, Dramatic, or Gentle), and relationship focus (Single route or Harem route).</li>
              <li><strong>Engine-owned state:</strong> The story engine tracks relationships, character emotions, narrative flags, episodic memories, and multiple story endings deterministically.</li>
              <li><strong>Online &amp; offline modes:</strong> Web deployments use AI model failover with bounded waits and explicit turn retries; offline or key-free setups run on the authored scripted narrator.</li>
              <li><strong>Multi-client support:</strong> Play in the browser, via the Ren&apos;Py client, or in the native desktop app (PySide6) with local saves, backlog history, and voice/image options.</li>
            </ul>
            <p><button type="button" className="docs-inline-action" onClick={onPlay}>{t("landing.button.play")}</button></p>
          </section>

          <section id="docs-courses" className="docs-card">
            <p className="landing-eyebrow">02 / Writing Curriculum</p>
            <h2>Writing Courses — 6 Courses, 18 Practical Lessons</h2>
            <p>
              Each course pairs concise craft principles with multi-genre before-and-after examples,
              hands-on writing exercises, and revision checklists. Practice notes save automatically
              and can be sent straight into the Writing Studio.
            </p>
            <ol className="docs-list">
              <li><strong>01. Build a story that moves</strong> — Give someone something to want, connect scenes through cause-and-consequence, and earn the ending.</li>
              <li><strong>02. Write dialogue with a pulse</strong> — Give every line an intention, make voices distinct, and use silence and physical action beats for subtext.</li>
              <li><strong>03. Find the question underneath</strong> — Start with an unresolved moral question, embody the counterargument in a character, and gather meaning through recurring motifs.</li>
              <li><strong>04. Shape an idea into a book</strong> — Define the reader&apos;s promise, build a flexible chapter map, and draft with a continuity notebook.</li>
              <li><strong>05. Make narration carry feeling</strong> — Choose who knows what (POV &amp; psychic distance), pick details that do two jobs, and balance scene with summary.</li>
              <li><strong>06. Revise without losing your voice</strong> — Fix scene structure before sentence polish, diagnose pacing and redundancy, and use AI suggestions selectively.</li>
            </ol>
            <p>
              The curriculum finishes with a guided capstone workshop: <strong>Build a complete 50-line scene</strong> with distinct voices, action beats, and consistent character knowledge.
            </p>
            <p><a className="docs-inline-action" href="#/courses">{t("landing.button.courses")}</a></p>
          </section>

          <section id="docs-studio" className="docs-card">
            <p className="landing-eyebrow">03 / Creative Workspace</p>
            <h2>Writing Studio — Script, Novel &amp; Storyboard Editor</h2>
            <p>
              Draft scripts or prose chapters in a dedicated rich-text workspace backed by server storage
              and offline resilience.
            </p>
            <ul>
              <li><strong>Dual formats:</strong> Write in Visual Novel / Script blocks (dialogue with speaker tags, narration, directions) or Novel prose sections.</li>
              <li><strong>Story notes &amp; comments:</strong> Keep character sheets, world notes, and passage-anchored editorial comments alongside your manuscript.</li>
              <li><strong>Storyboard board:</strong> Visualize your manuscript as storyboard panels, draft new panel prompts, and insert generated or uploaded scene illustrations.</li>
              <li><strong>AI writing partner:</strong> Request continuations, new scenes, or targeted rewrites—every suggestion opens in review so you decide what enters your draft.</li>
              <li><strong>Portable files:</strong> Import <code>.txt</code>, <code>.md</code>, or JSON backups and export clean <code>.txt</code> manuscripts or full <code>.json</code> workspace backups.</li>
            </ul>
            <p><a className="docs-inline-action" href="#/studio">{t("landing.button.studio")}</a></p>
          </section>

          <section id="docs-editor" className="docs-card">
            <p className="landing-eyebrow">04 / Authoring Tool</p>
            <h2>Game Editor — Build &amp; Publish Visual Novels</h2>
            <p>
              Create standalone visual novels directly in the browser at <code>#/editor</code> and publish
              playable web builds at <code>#/game?build=&lt;id&gt;</code>.
            </p>
            <ul>
              <li><strong>Starter templates:</strong> Start from curated templates or import an existing project archive (<code>.zip</code> or <code>.json</code>).</li>
              <li><strong>Scene &amp; route map:</strong> Edit dialogue, choices, branching conditions, and inspect story routes and unreachable nodes on an interactive map.</li>
              <li><strong>Assets &amp; live preview:</strong> Upload character sprites and scene backgrounds, then preview and playtest your build directly inside the editor.</li>
              <li><strong>Export &amp; MCP access:</strong> Export projects as <code>.zip</code> bundles or connect compatible AI editing tools through the editor&apos;s MCP server endpoint.</li>
            </ul>
            <p><a className="docs-inline-action" href="#/editor">{t("landing.nav.editor")} →</a></p>
          </section>

          <section id="docs-api" className="docs-card">
            <p className="landing-eyebrow">05 / Machine-Readable Endpoints</p>
            <h2>API, Agent Discovery &amp; Searchability</h2>
            <p>
              Decalove exposes structured discovery documents and REST endpoints for search engines,
              documentation agents, and MCP clients:
            </p>
            <ul>
              <li><code>/llms.txt</code> — Markdown summary of endpoints and capabilities (also served at <code>/</code> when <code>Accept: text/markdown</code> is sent).</li>
              <li><code>/sitemap.xml</code> &amp; <code>/robots.txt</code> — Multilingual sitemap with <code>hreflang</code> alternates for all 7 supported languages plus <code>/docs</code>, <code>/courses</code>, <code>/privacy</code>, and <code>/terms</code>.</li>
              <li><code>/.well-known/agent-card.json</code>, <code>/.well-known/ai-catalog.json</code>, <code>/.well-known/api-catalog</code> — Agent card, AI catalog, and RFC 9727 API catalog.</li>
              <li><code>/.well-known/mcp/server-card.json</code> &amp; <code>/auth.md</code> — MCP server card and OAuth/agent registration instructions.</li>
              <li><code>/api/v1/</code> &amp; <code>/health</code> — FastAPI story engine, writing workspace API, and runtime health status.</li>
            </ul>
          </section>

          <section id="docs-i18n" className="docs-card">
            <p className="landing-eyebrow">06 / Localization &amp; Deployment</p>
            <h2>Multilingual Support &amp; Self-Hosting</h2>
            <p>
              Decalove&apos;s interface is available in <strong>7 languages</strong> with dedicated crawlable URLs:
              English (<code>/</code>), Español (<code>/es/</code>), हिन्दी (<code>/hi/</code>),
              Bahasa Indonesia (<code>/id/</code>), 日本語 (<code>/ja/</code>), Русский (<code>/ru/</code>),
              and 中文（简体） (<code>/zh/</code>).
            </p>
            <ul>
              <li><strong>Single source of truth:</strong> Translations live in <code>locales/&lt;code&gt;.json</code> and sync across Web, Ren&apos;Py (<code>game/tl/</code>), and Desktop (PySide6) via <code>make locales</code>.</li>
              <li><strong>One-command Docker stack:</strong> Run <code>./deploy.sh</code> (or <code>./deploy.sh --gpu</code> for local SDXL image generation) to start FastAPI, Celery workers, MongoDB, MinIO, Redis, and the Nginx web server.</li>
            </ul>
          </section>
        </div>
      </main>

      <footer className="landing-footer landing-container">
        <div>
          <a
            className="landing-footer-brand"
            href="#/"
            onClick={(event) => {
              event.preventDefault();
              onHome();
            }}
          >
            Decalove
          </a>
          <span>{t("landing.footer.text")}</span>
          <p style={{ fontSize: "11px", color: "var(--landing-muted)", margin: "4px 0 0" }}>
            {t("landing.footer.educational")}
          </p>
        </div>
        <nav aria-label={t("landing.footer.nav.label")}>
          <button type="button" onClick={onPlay}>{t("landing.nav.game")}</button>
          <a href="#/courses">{t("landing.footer.courses")}</a>
          <a href="#/studio">{t("landing.nav.studio")}</a>
          <a href="#/docs">{t("landing.nav.docs")}</a>
          <a href="#/privacy">{t("landing.footer.privacy")}</a>
          <a href="#/terms">{t("landing.footer.terms")}</a>
        </nav>
      </footer>
    </div>
  );
}
