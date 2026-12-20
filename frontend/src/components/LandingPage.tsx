import type { MouseEvent } from "react";
import libraryAfternoon from "../assets/library-afternoon.jpg";
import { useI18n } from "../i18n";
import { Inline, LanguagePicker, WithArrow } from "./I18n";
import "../landing.css";

// Keep section navigation separate from the app's hash routes.
function jumpToSection(event: MouseEvent<HTMLAnchorElement>, id: string) {
  event.preventDefault();
  const section = document.getElementById(id);
  section?.focus({ preventScroll: true });
  section?.scrollIntoView({
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "instant"
      : "smooth",
    block: "start",
  });
}

interface LandingPageProps {
  onPlay: () => void;
}

export function LandingPage({ onPlay }: LandingPageProps) {
  const { t } = useI18n();
  return (
    <div id="landing-top" className="landing-page" tabIndex={-1}>
      <a
        className="landing-skip-link"
        href="#landing-main"
        onClick={(event) => jumpToSection(event, "landing-main")}
      >
        {t("landing.skip")}
      </a>

      <header className="landing-header landing-container">
        <a
          className="landing-brand"
          href="#/"
          aria-label={t("landing.brand.label")}
          onClick={(event) => jumpToSection(event, "landing-top")}
        >
          <img className="landing-brand-mark" src="/favicon.png" alt="" width={32} height={32} />
          Decalove
        </a>
        <nav className="landing-nav" aria-label={t("landing.nav.label")}>
          <button type="button" onClick={onPlay}>{t("landing.nav.game")}</button>
          <a href="#/courses">{t("landing.nav.courses")}</a>
          <a href="#/studio">{t("landing.nav.studio")}</a>
          <a href="#/editor">{t("landing.nav.editor")}</a>
          <a href="#/docs">{t("landing.nav.docs")}</a>
          <LanguagePicker className="landing-language" />
        </nav>
      </header>

      <main id="landing-main" tabIndex={-1}>
        <section className="landing-hero landing-container" aria-labelledby="landing-title">
          <div>
            <p className="landing-eyebrow">{t("landing.eyebrow")}</p>
            <h1 id="landing-title"><Inline text={t("landing.hero.h1")} /></h1>
          </div>
          <div className="landing-hero-copy">
            <p>{t("landing.hero.copy")}</p>
            <a
              className="landing-text-link"
              href="#explore"
              onClick={(event) => jumpToSection(event, "explore")}
            >
              <WithArrow text={t("landing.hero.button")} />
            </a>
          </div>
        </section>

        <section id="explore" className="landing-explore landing-container" aria-labelledby="explore-title" tabIndex={-1}>
          <div className="landing-section-heading">
            <h2 id="explore-title">{t("landing.explore.title")}</h2>
            <p>{t("landing.section.heading")}</p>
          </div>

          <div className="landing-paths">
            <article className="landing-path" aria-labelledby="game-title">
              <figure className="landing-game-preview">
                <img
                  src={libraryAfternoon}
                  alt={t("landing.alt.desc")}
                  width={1536}
                  height={1024}
                  fetchPriority="high"
                />
                <figcaption>{t("landing.game.caption")}</figcaption>
              </figure>
              <div className="landing-path-content">
                <p className="landing-eyebrow"><span aria-hidden="true">01 / </span>{t("landing.path.game.eyebrow")}</p>
                <h3 id="game-title">{t("landing.path.game")}</h3>
                <p className="landing-path-description">{t("landing.path.game.desc")}</p>
                <ul className="landing-path-features">
                  <li>{t("landing.path.game.features.1")}</li>
                  <li>{t("landing.path.game.features.2")}</li>
                  <li>{t("landing.path.game.features.3")}</li>
                </ul>
                <button className="landing-button" type="button" onClick={onPlay}>
                  <WithArrow text={t("landing.button.play")} />
                </button>
              </div>
            </article>

            <article className="landing-path" aria-labelledby="courses-title">
              <div className="landing-course-preview">
                <p>{t("landing.courses.preview.title")}</p>
                <ol>
                  <li><span aria-hidden="true">01</span>{t("landing.courses.preview.1")}</li>
                  <li><span aria-hidden="true">02</span>{t("landing.courses.preview.2")}</li>
                  <li><span aria-hidden="true">03</span>{t("landing.courses.preview.3")}</li>
                </ol>
              </div>
              <div className="landing-path-content">
                <p className="landing-eyebrow"><span aria-hidden="true">02 / </span>{t("landing.path.learn")}</p>
                <h3 id="courses-title">{t("landing.path.learn.title")}</h3>
                <p className="landing-path-description">{t("landing.path.learn.desc")}</p>
                <ul className="landing-path-features">
                  <li>{t("landing.path.learn.features.1")}</li>
                  <li>{t("landing.path.learn.features.2")}</li>
                  <li>{t("landing.path.learn.features.3")}</li>
                </ul>
                <a className="landing-button" href="#/courses">
                  <WithArrow text={t("landing.button.courses")} />
                </a>
              </div>
            </article>

            <article className="landing-path" aria-labelledby="studio-title">
              <div className="landing-studio-preview">
                <div className="landing-manuscript" role="img" aria-label={t("landing.manuscript.label")}>
                  <div className="landing-manuscript-label">
                    {t("landing.manuscript.kicker")} <span>{t("landing.manuscript.format")}</span>
                  </div>
                  <p className="landing-manuscript-title">{t("landing.manuscript.title")}</p>
                  <p>{t("landing.manuscript.line1")}<br />{t("landing.manuscript.line2")}</p>
                </div>
              </div>
              <div className="landing-path-content">
                <p className="landing-eyebrow"><span aria-hidden="true">03 / </span>{t("landing.path.write")}</p>
                <h3 id="studio-title">{t("landing.path.write.title")}</h3>
                <p className="landing-path-description">{t("landing.path.write.desc")}</p>
                <ul className="landing-path-features">
                  <li>{t("landing.path.write.features.1")}</li>
                  <li>{t("landing.path.write.features.2")}</li>
                  <li>{t("landing.path.write.features.3")}</li>
                </ul>
                <a className="landing-button" href="#/studio">
                  <WithArrow text={t("landing.button.studio")} />
                </a>
              </div>
            </article>
          </div>
          <p className="landing-browser-note">{t("landing.browser.note")}</p>
        </section>

        <section id="features" className="landing-details landing-container" aria-labelledby="features-title" tabIndex={-1}>
          <div className="landing-section-heading">
            <div>
              <p className="landing-eyebrow">{t("landing.details.eyebrow")}</p>
              <h2 id="features-title">{t("landing.details.title")}</h2>
            </div>
            <p>{t("landing.details.subtitle")}</p>
          </div>

          <div className="landing-detail-grid">
            <article className="landing-detail-card">
              <p className="landing-eyebrow">01 / {t("landing.path.game")}</p>
              <h3>{t("landing.details.game.title")}</h3>
              <p>{t("landing.details.game.desc")}</p>
              <ul className="landing-path-features">
                <li>{t("landing.details.game.point1")}</li>
                <li>{t("landing.details.game.point2")}</li>
                <li>{t("landing.details.game.point3")}</li>
              </ul>
            </article>

            <article className="landing-detail-card">
              <p className="landing-eyebrow">02 / {t("landing.path.learn.title")}</p>
              <h3>{t("landing.details.courses.title")}</h3>
              <p>{t("landing.details.courses.desc")}</p>
              <ul className="landing-path-features">
                <li>{t("landing.details.courses.point1")}</li>
                <li>{t("landing.details.courses.point2")}</li>
                <li>{t("landing.details.courses.point3")}</li>
              </ul>
            </article>

            <article className="landing-detail-card">
              <p className="landing-eyebrow">03 / {t("landing.path.write.title")}</p>
              <h3>{t("landing.details.studio.title")}</h3>
              <p>{t("landing.details.studio.desc")}</p>
              <ul className="landing-path-features">
                <li>{t("landing.details.studio.point1")}</li>
                <li>{t("landing.details.studio.point2")}</li>
                <li>{t("landing.details.studio.point3")}</li>
              </ul>
            </article>

            <article className="landing-detail-card">
              <p className="landing-eyebrow">04 / {t("landing.nav.editor")}</p>
              <h3>{t("landing.details.editor.title")}</h3>
              <p>{t("landing.details.editor.desc")}</p>
              <ul className="landing-path-features">
                <li>{t("landing.details.editor.point1")}</li>
                <li>{t("landing.details.editor.point2")}</li>
                <li>{t("landing.details.editor.point3")}</li>
              </ul>
            </article>
          </div>

          <div className="landing-details-footer">
            <a className="landing-text-link" href="#/docs">
              <WithArrow text={t("landing.button.docs")} />
            </a>
          </div>
        </section>

        <section className="landing-guide landing-container" aria-labelledby="guide-title">
          <div className="landing-guide-intro">
            <p className="landing-eyebrow">{t("landing.guide.eyebrow")}</p>
            <h2 id="guide-title">{t("landing.section.guide")}</h2>
            <p><Inline text={t("landing.section.guide.intro")} /></p>
          </div>
          <div className="landing-questions">
            {(["q1", "q2", "q3", "q4", "q5", "q6"] as const).map((question) => (
              <details key={question}>
                <summary>{t(`landing.questions.${question}`)}<span className="landing-detail-toggle" aria-hidden="true" /></summary>
                <p>{t(`landing.questions.${question}.ans`)}</p>
              </details>
            ))}
          </div>
        </section>
      </main>

      <footer className="landing-footer landing-container">
        <div>
          <a className="landing-footer-brand" href="#/" onClick={(event) => jumpToSection(event, "landing-top")}>Decalove</a>
          <span>{t("landing.footer.text")}</span>
          <p style={{ fontSize: "11px", color: "var(--landing-muted)", margin: "4px 0 0" }}>{t("landing.footer.educational")}</p>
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
