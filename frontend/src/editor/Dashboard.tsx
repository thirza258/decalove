/**
 * The project home: start something new from a template, or pick up where you left off.
 *
 * Projects are reached by their private link, like writing workspaces, so this browser
 * remembers the ones it has opened. Nothing here lists anyone else's projects.
 */

import { useEffect, useRef, useState } from "react";
import { editorApi } from "./api";
import type { Template } from "./api";
import { forgetProject, readRecent, rememberProject } from "./recent";
import type { RecentProject } from "./recent";
import { SettingsDialog } from "./dialogs";
import { download, relativeTime } from "./util";

const FALLBACK_TEMPLATES: Template[] = [
  { id: "blank", name: "Blank project", genre: "Any", description: "One empty scene. Bring your own story." },
  { id: "traditional", name: "Traditional VN", genre: "Drama", description: "A meeting, a choice, and two ways the first day ends." },
  { id: "dating-sim", name: "Dating sim", genre: "Romance", description: "Two people, affection that adds up, and a route each." },
  { id: "mystery", name: "Mystery", genre: "Mystery", description: "A locked room, a clue you can miss, and an ending that depends on it." },
  { id: "kinetic", name: "Kinetic novel", genre: "Literary", description: "No choices: a story told straight through." },
  { id: "adventure", name: "Choice-based adventure", genre: "Adventure", description: "A fork in the road with three endings." },
];

const open = (id: string, extra = "") => { window.location.hash = `/editor?project=${id}${extra}`; };

export function Dashboard() {
  const [templates, setTemplates] = useState<Template[]>(FALLBACK_TEMPLATES);
  const [available, setAvailable] = useState<"checking" | "ready" | "offline">("checking");
  const [template, setTemplate] = useState("traditional");
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [recent, setRecent] = useState<RecentProject[]>(readRecent);
  const [showArchived, setShowArchived] = useState(false);
  const [link, setLink] = useState("");
  const [settings, setSettings] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const abort = new AbortController();
    editorApi.status(abort.signal).then((status) => {
      if (status.templates.length) setTemplates(status.templates);
      setAvailable("ready");
    }).catch(() => { if (!abort.signal.aborted) setAvailable("offline"); });
    return () => abort.abort();
  }, []);

  async function create() {
    setBusy("create"); setError("");
    try {
      const record = await editorApi.create(template, title.trim(), author.trim());
      rememberProject({ id: record.id, title: record.data.meta.title });
      open(record.id);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "The project could not be created."); }
    finally { setBusy(""); }
  }

  async function importProject(file: File) {
    setBusy("import"); setError("");
    try {
      const record = await editorApi.importFile(file);
      rememberProject({ id: record.id, title: record.data.meta.title });
      if (record.warnings.length) setNotice(`Imported with notes: ${record.warnings.join(" ")}`);
      open(record.id);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "That file could not be imported."); }
    finally { setBusy(""); }
  }

  async function duplicate(id: string) {
    setBusy(id); setError("");
    try {
      const copy = await editorApi.duplicate(id);
      rememberProject({ id: copy.id, title: copy.data.meta.title, stats: copy.stats });
      setRecent(readRecent());
      setNotice(`Duplicated as “${copy.data.meta.title}”.`);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Could not duplicate."); }
    finally { setBusy(""); }
  }

  async function exportProject(project: RecentProject) {
    setBusy(project.id); setError("");
    try { download(`${project.title || "project"}.zip`, await editorApi.exportZip(project.id)); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Could not export."); }
    finally { setBusy(""); }
  }

  function archive(project: RecentProject, archived: boolean) {
    rememberProject({ id: project.id, archived });
    setRecent(readRecent());
  }

  function openLink() {
    const match = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i.exec(link);
    if (!match) { setError("Paste a project link or its id (it looks like 1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed)."); return; }
    open(match[0].toLowerCase());
  }

  const visible = recent.filter((p) => showArchived || !p.archived);
  const archivedCount = recent.filter((p) => p.archived).length;

  return (
    <div className="ed-dash">
      <div className="ed-dash-inner">
        <nav className="ed-dash-nav" aria-label="Editor navigation">
          <a className="ed-brand" href="#/"><img className="ed-brand-mark" src="/favicon.png" alt="" width={26} height={26} />DecaLove Game Editor</a>
          <div className="ed-row">
            <a className="ed-button ghost" href="#/studio">Writing studio</a>
            <a className="ed-button ghost" href="#/play">Play the story</a>
            <button className="ed-button" onClick={() => setSettings(true)}>Settings</button>
          </div>
        </nav>

        <section className="ed-dash-hero" aria-labelledby="dash-title">
          <div>
            <p className="ed-badge">Story-first · no code required</p>
            <h1 id="dash-title" style={{ marginTop: 12 }}>Build a visual novel by thinking in <em>scenes, characters and choices.</em></h1>
            <p>Write dialogue as fast as you type, drag characters onto the stage, connect choices on a story map and play it straight away. DecaLove keeps the game data tidy underneath.</p>
          </div>
          <div className="ed-card">
            <h2 style={{ fontSize: "1.05em", marginBottom: 8 }}>Open an existing project</h2>
            <div className="ed-row">
              <input aria-label="Project link or id" placeholder="Paste a project link" value={link} onChange={(e) => setLink(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") openLink(); }} style={{ flex: 1 }} />
              <button className="ed-button" onClick={openLink}>Open</button>
            </div>
            <div className="ed-row" style={{ marginTop: 10 }}>
              <button className="ed-button" disabled={busy === "import"} onClick={() => fileInput.current?.click()}>
                {busy === "import" ? "Importing…" : "Import project (.zip / .json)"}
              </button>
              <input ref={fileInput} hidden type="file" accept=".zip,.json,application/zip,application/json" aria-label="Import project file"
                onChange={(e) => { const file = e.target.files?.[0]; if (file) void importProject(file); e.target.value = ""; }} />
            </div>
          </div>
        </section>

        {available === "offline" && <div className="ed-banner error" role="alert"><p>The DecaLove server cannot be reached, so new projects cannot be created right now.</p></div>}
        {error && <div className="ed-banner error" role="alert"><p>{error}</p><button className="ed-link" onClick={() => setError("")}>Dismiss</button></div>}
        {notice && <div className="ed-banner" role="status"><p>{notice}</p><button className="ed-link" onClick={() => setNotice("")}>Dismiss</button></div>}

        <section aria-labelledby="new-title">
          <div className="ed-section-title"><h2 id="new-title">Start a new project</h2><span className="ed-muted">Templates are small on purpose: change anything.</span></div>
          <div className="ed-templates" role="group" aria-label="Templates">
            {templates.map((t) => (
              <button key={t.id} className="ed-template" aria-pressed={template === t.id} onClick={() => setTemplate(t.id)}>
                <em>{t.genre}</em><strong>{t.name}</strong><span>{t.description}</span>
              </button>
            ))}
          </div>
          <div className="ed-new-form">
            <label className="ed-field"><span>Title</span>
              <input value={title} maxLength={120} placeholder={templates.find((t) => t.id === template)?.name ?? "My visual novel"} onChange={(e) => setTitle(e.target.value)} /></label>
            <label className="ed-field"><span>Author</span><input value={author} maxLength={120} onChange={(e) => setAuthor(e.target.value)} /></label>
            <button className="ed-button primary" style={{ marginBottom: 10 }} disabled={busy === "create" || available === "offline"} onClick={() => void create()}>
              {busy === "create" ? "Creating…" : "Create project"}
            </button>
          </div>
        </section>

        <section aria-labelledby="recent-title">
          <div className="ed-section-title">
            <h2 id="recent-title">Your projects</h2>
            {archivedCount > 0 && <button className="ed-link" onClick={() => setShowArchived(!showArchived)}>{showArchived ? "Hide" : "Show"} archived ({archivedCount})</button>}
          </div>
          {!visible.length ? <div className="ed-empty">Projects you create or open in this browser appear here. Keep each project’s link to open it on another device.</div> : (
            <div className="ed-projects">
              {visible.map((p) => (
                <article key={p.id} className={`ed-project${p.archived ? " archived" : ""}`} aria-labelledby={`project-${p.id}`}>
                  <div className="ed-row" style={{ alignItems: "flex-start" }}>
                    {p.cover && <img className="ed-thumb" src={editorApi.assetUrl(p.id, p.cover)} alt="" width={64} height={64} />}
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <h3 id={`project-${p.id}`}>{p.title || "Untitled visual novel"}</h3>
                      <p className="ed-faint">{p.version ? `v${p.version} · ` : ""}Edited {relativeTime(p.updatedAt) || "recently"}{p.archived ? " · archived" : ""}</p>
                    </div>
                  </div>
                  <div style={{ display: "grid", gap: 8 }}>
                    {p.description && <p>{p.description}</p>}
                    {p.stats && <>
                      <div className="ed-stats">
                        <span><b>{p.stats.scenes}</b> scenes</span><span><b>{p.stats.characters}</b> characters</span>
                        <span><b>{p.stats.dialogueLines}</b> lines</span><span><b>{p.stats.backgrounds}</b> backgrounds</span>
                        <span><b>{p.stats.music}</b> tracks</span>
                      </div>
                      <div className="ed-row">
                        <div className="ed-progress" style={{ flex: 1 }} role="progressbar" aria-label="Story progress" aria-valuenow={p.stats.completion} aria-valuemin={0} aria-valuemax={100}>
                          <span style={{ width: `${p.stats.completion}%` }} /></div>
                        <span className="ed-faint">{p.stats.completion}%</span>
                      </div>
                      <div className="ed-row">
                        {p.stats.errors > 0 && <span className="ed-badge error">{p.stats.errors} errors</span>}
                        {p.stats.warnings > 0 && <span className="ed-badge warning">{p.stats.warnings} warnings</span>}
                        {!p.stats.errors && !p.stats.warnings && <span className="ed-badge">No problems</span>}
                      </div>
                    </>}
                  </div>
                  <div className="ed-row">
                    <button className="ed-button primary" onClick={() => open(p.id)}>Continue editing</button>
                    <button className="ed-button" onClick={() => open(p.id, "&play=1")}>▶ Preview</button>
                    <button className="ed-button" onClick={() => open(p.id, "&build=1")}>Build</button>
                    <details className="ed-more" style={{ position: "relative" }}>
                      <summary className="ed-button ghost" aria-label={`More actions for ${p.title}`}>⋯</summary>
                      <div className="ed-card" style={{ position: "absolute", right: 0, zIndex: 5, display: "grid", gap: 4, minWidth: 180 }}>
                        <button className="ed-button ghost" disabled={busy === p.id} onClick={() => void duplicate(p.id)}>Duplicate</button>
                        <button className="ed-button ghost" disabled={busy === p.id} onClick={() => void exportProject(p)}>Export (.zip)</button>
                        <button className="ed-button ghost" onClick={() => archive(p, !p.archived)}>{p.archived ? "Unarchive" : "Archive"}</button>
                        <button className="ed-button ghost danger" onClick={() => {
                          if (window.confirm(`Remove “${p.title}” from this list? The project itself is kept; keep its link to open it again.`)) { forgetProject(p.id); setRecent(readRecent()); }
                        }}>Remove from list</button>
                      </div>
                    </details>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
      {settings && <SettingsDialog onClose={() => setSettings(false)} />}
    </div>
  );
}
