/**
 * DecaLove AI: ask for changes in plain words, review exactly what would change, apply.
 *
 * Nothing significant is applied without review. Every applied change is recorded and
 * can be undone or reverted, and the plans other agents make over MCP arrive here too.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { EditorError, editorApi } from "./api";
import type { AgentResult, Diff, EditorStatus, Excerpt, HistoryEntry, Proposal } from "./api";
import { projectDocs } from "./knowledge";
import { useKnowledge } from "./knowledgeContext";
import type { Issue, Project } from "./model";
import { useProject } from "./projectContext";
import { MapCanvas } from "./StoryMap";
import { Modal } from "./ui";
import { download, relativeTime } from "./util";
import { useWorkspace } from "./workspaceContext";

interface Entry {
  id: string;
  role: "you" | "ai" | "system";
  text: string;
  result?: AgentResult;
  error?: string;
  retry?: () => void;
  applied?: HistoryEntry;
  list?: { label: string; go?: () => void }[];
}

export function AgentPanel({ prompt }: { prompt?: string }) {
  const { project, id, flush, adopt, currentRevision, head, issues, update } = useProject();
  const knowledge = useKnowledge();
  const ui = useWorkspace();
  const [status, setStatus] = useState<EditorStatus | null>(null);
  const [tab, setTab] = useState<"assistant" | "changes">("assistant");
  const [mode, setMode] = useState<"plan" | "analyze">("plan");
  const [instruction, setInstruction] = useState(prompt ?? "");
  const [thread, setThread] = useState<Entry[]>([]);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<Proposal[]>([]);
  const [review, setReview] = useState<Proposal | null>(null);
  const [removed, setRemoved] = useState<Set<string>>(new Set());
  const [consent, setConsent] = useState<{ excerpts: Excerpt[]; run: () => void } | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => { if (prompt) setInstruction(prompt); }, [prompt]);
  useEffect(() => {
    const controller = new AbortController();
    editorApi.status(controller.signal).then(setStatus).catch(() => undefined);
    return () => controller.abort();
  }, []);
  const refreshPending = useMemo(() => () => {
    editorApi.proposals(id).then((r) => setPending(r.proposals)).catch(() => undefined);
  }, [id]);
  useEffect(() => { refreshPending(); }, [refreshPending, head?.pendingProposals]);

  const excerpts = useMemo(() => instruction.trim().length > 3 ? knowledge.excerpts(instruction).filter((e) => !removed.has(`${e.path}|${e.section}`)) : [],
    // knowledge.version re-runs retrieval when documents are (re)indexed
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [instruction, removed, knowledge.version]);
  const local = project.settings.contextSource === "local";
  const push = (entry: Omit<Entry, "id">) => setThread((t) => [...t, { ...entry, id: crypto.randomUUID() }]);

  async function send(text: string, kind: "plan" | "analyze", chosen: Excerpt[]) {
    setBusy(true);
    const scene = ui.sceneId;
    const event = ui.selection.kind === "event" ? ui.selection.id : null;
    const run = async () => {
      abort.current = new AbortController();
      try {
        if (!(await flush())) throw new EditorError("Save the project first, so DecaLove AI reads what you see.", 0);
        const result = await editorApi.agent(id, { instruction: text, mode: kind, excerpts: chosen, scene_id: scene, event_id: event }, abort.current.signal);
        push({ role: "ai", text: result.kind === "proposal" ? result.proposal.summary : result.summary, result });
        if (result.kind === "proposal") refreshPending();
      } catch (failure) {
        if (abort.current?.signal.aborted) { push({ role: "system", text: "Request cancelled." }); return; }
        push({ role: "ai", text: "", error: failure instanceof Error ? failure.message : "DecaLove AI could not finish.", retry: () => void send(text, kind, chosen) });
      } finally { setBusy(false); abort.current = null; }
    };
    await run();
  }

  function submit() {
    const text = instruction.trim();
    if (!text || busy) return;
    push({ role: "you", text: `${mode === "analyze" ? "Review: " : ""}${text}` });
    setInstruction("");
    const chosen = local ? [] : excerpts;
    if (local && excerpts.length) push({ role: "system", text: `Your documents stay on this device (Local context). ${excerpts.length} relevant excerpts were not sent — switch to Cloud AI in MCP & Knowledge to include them.` });
    if (chosen.length) {
      setConsent({ excerpts: chosen, run: () => void send(text, mode, chosen) });
      return;
    }
    void send(text, mode, chosen);
  }

  async function apply(proposal: Proposal, include: number[] | null) {
    try {
      if (!(await flush())) throw new Error("Save the project first.");
      const record = await editorApi.apply(id, proposal.id, currentRevision(), include);
      adopt(record, `Applied ${record.results.filter((r) => r.ok).length} changes from ${proposal.actor}.`);
      if (["import", "sync"].includes(proposal.source)) knowledge.markSynced(proposal.references);
      setThread((t) => t.map((e) => (e.result?.kind === "proposal" && e.result.proposal.id === proposal.id ? { ...e, applied: record.history } : e)));
      setReview(null);
      refreshPending();
      const errors = record.issues.filter((i) => i.severity === "error").length;
      ui.toast(errors ? `Applied. ${errors} problems to look at in Project Health.` : "Applied. Validation found no errors.");
    } catch (failure) {
      if (failure instanceof EditorError && failure.status === 409) {
        ui.toast("The project changed since this was planned. Here is the plan checked against the latest version.");
        setReview(await editorApi.proposal(id, proposal.id));
      } else ui.toast(failure instanceof Error ? failure.message : "Could not apply.");
    }
  }

  async function reject(proposal: Proposal) {
    await editorApi.reject(id, proposal.id).catch(() => undefined);
    setReview(null);
    refreshPending();
  }

  async function undo(entry: HistoryEntry, latestOnly: boolean, force = false) {
    try {
      if (!(await flush())) throw new Error("Save the project first.");
      const record = await editorApi.revert(id, entry.id, currentRevision(), force, latestOnly);
      adopt(record, `Reverted change #${entry.seq}.`);
    } catch (failure) {
      if (failure instanceof EditorError && failure.status === 409 && !force && !latestOnly
          && window.confirm(`${failure.message}\n\nRevert anyway and discard those later edits?`)) {
        await undo(entry, false, true);
        return;
      }
      ui.toast(failure instanceof Error ? failure.message : "Could not revert.");
    }
  }

  function quick(action: "unused" | "broken" | "rename" | "docs" | "check" | "convert") {
    if (action === "unused") {
      const unused = issues.filter((i) => i.code === "unused-asset");
      push({ role: "system", text: unused.length ? `${unused.length} assets are not used anywhere:` : "Every asset is used.",
        list: unused.map((i) => ({ label: i.message, go: () => i.assetId && ui.select({ kind: "asset", id: i.assetId }) })) });
    } else if (action === "broken") {
      const broken = issues.filter((i) => ["broken-target", "missing-asset", "missing-character", "unknown-variable", "start-missing"].includes(i.code));
      push({ role: "system", text: broken.length ? `${broken.length} broken references:` : "No broken references.",
        list: broken.map((i) => ({ label: i.message, go: () => i.sceneId && ui.openScene(i.sceneId, i.eventId) })) });
    } else if (action === "rename") {
      const who = window.prompt(`Rename which character? (${project.characters.map((c) => c.name).join(", ")})`);
      const character = project.characters.find((c) => c.name.toLowerCase() === who?.trim().toLowerCase());
      if (!character) { if (who) ui.toast("No character by that name."); return; }
      const name = window.prompt(`New name for ${character.name}`, character.name);
      if (!name?.trim()) return;
      update((p) => ({ ...p, characters: p.characters.map((c) => (c.id === character.id ? { ...c, name: name.trim(), displayName: c.displayName ? name.trim() : "" } : c)) }));
      push({ role: "system", text: `Renamed ${character.name} to ${name.trim()} everywhere (lines refer to characters by id, so every scene follows). Undo with ⌘Z.` });
    } else if (action === "docs") {
      void (async () => {
        const script = await editorApi.tool<{ script: string }>(id, "project_get_script").then((r) => r.script).catch(() => "");
        const files = projectDocs(project, script);
        try {
          const where = await knowledge.writeDocs(files);
          push({ role: "system", text: `Wrote ${Object.keys(files).length} documents to ${where}.` });
        } catch {
          download(`${project.meta.title || "project"}-docs.md`, Object.entries(files).map(([name, text]) => `<!-- ${name} -->\n${text}`).join("\n\n"));
          push({ role: "system", text: "Downloaded the documentation. Connect a folder with write access to save it there instead." });
        }
      })();
    } else if (action === "check") {
      setMode("analyze");
      setInstruction("Check whether the game still matches my story documents, and find plot holes or inconsistent characters.");
    } else if (action === "convert") {
      const doc = [...knowledge.index.docs.values()].find((d) => /story|chapter|scene/i.test(d.path)) ?? [...knowledge.index.docs.values()][0];
      setMode("plan");
      setInstruction(doc ? `Turn ${doc.path.split("/").pop()} into a playable visual novel: scenes, dialogue, characters and choices.` : "Turn my story document into a playable visual novel.");
    }
  }
  return (
    <div className="ed-agent">
      <div className="ed-tabs" role="tablist" aria-label="AI panel">
        <button role="tab" aria-selected={tab === "assistant"} onClick={() => setTab("assistant")}>Assistant</button>
        <button role="tab" aria-selected={tab === "changes"} onClick={() => setTab("changes")}>Change history</button>
      </div>
      {tab === "changes" ? <History onUndo={undo} /> : (
        <>
          <div className="ed-agent-status">
            {status === null ? <span className="ed-faint">Checking DecaLove AI…</span>
              : status.agent ? <span className="ed-badge">AI ready</span> : <span className="ed-badge warning">No AI model on this server</span>}
            <span className="ed-faint">{status && !status.agent ? "Quick actions and the document importer still work." : "Plans are reviewed before anything changes."}</span>
          </div>
          {pending.filter((p) => !thread.some((e) => e.result?.kind === "proposal" && e.result.proposal.id === p.id)).map((proposal) => (
            <div className="ed-msg" key={proposal.id}>
              <header>{proposal.actor} · {relativeTime(proposal.created_at)}</header>
              <p>{proposal.summary}</p>
              <div className="ed-row">
                <button className="ed-button small primary" onClick={() => void editorApi.proposal(id, proposal.id).then(setReview)}>Review changes</button>
                <button className="ed-button small" onClick={() => void reject(proposal)}>Decline</button>
              </div>
            </div>
          ))}
          <div className="ed-thread" aria-live="polite">
            {!thread.length && <p className="ed-muted">Ask for a change in your own words — “Add a rainy-night scene after the rooftop conversation”, “Make Alice sad whenever affection is below 3”, or “Create a bad ending if the player never talks to Alice”.</p>}
            {thread.map((entry) => <Message key={entry.id} entry={entry} onReview={setReview} onApply={(p) => void apply(p, null)} onReject={(p) => void reject(p)}
              onUndo={(h) => void undo(h, true)} project={project} />)}
            {busy && <div className="ed-msg"><header>DecaLove AI</header><p>Reading the project{excerpts.length && !local ? " and your documents" : ""}, then planning…</p>
              <button className="ed-button small" onClick={() => abort.current?.abort()}>Cancel</button></div>}
          </div>
          <div className="ed-composer">
            <div className="ed-tabs" role="group" aria-label="Mode">
              <button aria-pressed={mode === "plan"} onClick={() => setMode("plan")}>Plan changes</button>
              <button aria-pressed={mode === "analyze"} onClick={() => setMode("analyze")}>Review story</button>
            </div>
            <textarea aria-label="Ask DecaLove AI" value={instruction} maxLength={4000} placeholder={mode === "plan" ? "What should change?" : "What should I check?"}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); submit(); } }} />
            {excerpts.length > 0 && (
              <div>
                <span className="ed-faint">{local ? "Relevant documents (kept on this device):" : "Context to send:"}</span>
                <div className="ed-refs">{excerpts.map((e) => (
                  <span className="ed-chip" key={`${e.path}|${e.section}`} title={e.text.slice(0, 300)}>📄 {e.path.split("/").pop()}{e.section ? ` › ${e.section}` : ""}
                    <button aria-label={`Leave out ${e.path}`} onClick={() => setRemoved(new Set([...removed, `${e.path}|${e.section}`]))}>✕</button></span>
                ))}</div>
              </div>
            )}
            <div className="ed-row">
              <button className="ed-button primary" disabled={busy || !instruction.trim() || status?.agent === false} onClick={submit}>{mode === "plan" ? "Plan" : "Review"} <span className="ed-kbd">⌘↵</span></button>
              <span className="ed-faint">{status?.agent === false ? "Add an OpenRouter key on the server to enable." : ""}</span>
            </div>
            <div className="ed-quick" aria-label="Quick actions">
              <button className="ed-button small" onClick={() => ui.openDialog("knowledge")}>Import a document…</button>
              <button className="ed-button small" onClick={() => quick("convert")}>Document → VN (AI)</button>
              <button className="ed-button small" onClick={() => quick("check")}>Check story vs documents</button>
              <button className="ed-button small" onClick={() => quick("broken")}>Find broken references</button>
              <button className="ed-button small" onClick={() => quick("unused")}>Find unused assets</button>
              <button className="ed-button small" onClick={() => quick("rename")}>Rename a character…</button>
              <button className="ed-button small" onClick={() => quick("docs")}>Generate documentation</button>
            </div>
          </div>
        </>
      )}
      {review && <ReviewDialog proposal={review} onClose={() => setReview(null)} onApply={(include) => void apply(review, include)} onReject={() => void reject(review)} />}
      {consent && (
        <Modal title="Send document excerpts to the AI model?" onClose={() => { setConsent(null); setBusy(false); }} actions={<>
          <button className="ed-button" onClick={() => { setConsent(null); setBusy(false); push({ role: "system", text: "Cancelled. Nothing was sent." }); }}>Cancel</button>
          <button className="ed-button primary" onClick={() => { const run = consent.run; setConsent(null); run(); }}>Continue</button></>}>
          <p>This request will send excerpts from:</p>
          <ul>{[...new Set(consent.excerpts.map((e) => e.path))].map((path) => <li key={path}>✓ {path}</li>)}</ul>
          <p className="ed-muted">to the cloud model configured on the DecaLove server (OpenRouter). Only these excerpts are sent, not the whole folder. Remove any you don't want with ✕ before sending.</p>
        </Modal>
      )}
    </div>
  );
}

function Message({ entry, project, onReview, onApply, onReject, onUndo }: {
  entry: Entry; project: Project; onReview: (p: Proposal) => void; onApply: (p: Proposal) => void; onReject: (p: Proposal) => void;
  onUndo: (h: HistoryEntry) => void;
}) {
  if (entry.role === "you") return <div className="ed-msg you"><header>You</header><p>{entry.text}</p></div>;
  if (entry.role === "system") {
    return (
      <div className="ed-msg"><header>DecaLove</header><p>{entry.text}</p>
        {entry.list && <ul>{entry.list.map((item, i) => <li key={i}>{item.go ? <button className="ed-link" onClick={item.go}>{item.label}</button> : item.label}</li>)}</ul>}
      </div>
    );
  }
  if (entry.error) {
    return <div className="ed-msg"><header>DecaLove AI</header><p className="ed-badge error">{entry.error}</p>
      {entry.retry && <button className="ed-button small" onClick={entry.retry}>Retry the same request ↻</button>}</div>;
  }
  const result = entry.result!;
  if (result.kind === "analysis") {
    return (
      <div className="ed-msg"><header>DecaLove AI · {result.provider}</header><p>{result.summary}</p>
        <ul>{result.findings.map((f, i) => <li key={i}><span className={`ed-badge ${f.severity === "info" ? "" : f.severity}`}>{f.severity === "info" ? "✓" : "⚠"}</span> {f.message}</li>)}</ul>
      </div>
    );
  }
  if (result.kind === "message") {
    return <div className="ed-msg"><header>DecaLove AI</header><p>{result.summary}</p>
      {result.warnings.length > 0 && <ul>{result.warnings.map((w, i) => <li key={i}>⚠ {w}</li>)}</ul>}</div>;
  }
  const proposal = result.proposal;
  return (
    <div className="ed-msg">
      <header>DecaLove AI · {result.provider}</header>
      <p>{proposal.summary}</p>
      {proposal.steps.length > 0 && <ul>{proposal.steps.map((s, i) => <li key={i}>{s}</li>)}</ul>}
      {proposal.lines && <div className="ed-plan-lines">{proposal.lines.join("\n")}</div>}
      {proposal.references.length > 0 && <div className="ed-refs">{proposal.references.map((r) => <span key={r} className="ed-chip">✓ {r}</span>)}</div>}
      {proposal.warnings.length > 0 && <ul>{proposal.warnings.map((w, i) => <li key={i} className="ed-faint">⚠ {w}</li>)}</ul>}
      {entry.applied ? (
        <div className="ed-row"><span className="ed-badge">Applied as change #{entry.applied.seq}</span><button className="ed-button small" onClick={() => onUndo(entry.applied!)}>Undo</button></div>
      ) : (
        <div className="ed-row">
          <button className="ed-button small" onClick={() => onReview(proposal)}>Review changes</button>
          <button className="ed-button small primary" onClick={() => onApply(proposal)}>Apply</button>
          <button className="ed-button small" onClick={() => onReject(proposal)}>Discard</button>
          <span className="ed-faint">{project.scenes.length} scenes now</span>
        </div>
      )}
    </div>
  );
}

export function DiffView({ diff }: { diff: Diff }) {
  const nothing = !diff.scenes.length && !diff.characters.length && !diff.variables.length && !diff.assets.length && !diff.templates.length && !diff.settings.length;
  if (nothing) return <p className="ed-muted">No differences.</p>;
  const mark = { added: "+", removed: "−", modified: "~" } as const;
  return (
    <>
      {diff.scenes.map((scene) => (
        <section className="ed-diff-scene" key={scene.id}>
          <header><span className={`ed-badge ${scene.change === "removed" ? "error" : scene.change === "modified" ? "warning" : ""}`}>{scene.change}</span> {scene.name}</header>
          {scene.fields?.map((f) => <div className="ed-diff-event modified" key={f.field}><span>~</span><span><b>{f.field}</b>: <del>{String(f.before ?? "—")}</del><ins>{String(f.after ?? "—")}</ins></span></div>)}
          {scene.events.map((event) => (
            <div key={event.id} className={`ed-diff-event ${event.change}`}>
              <span>{mark[event.change]}</span>
              <span>{event.change === "modified" ? <><del>{event.before}</del><ins>{event.after}</ins></> : event.after ?? event.before}</span>
            </div>
          ))}
        </section>
      ))}
      {(["characters", "variables", "assets", "templates"] as const).map((kind) => diff[kind].length > 0 && (
        <section className="ed-diff-scene" key={kind}>
          <header>{kind[0].toUpperCase() + kind.slice(1)}</header>
          {diff[kind].map((item) => (
            <div key={item.id} className={`ed-diff-event ${item.change}`}><span>{mark[item.change as keyof typeof mark] ?? "~"}</span>
              <span><b>{item.name}</b>{"fields" in item && item.fields?.length ? ` — ${item.fields.map((f) => f.field).join(", ")}` : ""}</span></div>
          ))}
        </section>
      ))}
      {diff.settings.length > 0 && <section className="ed-diff-scene"><header>Project</header>
        {diff.settings.map((f) => <div className="ed-diff-event modified" key={f.field}><span>~</span><span><b>{f.field}</b>: <del>{String(f.before ?? "—")}</del><ins>{String(f.after ?? "—")}</ins></span></div>)}
      </section>}
    </>
  );
}

function validationLines(issues: Issue[]): { ok: boolean; text: string }[] {
  const count = (codes: string[]) => issues.filter((i) => codes.includes(i.code)).length;
  const needed = count(["asset-needed"]);
  return [
    { ok: !count(["broken-target", "target-unset"]), text: count(["broken-target", "target-unset"]) ? `${count(["broken-target", "target-unset"])} broken or unfinished connections` : "All scenes connected" },
    { ok: !count(["missing-character", "character-unset"]), text: count(["missing-character", "character-unset"]) ? "Some events have no valid character" : "No missing characters" },
    { ok: !count(["missing-asset"]), text: count(["missing-asset"]) ? `${count(["missing-asset"])} missing assets` : "No missing assets" },
    ...(needed ? [{ ok: false, text: `${needed} picture or audio slots need a file` }] : []),
    { ok: !count(["unknown-variable", "type-mismatch"]), text: count(["unknown-variable", "type-mismatch"]) ? "Variable problems" : "Variables consistent" },
  ];
}

export function ReviewDialog({ proposal, onClose, onApply, onReject }: {
  proposal: Proposal; onClose: () => void; onApply: (include: number[] | null) => void; onReject: () => void;
}) {
  const { project } = useProject();
  const [tab, setTab] = useState<"summary" | "graph" | "changes" | "operations" | "validation">("summary");
  const [include, setInclude] = useState<Set<number>>(() => new Set(proposal.ops.map((_, i) => i)));
  const added = new Set((proposal.diff?.scenes ?? []).filter((s) => s.change !== "removed").map((s) => s.id));
  const results = proposal.results ?? [];
  return (
    <Modal wide title={`Review: ${proposal.actor}`} onClose={onClose} actions={<>
      <button className="ed-button" onClick={onReject}>Discard</button>
      <button className="ed-button" onClick={onClose}>Close</button>
      <button className="ed-button primary" disabled={!include.size} onClick={() => onApply(include.size === proposal.ops.length ? null : [...include].sort((a, b) => a - b))}>
        Apply {include.size === proposal.ops.length ? "changes" : `${include.size} of ${proposal.ops.length}`}</button></>}>
      <div className="ed-tabs ed-review-tabs" role="tablist">
        {([["summary", "Summary"], ["graph", "Story graph"], ["changes", "Scenes & content"], ["operations", `Operations (${proposal.ops.length})`], ["validation", "Validation"]] as const)
          .map(([key, label]) => <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab === "summary" && <>
        <p><b>{proposal.summary}</b></p>
        {proposal.instruction && <p className="ed-muted">Request: “{proposal.instruction}”</p>}
        {proposal.steps.length > 0 && <ol>{proposal.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
        <h4>Planned changes</h4>
        <div className="ed-plan-lines">{(proposal.lines ?? []).join("\n") || "—"}</div>
        {proposal.references.length > 0 && <><h4>References</h4><div className="ed-refs">{proposal.references.map((r) => <span className="ed-chip" key={r}>✓ {r}</span>)}</div></>}
        {proposal.warnings.length > 0 && <><h4>Notes</h4><ul>{proposal.warnings.map((w, i) => <li key={i}>⚠ {w}</li>)}</ul></>}
        {results.some((r) => !r.ok) && <p className="ed-badge warning">{results.filter((r) => !r.ok).length} operations cannot be applied and will be skipped.</p>}
      </>}
      {tab === "graph" && proposal.after && (
        <div className="ed-graph-pair">
          <div><h4>Before</h4><div className="ed-map"><MapCanvas project={project} readOnly /></div></div>
          <div><h4>After <span className="ed-faint">(new and changed scenes marked)</span></h4><div className="ed-map"><MapCanvas project={proposal.after} readOnly highlight={added} /></div></div>
        </div>
      )}
      {tab === "changes" && (proposal.diff ? <DiffView diff={proposal.diff} /> : <p className="ed-muted">This change was already applied or declined.</p>)}
      {tab === "operations" && (
        <div className="ed-ops">
          <p className="ed-muted">Untick operations to leave them out (“edit plan”). Each is one DecaLove tool call.</p>
          {proposal.ops.map((op, index) => {
            const result = results.find((r) => r.index === index);
            return (
              <label key={index} className={`ed-op${result && !result.ok ? " failed" : ""}`}>
                <input type="checkbox" checked={include.has(index)} onChange={(e) => {
                  const next = new Set(include);
                  if (e.target.checked) next.add(index); else next.delete(index);
                  setInclude(next);
                }} />
                <span><b>{op.tool}</b> {result && !result.ok && <span>— {result.error}</span>}<br /><code>{JSON.stringify(op.args).slice(0, 220)}</code></span>
              </label>
            );
          })}
        </div>
      )}
      {tab === "validation" && (
        <>
          <ul className="ed-build-steps">{validationLines(proposal.issues ?? []).map((line, i) => <li key={i}>{line.ok ? "✓" : "⚠"} {line.text}</li>)}</ul>
          {(proposal.issues ?? []).filter((i) => i.severity === "error").slice(0, 20).map((i, n) => <p key={n} className="ed-badge error" style={{ display: "block", marginBottom: 4 }}>{i.message}</p>)}
        </>
      )}
    </Modal>
  );
}

function History({ onUndo }: { onUndo: (entry: HistoryEntry, latestOnly: boolean) => Promise<void> }) {
  const { id, revision } = useProject();
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null);
  const [detail, setDetail] = useState<(HistoryEntry & { diff: Diff }) | null>(null);
  useEffect(() => { editorApi.history(id).then((r) => setEntries(r.history)).catch(() => setEntries([])); }, [id, revision]);
  if (entries === null) return <p className="ed-muted">Loading…</p>;
  if (!entries.length) return <p className="ed-muted">Changes made by DecaLove AI, the document importer and MCP agents are listed here, with who made them and why.</p>;
  const latest = entries.find((e) => !e.reverted && e.source !== "revert");
  return (
    <div>
      {entries.map((entry) => (
        <div key={entry.id} className={`ed-history-item${entry.reverted ? " reverted" : ""}`}>
          <div className="ed-row"><b>#{entry.seq}</b><span>{entry.actor}</span><span className="ed-spacer" /><span className="ed-faint">{relativeTime(entry.created_at)}</span></div>
          <p style={{ margin: "4px 0" }}>{entry.summary}</p>
          {entry.lines.length > 0 && <div className="ed-plan-lines">{entry.lines.slice(0, 6).join("\n")}</div>}
          {entry.references.length > 0 && <p className="ed-faint">Source: {entry.references.join(", ")}</p>}
          <div className="ed-row">
            <button className="ed-button small" onClick={() => void editorApi.historyEntry(id, entry.id).then(setDetail)}>View diff</button>
            {!entry.reverted && entry.source !== "revert" && <>
              <button className="ed-button small" disabled={entry !== latest} title={entry !== latest ? "Undo works on the latest change" : undefined} onClick={() => void onUndo(entry, true)}>Undo</button>
              <button className="ed-button small" onClick={() => void onUndo(entry, false)}>Revert</button>
            </>}
            {entry.reverted && <span className="ed-badge">reverted</span>}
          </div>
        </div>
      ))}
      {detail && <Modal wide title={`Change #${detail.seq} · ${detail.actor}`} onClose={() => setDetail(null)}><DiffView diff={detail.diff} /></Modal>}
    </div>
  );
}
