/**
 * Settings › MCP & Knowledge: the documents behind the game, and the agents allowed in.
 */

import { useEffect, useRef, useState } from "react";
import { EditorError, editorApi } from "./api";
import type { Proposal } from "./api";
import { ReviewDialog } from "./AgentPanel";
import { impact } from "./knowledge";
import { useKnowledge } from "./knowledgeContext";
import type { KnowledgeRole, Permission, Project, TruthField } from "./model";
import { useProject } from "./projectContext";
import { Field, Modal } from "./ui";
import { relativeTime } from "./util";
import { useWorkspace } from "./workspaceContext";

const ROLES: { id: KnowledgeRole; label: string }[] = [
  { id: "auto", label: "Not set" }, { id: "story", label: "Story / scene source" }, { id: "character", label: "Character definition" },
  { id: "world", label: "World building" }, { id: "location", label: "Location database" }, { id: "assets", label: "Asset metadata" },
  { id: "ignore", label: "Ignore" },
];
const TRUTH: { id: TruthField; label: string }[] = [
  { id: "profile", label: "Character information" }, { id: "personality", label: "Personality" },
  { id: "dialogue-style", label: "Dialogue style" }, { id: "sprites", label: "Expressions" },
];
const PERMISSIONS: { id: Permission; title: string; text: string }[] = [
  { id: "read", title: "Read", text: "Agents can inspect the project, documents and assets. Nothing changes." },
  { id: "suggest", title: "Suggest (default)", text: "Agents plan changes; you review and apply them here." },
  { id: "edit", title: "Edit", text: "Agents create, update and delete content directly. Every change is recorded and revertible." },
  { id: "full", title: "Full", text: "Edit, plus title, start scene and other settings. For trusted local agents." },
];

export function KnowledgeDialog({ onClose }: { onClose: () => void }) {
  const { project, update, id, flush, adopt, currentRevision } = useProject();
  const knowledge = useKnowledge();
  const ui = useWorkspace();
  const [selected, setSelected] = useState<string | null>(project.knowledge.sources[0]?.id ?? null);
  const [review, setReview] = useState<Proposal | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const folderInput = useRef<HTMLInputElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const source = project.knowledge.sources.find((s) => s.id === selected) ?? project.knowledge.sources[0];
  const changes = source ? knowledge.changes[source.id] : undefined;
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const mcpUrl = token ? editorApi.mcpUrl(token) : "";
  useEffect(() => {
    let active = true;
    editorApi.mcpToken(id).then((r) => { if (active) setToken(r.token); }).catch(() => { if (active) setToken(null); });
    return () => { active = false; };
  }, [id]);
  async function changeToken(action: "issue" | "revoke") {
    setError("");
    try {
      const result = action === "issue" ? await editorApi.issueMcpToken(id) : await editorApi.revokeMcpToken(id);
      setToken(result.token);
      ui.toast(action === "issue" ? "New MCP address created. Any previous address stopped working." : "MCP access revoked.");
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Could not change MCP access."); }
  }
  const setSettings = (patch: Partial<Project["settings"]>) => update((p) => ({ ...p, settings: { ...p.settings, ...patch } }));

  async function importDoc(path: string) {
    if (!source) return;
    setBusy(path); setError("");
    try {
      if (!(await flush())) throw new Error("Save the project first.");
      setReview(await knowledge.importDocument(source.id, path));
    } catch (failure) { setError(failure instanceof Error ? failure.message : "The document could not be imported."); }
    finally { setBusy(""); }
  }

  async function apply(proposal: Proposal, include: number[] | null) {
    try {
      if (!(await flush())) throw new Error("Save the project first.");
      const record = await editorApi.apply(id, proposal.id, currentRevision(), include);
      adopt(record, `Applied ${proposal.summary}.`);
      knowledge.markSynced(proposal.references);
      setReview(null);
    } catch (failure) {
      if (failure instanceof EditorError && failure.status === 409) setReview(await editorApi.proposal(id, proposal.id));
      else setError(failure instanceof Error ? failure.message : "Could not apply.");
    }
  }

  return (
    <Modal wide title="MCP & Knowledge" onClose={onClose} actions={<button className="ed-button primary" onClick={onClose}>Done</button>}>
      {(error || knowledge.error) && <p className="ed-banner error" role="alert">{error || knowledge.error}</p>}
      <h3>Connected knowledge</h3>
      <p className="ed-muted">Story documents, character sheets and lore that DecaLove reads <b>in this browser</b>. File contents stay on this device; the project keeps only file names and fingerprints so it can tell when a document changes.</p>
      <div className="ed-sources">
        {project.knowledge.sources.map((s) => {
          const state = knowledge.status[s.id];
          return (
            <div key={s.id} className="ed-source" style={{ borderColor: source?.id === s.id ? "var(--ed-accent)" : undefined }}>
              <span className="icon" aria-hidden="true">{s.kind === "folder" ? "📁" : "📄"}</span>
              <button className="ed-link" style={{ textAlign: "left", color: "inherit" }} onClick={() => setSelected(s.id)}>
                <b>{s.name}</b>
                <div className="detail">{s.location} · {s.files.length} files · {s.permission === "write" ? "read & write" : "read only"}
                  {s.lastSync && ` · indexed ${relativeTime(s.lastSync)}`} · {state === "connected" ? "✓ Connected" : state === "scanning" ? "Scanning…"
                  : state === "needs-permission" ? "Needs permission" : state === "error" ? "Could not read" : "Snapshot (re-select to refresh)"}</div>
              </button>
              <span className="ed-row">
                <label className="ed-row ed-faint"><input type="checkbox" checked={s.enabled} onChange={(e) => knowledge.setEnabled(s.id, e.target.checked)} /> Use</label>
                {state === "needs-permission" ? <button className="ed-button small" onClick={() => void knowledge.reconnect(s.id)}>Reconnect</button>
                  : state === "connected" ? <button className="ed-button small" onClick={() => void knowledge.rescan(s.id)}>Rescan</button>
                  : <button className="ed-button small" onClick={() => (s.kind === "folder" && knowledge.canPickFolders ? void knowledge.reconnect(s.id) : folderInput.current?.click())}>Re-select</button>}
                <button className="ed-icon" aria-label={`Disconnect ${s.name}`} onClick={() => { if (window.confirm(`Disconnect “${s.name}”? Imported scenes and characters stay in the project.`)) void knowledge.disconnect(s.id); }}>✕</button>
              </span>
            </div>
          );
        })}
      </div>
      <div className="ed-row" style={{ margin: "10px 0 18px" }}>
        {knowledge.canPickFolders && <>
          <button className="ed-button" onClick={() => void knowledge.connectFolder(false)}>+ Connect a folder</button>
          <button className="ed-button" onClick={() => void knowledge.connectFolder(true)} title="Also lets DecaLove write generated documentation into it">+ Folder with write access</button>
        </>}
        {!knowledge.canPickFolders && <button className="ed-button" onClick={() => folderInput.current?.click()}>+ Add a folder (snapshot)</button>}
        <button className="ed-button" onClick={() => fileInput.current?.click()}>+ Add documents</button>
        <span className="ed-faint">Markdown, text, JSON, YAML, CSV</span>
        <input ref={folderInput} hidden type="file" multiple aria-label="Choose a folder" {...{ webkitdirectory: "", directory: "" }}
          onChange={(e) => { void knowledge.addFiles([...(e.target.files ?? [])], "folder"); e.target.value = ""; }} />
        <input ref={fileInput} hidden type="file" multiple aria-label="Choose documents" accept=".md,.markdown,.txt,.json,.yaml,.yml,.csv,.dlv"
          onChange={(e) => { void knowledge.addFiles([...(e.target.files ?? [])], "files"); e.target.value = ""; }} />
      </div>

      {source && <>
        {changes && changes.changed.length > 0 && changes.changed.map((doc) => {
          const affected = impact(project, source.id, doc.path);
          return (
            <div key={doc.path} className="ed-banner warning" style={{ borderRadius: 8, marginBottom: 8 }}>
              <p>⚠ <b>{doc.path}</b> changed {relativeTime(doc.modified)}. May affect {[
                affected.characters.length ? affected.characters.map((c) => `${c.name}'s profile`).join(", ") : "",
                affected.scenes.length + affected.appearing.length ? `${affected.scenes.length + affected.appearing.length} scenes` : "",
                affected.lines ? `${affected.lines} dialogue lines` : ""].filter(Boolean).join(" · ") || "nothing imported yet"}.</p>
              <button className="ed-button small primary" disabled={busy === doc.path} onClick={() => void importDoc(doc.path)}>Review & sync</button>
              <button className="ed-button small" onClick={() => knowledge.markSynced([doc.path])}>Ignore</button>
            </div>
          );
        })}
        <h3 style={{ marginTop: 6 }}>Documents in “{source.name}”</h3>
        <p className="ed-muted">Tell DecaLove what each document is. Story documents become scenes (see DecaLove Script in the docs); character sheets become characters. World, location and asset notes are context for DecaLove AI.</p>
        <div style={{ maxHeight: 320, overflow: "auto" }}>
          <table className="ed-files">
            <thead><tr><th>Document</th><th>Represents</th><th>Source of truth for</th><th>Status</th><th /></tr></thead>
            <tbody>
              {source.files.map((file) => {
                const changed = changes?.changed.some((d) => d.path === file.path);
                return (
                  <tr key={file.path}>
                    <td title={file.path}>{file.path}</td>
                    <td><select aria-label={`What ${file.path} represents`} value={file.role} onChange={(e) => knowledge.setRole(source.id, file.path, e.target.value as KnowledgeRole)}>
                      {ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}</select></td>
                    <td>{file.role === "character" ? <div style={{ display: "grid", gap: 2 }}>{TRUTH.map((t) => (
                      <label key={t.id} className="ed-row" style={{ gap: 4 }}><input type="checkbox" checked={!file.truth.length || file.truth.includes(t.id)} onChange={(e) => {
                        const current = file.truth.length ? file.truth : TRUTH.map((x) => x.id);
                        knowledge.setTruth(source.id, file.path, e.target.checked ? [...current, t.id] : current.filter((x) => x !== t.id));
                      }} />{t.label}</label>))}</div> : <span className="ed-faint">{file.role === "story" ? "Scenes" : "—"}</span>}</td>
                    <td>{changed ? <span className="ed-badge warning">changed</span> : file.syncedHash ? <span className="ed-badge">synced</span> : <span className="ed-faint">not imported</span>}</td>
                    <td>{(file.role === "story" || file.role === "character") && (
                      <button className="ed-button small" disabled={busy === file.path} onClick={() => void importDoc(file.path)}>{file.syncedHash ? "Sync" : "Import"}</button>)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!source.files.length && <p className="ed-muted">No readable documents in this source.</p>}
        </div>
      </>}

      <h3 style={{ marginTop: 18 }}>Source of truth</h3>
      <div className="ed-perms" role="radiogroup" aria-label="Source of truth">
        {([["documents", "External documents", "When a document changes, DecaLove offers to update the game."],
          ["project", "DecaLove project", "The game leads; generate documentation from it."],
          ["manual", "Manual / no sync", "Nothing is suggested; import or sync when you choose."]] as const).map(([value, title, text]) => (
          <button key={value} role="radio" aria-checked={project.settings.sourceOfTruth === value} aria-pressed={project.settings.sourceOfTruth === value}
            className="ed-perm" onClick={() => setSettings({ sourceOfTruth: value })}><b>{title}</b><span>{text}</span></button>
        ))}
      </div>

      <h3 style={{ marginTop: 18 }}>Privacy</h3>
      <div className="ed-perms" role="radiogroup" aria-label="Context source">
        <button role="radio" aria-checked={project.settings.contextSource === "local"} aria-pressed={project.settings.contextSource === "local"} className="ed-perm"
          onClick={() => setSettings({ contextSource: "local" })}><b>● Local</b><span>Document text never leaves this device. DecaLove AI sees only the project.</span></button>
        <button role="radio" aria-checked={project.settings.contextSource === "cloud"} aria-pressed={project.settings.contextSource === "cloud"} className="ed-perm"
          onClick={() => setSettings({ contextSource: "cloud" })}><b>○ Cloud AI</b><span>Relevant excerpts may be sent with an AI request — you see which files and confirm every time.</span></button>
      </div>

      <h3 style={{ marginTop: 18 }}>MCP server for agents</h3>
      <p className="ed-muted">Agents such as Claude Code, Claude Desktop or Cursor can read and change this project through DecaLove's own tools — never by editing files directly. They get their own address, not your project link, so they can only do what you allow below. Revoke it at any time.</p>
      {token === undefined ? <p className="ed-faint">Checking MCP access…</p> : !token ? (
        <button className="ed-button" onClick={() => void changeToken("issue")}>Create MCP address</button>
      ) : <>
        <Field label="Endpoint (Streamable HTTP)"><code className="ed-code">{mcpUrl}</code></Field>
        <Field label="Claude Code"><code className="ed-code">{`claude mcp add --transport http decalove ${mcpUrl}`}</code></Field>
        <details><summary className="ed-link">Other MCP clients</summary>
          <code className="ed-code">{JSON.stringify({ mcpServers: { decalove: { type: "http", url: mcpUrl } } }, null, 2)}</code></details>
        <div className="ed-row" style={{ margin: "8px 0" }}>
          <button className="ed-button small" onClick={() => void navigator.clipboard?.writeText(mcpUrl).then(() => ui.toast("Copied the MCP address."))}>Copy address</button>
          <button className="ed-button small" onClick={() => void changeToken("issue")}>New address</button>
          <button className="ed-button small danger" onClick={() => void changeToken("revoke")}>Revoke access</button>
        </div>
      </>}
      <h4 style={{ margin: "12px 0 6px" }}>What agents may do</h4>
      <div className="ed-perms" role="radiogroup" aria-label="Agent permission">
        {PERMISSIONS.map((p) => (
          <button key={p.id} role="radio" aria-checked={project.settings.agentPermission === p.id} aria-pressed={project.settings.agentPermission === p.id} className="ed-perm"
            onClick={() => setSettings({ agentPermission: p.id })}><b>{p.title}</b><span>{p.text}</span></button>
        ))}
      </div>
      <p className="ed-faint">Agents can never change this setting. In Suggest mode, their changes wait in the AI panel for your review. Every call is listed in the Activity drawer.</p>
      {review && <ReviewDialog proposal={review} onClose={() => setReview(null)} onApply={(include) => void apply(review, include)}
        onReject={() => { void editorApi.reject(id, review.id); setReview(null); }} />}
    </Modal>
  );
}
