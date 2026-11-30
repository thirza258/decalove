/**
 * Connected knowledge: the author's own documents, read and indexed in this browser.
 *
 * Contents stay on this device. The project keeps only paths, sizes and fingerprints, so
 * DecaLove can tell when a document changed and what came from it. Excerpts leave the
 * browser only when the author sends a request that needs them, after seeing exactly
 * which files are included.
 */

import type { Excerpt } from "./api";
import { characterLabel, describeEvent, sceneLabel } from "./model";
import type { KnowledgeFile, KnowledgeRole, Project } from "./model";

export interface KnowledgeDoc { sourceId: string; path: string; text: string; hash: string; size: number; modified: string }
export interface Chunk { id: number; sourceId: string; path: string; section: string; text: string; terms: Map<string, number>; length: number }
export interface Hit { chunk: Chunk; score: number }

export const TEXT_EXTENSIONS = ["md", "markdown", "txt", "json", "yaml", "yml", "csv", "dlv"];
const MAX_FILE_BYTES = 2_000_000;
const MAX_FILES = 2000;
const SKIP_DIRECTORIES = new Set(["node_modules", ".git", ".obsidian", "dist", "build", "__pycache__"]);

export function extensionOf(path: string): string {
  return path.toLowerCase().split(".").pop() ?? "";
}

// -- fingerprints ---------------------------------------------------------------------

export async function fingerprint(text: string): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (subtle) {
    try {
      const digest = await subtle.digest("SHA-256", new TextEncoder().encode(text));
      return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("").slice(0, 40);
    } catch { /* fall through to the portable hash */ }
  }
  let hash = 0xcbf29ce484222325n;
  for (const byte of new TextEncoder().encode(text)) hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 0x100000001b3n);
  return hash.toString(16).padStart(16, "0");
}

// -- reading sources -------------------------------------------------------------------

type DirectoryHandle = FileSystemDirectoryHandle & { values(): AsyncIterable<FileSystemHandle> };

export const canPickFolders = () => typeof window !== "undefined" && "showDirectoryPicker" in window;

export async function pickFolder(write = false): Promise<DirectoryHandle> {
  const picker = (window as unknown as { showDirectoryPicker: (o: object) => Promise<DirectoryHandle> }).showDirectoryPicker;
  return picker({ mode: write ? "readwrite" : "read" });
}

export async function ensurePermission(handle: FileSystemHandle, write = false): Promise<boolean> {
  const h = handle as FileSystemHandle & {
    queryPermission?: (o: object) => Promise<string>; requestPermission?: (o: object) => Promise<string>;
  };
  const mode = { mode: write ? "readwrite" : "read" };
  if (!h.queryPermission) return true;
  if (await h.queryPermission(mode) === "granted") return true;
  return (await h.requestPermission?.(mode)) === "granted";
}

async function toDoc(file: File, path: string, sourceId: string): Promise<KnowledgeDoc | null> {
  if (!TEXT_EXTENSIONS.includes(extensionOf(path)) || file.size > MAX_FILE_BYTES) return null;
  const text = await file.text();
  return { sourceId, path, text, hash: await fingerprint(text), size: file.size, modified: new Date(file.lastModified).toISOString() };
}

export async function readFolder(handle: DirectoryHandle, sourceId: string): Promise<KnowledgeDoc[]> {
  const docs: KnowledgeDoc[] = [];
  async function walk(directory: DirectoryHandle, prefix: string): Promise<void> {
    for await (const entry of directory.values()) {
      if (docs.length >= MAX_FILES || entry.name.startsWith(".")) continue;
      if (entry.kind === "directory") {
        if (!SKIP_DIRECTORIES.has(entry.name)) await walk(entry as DirectoryHandle, `${prefix}${entry.name}/`);
      } else {
        const doc = await toDoc(await (entry as FileSystemFileHandle).getFile(), `${prefix}${entry.name}`, sourceId);
        if (doc) docs.push(doc);
      }
    }
  }
  await walk(handle, "");
  return docs.sort((a, b) => a.path.localeCompare(b.path));
}

/** Files from an `<input type=file>`, with folder paths when the browser gives them. */
export async function readFiles(files: Iterable<File>, sourceId: string): Promise<KnowledgeDoc[]> {
  const docs: KnowledgeDoc[] = [];
  for (const file of files) {
    if (docs.length >= MAX_FILES) break;
    const relative = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
    const path = relative.includes("/") ? relative.split("/").slice(1).join("/") : relative;
    if (path.split("/").some((part) => part.startsWith(".") || SKIP_DIRECTORIES.has(part))) continue;
    const doc = await toDoc(file, path, sourceId);
    if (doc) docs.push(doc);
  }
  return docs.sort((a, b) => a.path.localeCompare(b.path));
}

export async function writeFile(handle: DirectoryHandle, path: string, text: string): Promise<void> {
  const parts = path.split("/");
  let directory: FileSystemDirectoryHandle = handle;
  for (const part of parts.slice(0, -1)) directory = await directory.getDirectoryHandle(part, { create: true });
  const file = await directory.getFileHandle(parts.at(-1)!, { create: true });
  const writable = await (file as FileSystemFileHandle & { createWritable: () => Promise<FileSystemWritableFileStream> }).createWritable();
  await writable.write(text);
  await writable.close();
}

// -- understanding documents ---------------------------------------------------------------

export function sections(doc: Pick<KnowledgeDoc, "path" | "text">): { section: string; text: string }[] {
  const extension = extensionOf(doc.path);
  if (extension === "json") {
    try { return [{ section: "", text: JSON.stringify(JSON.parse(doc.text), null, 1) }]; } catch { /* plain text */ }
  }
  if (extension === "csv") {
    const rows = doc.text.split(/\r?\n/).filter(Boolean);
    const header = rows[0] ?? "";
    const out: { section: string; text: string }[] = [];
    for (let i = 1; i < rows.length; i += 25) out.push({ section: `rows ${i}–${Math.min(i + 24, rows.length - 1)}`, text: [header, ...rows.slice(i, i + 25)].join("\n") });
    return out.length ? out : [{ section: "", text: doc.text }];
  }
  const out: { section: string; text: string }[] = [];
  let title = "";
  let buffer: string[] = [];
  const push = () => {
    const text = buffer.join("\n").trim();
    if (text) out.push({ section: title, text });
    buffer = [];
  };
  for (const line of doc.text.split(/\r?\n/)) {
    const heading = /^(#{1,6})\s+(.*)$/.exec(line.trim());
    if (heading) { push(); title = heading[2].trim().slice(0, 200); buffer.push(line); continue; }
    buffer.push(line);
  }
  push();
  return out;
}

const STOP = new Set(("a an the and or but of to in on at for with from by is are was were be been it its this that these those i you he she they we " +
  "his her their our my your as not no so if then than too very can will just do does did have has had into about over after before").split(" "));

export function terms(text: string): string[] {
  return (text.toLowerCase().normalize("NFKD").match(/[\p{L}\p{N}']+/gu) ?? [])
    .map((t) => t.replace(/'s$/, "").replace(/'/g, "")).filter((t) => t.length > 1 && !STOP.has(t));
}

export function chunk(doc: KnowledgeDoc, start = 0): Chunk[] {
  const out: Chunk[] = [];
  for (const { section, text } of sections(doc)) {
    const paragraphs = text.split(/\n\s*\n/);
    let current = "";
    const flush = () => {
      if (!current.trim()) return;
      const words = terms(`${section} ${current} ${doc.path}`);
      const counts = new Map<string, number>();
      for (const word of words) counts.set(word, (counts.get(word) ?? 0) + 1);
      out.push({ id: start + out.length, sourceId: doc.sourceId, path: doc.path, section, text: current.trim(), terms: counts, length: words.length });
      current = "";
    };
    for (const paragraph of paragraphs) {
      if (current && current.length + paragraph.length > 1200) flush();
      current += (current ? "\n\n" : "") + paragraph;
      while (current.length > 2400) {
        const head = current.slice(0, 1200);
        current = current.slice(1200);
        const saved = current;
        current = head;
        flush();
        current = saved;
      }
    }
    flush();
  }
  return out;
}

/** BM25 over chunks: small, dependency-free and good at names, places and quoted words. */
export class KnowledgeIndex {
  docs = new Map<string, KnowledgeDoc>();
  chunks: Chunk[] = [];
  private frequency = new Map<string, number>();

  private key(doc: Pick<KnowledgeDoc, "sourceId" | "path">) { return `${doc.sourceId}\u0000${doc.path}`; }

  setSource(sourceId: string, docs: KnowledgeDoc[]) {
    for (const key of [...this.docs.keys()]) if (key.startsWith(`${sourceId}\u0000`)) this.docs.delete(key);
    for (const doc of docs) this.docs.set(this.key(doc), doc);
    this.rebuild();
  }

  removeSource(sourceId: string) { this.setSource(sourceId, []); }

  get(sourceId: string, path: string) { return this.docs.get(this.key({ sourceId, path })); }

  private rebuild() {
    this.chunks = [];
    for (const doc of this.docs.values()) this.chunks.push(...chunk(doc, this.chunks.length));
    this.frequency = new Map();
    for (const c of this.chunks) for (const term of c.terms.keys()) this.frequency.set(term, (this.frequency.get(term) ?? 0) + 1);
  }

  search(query: string, limit = 8, enabled?: Set<string>): Hit[] {
    const wanted = [...new Set(terms(query))];
    if (!wanted.length || !this.chunks.length) return [];
    const average = this.chunks.reduce((sum, c) => sum + c.length, 0) / this.chunks.length || 1;
    const total = this.chunks.length;
    const hits: Hit[] = [];
    for (const c of this.chunks) {
      if (enabled && !enabled.has(c.sourceId)) continue;
      let score = 0;
      for (const term of wanted) {
        const tf = c.terms.get(term);
        if (!tf) continue;
        const df = this.frequency.get(term) ?? 0;
        const idf = Math.log(1 + (total - df + 0.5) / (df + 0.5));
        score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * c.length / average));
      }
      if (score > 0) hits.push({ chunk: c, score });
    }
    return hits.sort((a, b) => b.score - a.score).slice(0, limit);
  }
}

/** What a document is most likely to be, from where it lives and what it says. */
export function suggestRole(path: string, text: string): KnowledgeRole {
  const lower = path.toLowerCase();
  const checks: [RegExp, KnowledgeRole][] = [
    [/(^|\/)(characters?|cast|people)\//, "character"], [/(^|\/)(story|chapters?|scenes?|scripts?|routes?)\//, "story"],
    [/(^|\/)(world|lore|setting|wiki)\//, "world"], [/(^|\/)(locations?|places?|maps?)\//, "location"],
    [/(^|\/)(assets?|art|audio|sprites?)\//, "assets"], [/chapter|scene|script|episode|act[_ -]?\d/, "story"],
    [/locations?\b|places?\b/, "location"], [/lore|world/, "world"],
  ];
  for (const [pattern, role] of checks) if (pattern.test(lower)) return role;
  if (/^##\s*(personality|appearance|voice|speech|expressions)/im.test(text)) return "character";
  const spoken = (text.match(/^\**[A-Z][\w .'-]{0,30}\**\s*(\([\w -]+\))?\s*:\s+\S/gm) ?? []).length;
  if (spoken >= 3) return "story";
  if (["json", "csv"].includes(extensionOf(path))) return "assets";
  return "world";
}

export interface FileChanges { added: KnowledgeDoc[]; changed: KnowledgeDoc[]; removed: KnowledgeFile[]; unchanged: KnowledgeDoc[] }

/** Compares a fresh scan with what the project last recorded for this source. */
export function compare(previous: KnowledgeFile[], docs: KnowledgeDoc[]): FileChanges {
  const known = new Map(previous.map((f) => [f.path, f]));
  const seen = new Set(docs.map((d) => d.path));
  const result: FileChanges = { added: [], changed: [], removed: previous.filter((f) => !seen.has(f.path)), unchanged: [] };
  for (const doc of docs) {
    const before = known.get(doc.path);
    if (!before) result.added.push(doc);
    else if (before.syncedHash && before.syncedHash !== doc.hash) result.changed.push(doc);
    else result.unchanged.push(doc);
  }
  return result;
}

export function recordFiles(previous: KnowledgeFile[], docs: KnowledgeDoc[]): KnowledgeFile[] {
  const known = new Map(previous.map((f) => [f.path, f]));
  return docs.map((doc) => {
    const before = known.get(doc.path);
    return {
      path: doc.path.slice(0, 400), hash: doc.hash, size: doc.size, modified: doc.modified.slice(0, 40),
      role: before?.role ?? "auto", entityId: before?.entityId ?? null, truth: before?.truth ?? [],
      syncedHash: before?.syncedHash ?? "",
    };
  });
}

/** What in the game came from a document, so a change to it can be explained. */
export function impact(project: Project, sourceId: string, path: string) {
  const from = (s: { sourceId: string; path: string } | null) => !!s && s.path === path && (!s.sourceId || s.sourceId === sourceId);
  const characters = project.characters.filter((c) => from(c.source));
  const scenes = project.scenes.filter((s) => from(s.source));
  const ids = new Set(characters.map((c) => c.id));
  const appearing = project.scenes.filter((s) => !scenes.includes(s) && s.events.some((e) =>
    (e.type === "dialogue" && e.speakerId && ids.has(e.speakerId)) || ((e.type === "show" || e.type === "hide") && e.characterId && ids.has(e.characterId))));
  const lines = [...scenes, ...appearing].reduce((sum, s) => sum + s.events.filter((e) =>
    e.type === "dialogue" && (scenes.includes(s) || (e.speakerId !== null && ids.has(e.speakerId)))).length, 0);
  return { characters, scenes, appearing, lines };
}

/** Selective retrieval: named files whole (up to a budget), then the best-matching passages. */
export function retrieve(index: KnowledgeIndex, instruction: string, enabled: Set<string>, sourceNames: Map<string, string>,
                         budget = 24000): Excerpt[] {
  const picked: Excerpt[] = [];
  let used = 0;
  const lower = instruction.toLowerCase();
  for (const doc of index.docs.values()) {
    if (!enabled.has(doc.sourceId)) continue;
    const name = doc.path.split("/").pop()!.toLowerCase();
    const stem = name.replace(/\.[^.]+$/, "");
    if (lower.includes(name) || (stem.length > 3 && new RegExp(`\\b${stem.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`).test(lower))) {
      const text = doc.text.slice(0, Math.min(8000, budget - used));
      if (text.length < 200 && used) continue;
      picked.push({ source: sourceNames.get(doc.sourceId) ?? "", path: doc.path, section: "", text });
      used += text.length;
    }
  }
  for (const hit of index.search(instruction, 20, enabled)) {
    if (used >= budget) break;
    if (picked.some((p) => p.path === hit.chunk.path && (!p.section || p.section === hit.chunk.section))) continue;
    const text = hit.chunk.text.slice(0, Math.min(4000, budget - used));
    picked.push({ source: sourceNames.get(hit.chunk.sourceId) ?? "", path: hit.chunk.path, section: hit.chunk.section, text });
    used += text.length;
  }
  return picked.slice(0, 40);
}

// -- persistence on this device (best effort) ---------------------------------------------

const DB = "decalove-editor";
function open(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const request = indexedDB.open(DB, 1);
      request.onupgradeneeded = () => {
        request.result.createObjectStore("docs");
        request.result.createObjectStore("handles");
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    } catch { resolve(null); }
  });
}

async function transact<T>(store: "docs" | "handles", mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T>): Promise<T | null> {
  const db = await open();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const request = work(db.transaction(store, mode).objectStore(store));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    } catch { resolve(null); }
  });
}

export const saveDocs = (projectId: string, sourceId: string, docs: KnowledgeDoc[]) =>
  transact("docs", "readwrite", (s) => s.put(docs, `${projectId}:${sourceId}`));
export const loadDocs = async (projectId: string, sourceId: string) =>
  (await transact<KnowledgeDoc[]>("docs", "readonly", (s) => s.get(`${projectId}:${sourceId}`))) ?? [];
export const saveHandle = (projectId: string, sourceId: string, handle: FileSystemHandle) =>
  transact("handles", "readwrite", (s) => s.put(handle, `${projectId}:${sourceId}`));
export const loadHandle = (projectId: string, sourceId: string) =>
  transact<DirectoryHandle>("handles", "readonly", (s) => s.get(`${projectId}:${sourceId}`));
export const forgetSource = async (projectId: string, sourceId: string) => {
  await transact("docs", "readwrite", (s) => s.delete(`${projectId}:${sourceId}`));
  await transact("handles", "readwrite", (s) => s.delete(`${projectId}:${sourceId}`));
};

// -- game -> documents (PRD §70) -------------------------------------------------------------

export function projectDocs(project: Project, script = ""): Record<string, string> {
  const variable = (id: string | null) => project.variables.find((v) => v.id === id)?.name ?? id ?? "?";
  const chaptersList = [...new Set(project.scenes.map((s) => s.chapter || "No chapter"))];
  const endings = project.scenes.flatMap((s) => s.events.filter((e) => e.type === "ending").map((e) => ({ scene: s, e })));
  const lineCount = (id: string) => project.scenes.reduce((n, s) => n + s.events.filter((e) => e.type === "dialogue" && e.speakerId === id).length, 0);
  const docs: Record<string, string> = {
    "README.md": [`# ${project.meta.title}`, "", project.meta.description, "", `Version ${project.meta.version}${project.meta.author ? ` · by ${project.meta.author}` : ""}.`,
      "", "## Chapters", ...chaptersList.map((c) => `- ${c}: ${project.scenes.filter((s) => (s.chapter || "No chapter") === c).map((s) => sceneLabel(s)).join(", ")}`),
      "", "## Endings", ...endings.map(({ scene, e }) => `- ${e.type === "ending" ? `${e.title} (${e.kind})` : ""} — in “${sceneLabel(scene)}”`),
      "", "_Generated by the DecaLove Game Editor._", ""].join("\n"),
    "characters.md": ["# Characters", "", ...project.characters.flatMap((c) => [`## ${characterLabel(c)}`, "",
      c.description, c.personality ? `\n**Personality.** ${c.personality}` : "", c.voiceStyle ? `\n**Voice.** ${c.voiceStyle}` : "",
      `\nExpressions: ${c.expressions.map((e) => `${e.name}${e.assetId ? "" : " (no sprite yet)"}`).join(", ") || "none"}. Lines: ${lineCount(c.id)}.`, ""])].join("\n"),
    "scenes.md": ["# Scenes", "", ...project.scenes.flatMap((s) => {
      const lines = s.events.filter((e) => e.type === "dialogue").slice(0, 3).map((e) => `> ${describeEvent(project, e)}`);
      return [`## ${sceneLabel(s)}${s.chapter ? ` · ${s.chapter}` : ""}`, "", `${s.events.length} events.`, ...lines, ""];
    })].join("\n"),
    "routes.md": ["# Routes", "", ...project.scenes.flatMap((s) => {
      const out: string[] = [];
      for (const e of s.events) {
        if (e.type === "choice") for (const o of e.options) out.push(`- “${o.text}” → ${sceneLabel(project.scenes.find((x) => x.id === o.target))}`);
        if (e.type === "condition") out.push(`- if ${e.conditions.map((c) => `${variable(c.variableId)} ${c.op} ${String(c.value)}`).join(" and ") || "always"} → ${sceneLabel(project.scenes.find((x) => x.id === e.thenTarget))}, else → ${sceneLabel(project.scenes.find((x) => x.id === e.elseTarget))}`);
        if (e.type === "jump" || e.type === "call") out.push(`- ${e.type} → ${sceneLabel(project.scenes.find((x) => x.id === e.target))}`);
      }
      if (s.next) out.push(`- then → ${sceneLabel(project.scenes.find((x) => x.id === s.next))}`);
      return out.length ? [`## ${sceneLabel(s)}`, ...out, ""] : [];
    })].join("\n"),
    "variables.md": ["# Variables", "", "| Name | Type | Starts at | Description |", "| --- | --- | --- | --- |",
      ...project.variables.map((v) => `| ${v.name} | ${v.type}${v.type === "enum" ? ` (${v.options.join(", ")})` : ""} | ${String(v.initial)} | ${v.description} |`), ""].join("\n"),
    "assets.md": ["# Asset manifest", "", "| Name | Category | Type | Size |", "| --- | --- | --- | --- |",
      ...project.assets.map((a) => `| ${a.name} | ${a.category} | ${a.contentType} | ${Math.round(a.size / 1024)} KB |`), ""].join("\n"),
  };
  if (script) docs["story.dlv"] = script;
  return docs;
}
