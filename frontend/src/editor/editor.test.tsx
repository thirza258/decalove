// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import EditorApp from "./EditorApp";
import sample from "./fixtures/sample-project.json";
import type { Project } from "./model";

const PROJECT_ID = "11111111-2222-4333-8444-555555555555";
let server: { revision: number; data: Project };
let saves: Project[];
let applied: { include: number[] | null }[];
const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;
const record = () => ({ id: PROJECT_ID, revision: server.revision, data: clone(server.data), stats: null, issues: [], storage: "mongo", files: "minio", updatedAt: "", updatedBy: "" });

beforeEach(() => {
  const items = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => items.get(key) ?? null, setItem: (key: string, value: string) => { items.set(key, value); },
    removeItem: (key: string) => { items.delete(key); }, clear: () => items.clear(),
  });
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} unobserve() {} });
  server = { revision: 0, data: clone(sample) as unknown as Project };
  saves = [];
  applied = [];
  window.location.hash = `/editor?project=${PROJECT_ID}`;
  vi.stubGlobal("fetch", vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = String(input);
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (url.endsWith("/editor/status")) return json({ storage: "mongo", agent: false, mcp: true, files: "minio", templates: [] });
    if (url.includes("/head")) return json({ revision: server.revision, updatedAt: "", updatedBy: "", pendingProposals: 0 });
    if (url.includes("/proposals") && url.endsWith("/apply")) {
      applied.push(JSON.parse(init.body as string) as { include: number[] | null });
      server.revision++;
      server.data = { ...server.data, scenes: [...server.data.scenes, { ...server.data.scenes[1], id: "library", name: "Library", events: [] }] };
      return json({ ...record(), history: { id: "h1", seq: 1, actor: "Document importer" }, results: [{ index: 0, tool: "scene_create", ok: true, error: "", result: {} }] });
    }
    if (url.includes("/mcp-token")) return json({ token: init.method === "POST" ? "tok_abc123" : null, created_at: null });
    if (url.includes("/proposals")) return json({ proposals: [] });
    if (url.includes("/activity")) return json({ activity: [] });
    if (url.includes("/history")) return json({ history: [] });
    if (url.includes(`/projects/${PROJECT_ID}`) && init.method === "PUT") {
      const body = JSON.parse(init.body as string) as { revision: number; data: Project };
      if (body.revision !== server.revision) return json({ detail: "This project was changed elsewhere." }, 409);
      server = { revision: server.revision + 1, data: body.data };
      saves.push(body.data);
      return json({ id: PROJECT_ID, revision: server.revision, stats: null, issues: [], storage: "mongo", files: "minio", updatedAt: "", updatedBy: "" });
    }
    if (url.includes(`/projects/${PROJECT_ID}`)) return json(record());
    return json({ detail: "not mocked" }, 404);
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers(); });

async function open() {
  render(<EditorApp page="editor" />);
  await screen.findByLabelText("Project title");
}

describe("the game editor", () => {
  it("writes dialogue as fast as typing: Enter starts the other speaker's line, and it autosaves", async () => {
    await open();
    const line = await screen.findByLabelText("Line 3");
    expect((line as HTMLTextAreaElement).value).toBe("Hello!");
    act(() => line.focus());
    fireEvent.keyDown(line, { key: "Enter" });
    const next = await screen.findByLabelText("Line 4");
    await waitFor(() => expect(document.activeElement).toBe(next));
    fireEvent.change(next, { target: { value: "Wait for me!" } });
    await waitFor(() => expect(saves.length).toBeGreaterThan(0), { timeout: 3000 });
    const gate = saves.at(-1)!.scenes.find((s) => s.id === "gate")!;
    expect(gate.events[3]).toMatchObject({ type: "dialogue", text: "Wait for me!" });
    // Backspace on an empty line removes it again.
    fireEvent.change(next, { target: { value: "" } });
    fireEvent.keyDown(next, { key: "Backspace" });
    await waitFor(() => expect(screen.queryByLabelText("Line 4")).toBeNull());
  });

  it("undoes and redoes with the keyboard", async () => {
    await open();
    const title = screen.getByLabelText("Project title") as HTMLInputElement;
    fireEvent.change(title, { target: { value: "Renamed" } });
    expect(title.value).toBe("Renamed");
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    await waitFor(() => expect((screen.getByLabelText("Project title") as HTMLInputElement).value).toBe("Sample"));
    fireEvent.keyDown(window, { key: "z", ctrlKey: true, shiftKey: true });
    await waitFor(() => expect((screen.getByLabelText("Project title") as HTMLInputElement).value).toBe("Renamed"));
  });

  it("turns a pasted conversation into lines and new characters", async () => {
    await open();
    fireEvent.click(screen.getByText("Paste a conversation"));
    fireEvent.change(screen.getByLabelText("Conversation to convert"), { target: { value: "Bob: Hey.\nAlice (happy): Coming?\nThe bell rang." } });
    fireEvent.click(screen.getByRole("button", { name: "Add as dialogue" }));
    await waitFor(() => expect(saves.length).toBeGreaterThan(0), { timeout: 3000 });
    const saved = saves.at(-1)!;
    expect(saved.characters.map((c) => c.name)).toEqual(["Alice", "Bob"]);
    const lines = saved.scenes[0].events.filter((e) => e.type === "dialogue").map((e) => e.type === "dialogue" ? [e.speakerId, e.text] : []);
    expect(lines.slice(-3)).toEqual([["bob", "Hey."], ["alice", "Coming?"], [null, "The bell rang."]]);
  });

  it("previews the story with the visual novel interface and playtest tools", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "▶ Play" }));
    const player = await screen.findByRole("dialog", { name: "Sample" });
    expect(await within(player).findByText("Alice")).toBeTruthy();
    expect(within(player).getByLabelText("Jump to scene")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Enter" });
    fireEvent.keyDown(window, { key: "Enter" });
    const option = await within(player).findByRole("button", { name: /Walk/ });
    fireEvent.click(option);
    expect(await within(player).findByText("The End")).toBeTruthy();
    expect(within(player).getByText(/Ending/, { selector: ".route span" })).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Sample" })).toBeNull());
  });

  it("shows the story map and routes, and explains MCP access", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Story map" }));
    expect(await screen.findByRole("application", { name: "Story map" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Routes" }));
    expect(await screen.findByText("Endings")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /MCP & Knowledge/ }));
    const dialog = await screen.findByRole("dialog", { name: "MCP & Knowledge" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Create MCP address" }));
    const command = await within(dialog).findByText(/claude mcp add --transport http decalove .*\/editor\/mcp\/tok_abc123/);
    expect(command.textContent).not.toContain(PROJECT_ID);
    fireEvent.click(within(dialog).getByRole("radio", { name: /^Edit/ }));
    await waitFor(() => expect(saves.at(-1)?.settings.agentPermission).toBe("edit"), { timeout: 3000 });
  });

  it("reports a conflicting save and can load the latest version", async () => {
    await open();
    server.revision = 7;
    server.data = { ...server.data, meta: { ...server.data.meta, title: "Changed by an agent" } };
    fireEvent.change(screen.getByLabelText("Project title"), { target: { value: "Mine" } });
    expect(await screen.findByText(/changed elsewhere/, {}, { timeout: 3000 })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Load latest" }));
    await waitFor(() => expect((screen.getByLabelText("Project title") as HTMLInputElement).value).toBe("Changed by an agent"));
    expect(applied).toEqual([]);
  });

  it("never drops edits typed while an agent's change is being applied", async () => {
    const base = fetch as unknown as (input: string, init?: RequestInit) => Promise<Response>;
    let release!: () => void;
    const proposal = { id: "p1", status: "pending", actor: "claude-code (MCP)", source: "mcp", instruction: "", summary: "Adds a library",
      steps: [], references: [], warnings: [], created_at: new Date().toISOString(), history_id: null, ops: [{ tool: "scene_create", args: { name: "Library" } }],
      lines: ['+ Create scene "Library"'], results: [{ index: 0, tool: "scene_create", ok: true, error: "", result: {} }], issues: [] };
    vi.stubGlobal("fetch", vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = String(input);
      if (url.includes("/proposals?status=pending")) return new Response(JSON.stringify({ proposals: [proposal] }));
      if (url.endsWith("/proposals/p1")) return new Response(JSON.stringify(proposal));
      if (url.endsWith("/apply")) await new Promise<void>((done) => { release = done; });
      return base(input, init);
    }));
    await open();
    fireEvent.click(screen.getByRole("button", { name: /✦ AI/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Review changes" }));
    fireEvent.click(await screen.findByRole("button", { name: "Apply changes" }));
    await waitFor(() => expect(release).toBeTypeOf("function"));
    fireEvent.change(screen.getByLabelText("Project title"), { target: { value: "Typed meanwhile" } });
    await act(async () => release());
    expect(await screen.findByText(/applied on the server while you were still editing/)).toBeTruthy();
    expect((screen.getByLabelText("Project title") as HTMLInputElement).value).toBe("Typed meanwhile");
  });

  it("uploads assets into the project and uses them in a scene", async () => {
    const base = fetch as unknown as (input: string, init?: RequestInit) => Promise<Response>;
    const asset = { id: "a_" + "b".repeat(20), name: "night_street.png", category: "background", contentType: "image/png", size: 8, tags: [], notes: "" };
    const uploads: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = String(input);
      if (url.includes("/assets?")) { uploads.push(url); return new Response(JSON.stringify({ asset, duplicate: false })); }
      return base(input, init);
    }));
    await open();
    fireEvent.click(screen.getByRole("tab", { name: "Assets" }));
    const file = new File([new Uint8Array([137, 80, 78, 71])], "night_street.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Import assets"), { target: { files: [file] } });
    fireEvent.click(await screen.findByRole("button", { name: /night_street\.png/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Use in/ }));
    await waitFor(() => {
      const saved = saves.at(-1);
      expect(saved?.assets.map((a) => a.id)).toContain(asset.id);
      expect(saved?.scenes[0].events.some((e) => e.type === "background" && e.assetId === asset.id)).toBe(true);
    }, { timeout: 3000 });
    expect(uploads[0]).toContain("category=background");
  });
});
