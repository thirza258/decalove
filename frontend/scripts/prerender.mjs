import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIST = path.join(ROOT, "dist");
const SSR_DIR = path.join(ROOT, ".ssr-tmp");
const LOCALES_DIR = path.join(ROOT, "src", "locales");
const SITE_ORIGIN = "https://decalove.nevatal.id";

function escapeHtml(value) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function findBuiltImageSrc() {
  const assetsDir = path.join(DIST, "assets");
  if (!fs.existsSync(assetsDir)) return null;
  const match = fs.readdirSync(assetsDir).find((name) => /^library-afternoon-.*\.(jpg|jpeg|png|webp)$/i.test(name));
  return match ? `/assets/${match}` : null;
}

function buildJsonLd(code, messages, english, canonical) {
  const t = (key) => messages[key] ?? english[key] ?? key;
  const app = {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    name: "Decalove",
    url: canonical,
    inLanguage: code,
    applicationCategory: "GameApplication, EducationalApplication",
    operatingSystem: "Any",
    description: t("landing.meta.description"),
    featureList: [
      t("landing.details.game.title"),
      t("landing.details.courses.title"),
      t("landing.details.studio.title"),
      t("landing.details.editor.title"),
    ],
  };
  const faq = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    inLanguage: code,
    mainEntity: ["q1", "q2", "q3", "q4", "q5", "q6"].map((q) => ({
      "@type": "Question",
      name: t(`landing.questions.${q}`),
      acceptedAnswer: {
        "@type": "Answer",
        text: t(`landing.questions.${q}.ans`),
      },
    })),
  };
  return JSON.stringify([app, faq]).replace(/</g, "\\u003c");
}

function renderHtmlPage({ template, code, raw, title, description, canonical, appHtml, jsonLd, alternates }) {
  let html = template
    .replace(/<html lang="[^"]*">/, `<html lang="${escapeHtml(code)}">`)
    .replace(/<title>[^<]*<\/title>/, `<title>${escapeHtml(title)}</title>`)
    .replace(
      /<meta name="description" content="[^"]*"\s*\/?>/,
      `<meta name="description" content="${escapeHtml(description)}" />`,
    )
    .replace(
      /<link rel="canonical" href="[^"]*"\s*\/?>/,
      `<link rel="canonical" href="${escapeHtml(canonical)}" />`,
    );

  if (alternates) {
    html = html.replace(/<link rel="alternate" hreflang="[^"]*" href="[^"]*"\s*\/?>\s*/g, "");
    html = html.replace(
      `<link rel="canonical" href="${escapeHtml(canonical)}" />`,
      `<link rel="canonical" href="${escapeHtml(canonical)}" />\n${alternates}`,
    );
  }

  const headInjections = [];
  if (jsonLd) {
    headInjections.push(`    <script type="application/ld+json">${jsonLd}</script>`);
  }
  if (code !== "en") {
    const payload = JSON.stringify({ lang: code, messages: raw }).replace(/</g, "\\u003c");
    headInjections.push(`    <script id="decalove-i18n" type="application/json">${payload}</script>`);
  }
  if (headInjections.length) {
    html = html.replace("</head>", `${headInjections.join("\n")}\n  </head>`);
  }

  return html.replace('<div id="root"></div>', `<div id="root">${appHtml}</div>`);
}

async function main() {
  const ssrEntry = pathToFileURL(path.join(SSR_DIR, "prerender.js")).href;
  const { renderLandingHtml, renderDocsHtml } = await import(ssrEntry);
  const template = fs.readFileSync(path.join(DIST, "index.html"), "utf8");
  const english = JSON.parse(fs.readFileSync(path.join(LOCALES_DIR, "en.json"), "utf8"));
  const localeFiles = fs.readdirSync(LOCALES_DIR).filter((name) => name.endsWith(".json")).sort();
  const codes = localeFiles.map((name) => path.basename(name, ".json"));
  const builtImageSrc = findBuiltImageSrc();

  const docsAlternates = [
    `    <link rel="alternate" hreflang="x-default" href="${SITE_ORIGIN}/docs/" />`,
    ...codes.map((c) => `    <link rel="alternate" hreflang="${c}" href="${SITE_ORIGIN}${c === "en" ? "/docs/" : `/${c}/docs/`}" />`),
  ].join("\n");

  for (const code of codes) {
    const raw = JSON.parse(fs.readFileSync(path.join(LOCALES_DIR, `${code}.json`), "utf8"));
    const messages = code === "en" ? english : { ...english, ...raw };

    // 1. Prerender landing page for this language
    let landingHtml = renderLandingHtml(code, messages);
    if (builtImageSrc) {
      landingHtml = landingHtml.replace(/\/assets\/library-afternoon-[^"']+/g, builtImageSrc);
    }
    const canonical = `${SITE_ORIGIN}${code === "en" ? "/" : `/${code}/`}`;
    const html = renderHtmlPage({
      template,
      code,
      raw,
      title: messages["landing.meta.title"] ?? english["landing.meta.title"],
      description: messages["landing.meta.description"] ?? english["landing.meta.description"],
      canonical,
      appHtml: landingHtml,
      jsonLd: buildJsonLd(code, messages, english, canonical),
      alternates: null,
    });
    const outPath = code === "en"
      ? path.join(DIST, "index.html")
      : path.join(DIST, code, "index.html");
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, html, "utf8");
    console.log(`prerendered ${path.relative(ROOT, outPath)} (${code})`);

    // 2. Prerender documentation page for this language
    const docsHtml = renderDocsHtml(code, messages);
    const docsCanonical = `${SITE_ORIGIN}${code === "en" ? "/docs/" : `/${code}/docs/`}`;
    const docsFull = renderHtmlPage({
      template,
      code,
      raw,
      title: `${messages["landing.docs.title"] ?? english["landing.docs.title"]} — Decalove`,
      description: messages["landing.docs.lead"] ?? english["landing.docs.lead"],
      canonical: docsCanonical,
      appHtml: docsHtml,
      jsonLd: null,
      alternates: docsAlternates,
    });
    const docsOutPath = code === "en"
      ? path.join(DIST, "docs", "index.html")
      : path.join(DIST, code, "docs", "index.html");
    fs.mkdirSync(path.dirname(docsOutPath), { recursive: true });
    fs.writeFileSync(docsOutPath, docsFull, "utf8");
    console.log(`prerendered ${path.relative(ROOT, docsOutPath)} (${code}/docs)`);
  }
}

try {
  await main();
} finally {
  fs.rmSync(SSR_DIR, { recursive: true, force: true });
}
