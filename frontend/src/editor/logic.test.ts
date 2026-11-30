import { describe, expect, it } from "vitest";
import sample from "./fixtures/sample-project.json";
import { autoLayout, edges, ports, reachable } from "./graph";
import { KnowledgeIndex, chunk, compare, fingerprint, impact, projectDocs, recordFiles, retrieve, suggestRole } from "./knowledge";
import type { KnowledgeDoc } from "./knowledge";
import { EVENT_ORDER, cloneEvents, describeEvent, isProject, makeCharacter, makeEvent, makeOption, makeScene, makeTemplate, makeVariable, slugify } from "./model";
import type { Project, StoryEvent } from "./model";
import { advance, choose, evaluate, skip, stageAt, start } from "./runtime";

const project = sample as unknown as Project;
const clone = <T,>(value: T): T => structuredClone(value);
const keys = (value: object) => Object.keys(value).sort();

describe("the schema mirror", () => {
  it("builds every event kind with exactly the fields the server schema dumps", () => {
    const samples = new Map(project.scenes.flatMap((s) => s.events).map((e) => [e.type, e]));
    expect(new Set(EVENT_ORDER)).toEqual(new Set(samples.keys()));
    for (const type of EVENT_ORDER) {
      expect(keys(makeEvent(type, project)), type).toEqual(keys(samples.get(type)!));
    }
    const choice = samples.get("choice") as Extract<StoryEvent, { type: "choice" }>;
    expect(keys(makeOption("x"))).toEqual(keys(choice.options[0]));
    expect(keys(makeScene(project))).toEqual(keys(project.scenes[0]));
    expect(keys(makeCharacter(project))).toEqual(keys(project.characters[0]));
    expect(keys(makeVariable(project))).toEqual(keys(project.variables[0]));
    expect(keys(makeTemplate(project, "T", []))).toEqual(keys(project.templates[0]));
    expect(isProject(project)).toBe(true);
  });

  it("gives copies fresh ids and slugs readable ones", () => {
    const copies = cloneEvents(project.scenes[0].events, project);
    const ids = new Set(project.scenes.flatMap((s) => s.events.map((e) => e.id)));
    expect(copies.every((e) => !ids.has(e.id))).toBe(true);
    expect(slugify("Café Night!", "scene")).toBe("cafe_night");
    expect(slugify("2nd act", "scene")).toBe("scene_2nd_act");
    expect(makeScene(project, "School Gate").id).toBe("school_gate");
    expect(makeScene({ ...project, scenes: [...project.scenes, makeScene(project, "School Gate")] }, "School Gate").id).toBe("school_gate_2");
  });

  it("describes events the way an author reads them", () => {
    const lines = project.scenes[0].events.map((e) => describeEvent(project, e));
    expect(lines).toContain("Alice: Hello!");
    expect(lines.some((l) => l.startsWith("If affection > 2 → Ending"))).toBe(true);
  });
});

describe("the runtime", () => {
  it("plays lines, offers choices that meet their requirements and applies effects", () => {
    let state = start(project);
    expect(state.frame).toMatchObject({ kind: "line" });
    expect(state.stage.background).toBe(project.assets[0].id);
    expect(state.stage.characters[0]).toMatchObject({ id: "alice", expression: "happy", x: 0.28 });
    state = advance(project, state);
    expect(state.frame?.kind).toBe("choice");
    if (state.frame?.kind !== "choice") throw new Error("expected a choice");
    state = choose(project, state, state.frame.options[0].id);
    expect(state.values.affection).toBe(1);
    expect(state.route).toEqual(["gate", "end"]);
    expect(state.frame).toMatchObject({ kind: "ending", title: "The End", endingKind: "none", reached: false });
  });

  it("follows conditions, calls and returns, and stops at a real ending", () => {
    const p = clone(project);
    p.scenes[0].events = [
      { id: "s", type: "set", note: "", variableId: "affection", op: "add", value: 5 },
      { id: "c", type: "call", note: "", target: "aside" },
      { id: "q", type: "condition", note: "", conditions: [{ variableId: "affection", op: ">=", value: 5 }], thenTarget: "end", elseTarget: null },
    ];
    p.scenes.push({ ...makeScene(p, "Aside"), id: "aside", events: [makeEvent("dialogue", p, { text: "An aside." } as Partial<StoryEvent>)] });
    p.scenes[1].events = [{ id: "fin", type: "ending", note: "", title: "Together", kind: "good" }];
    let state = start(p);
    expect(state.frame).toMatchObject({ kind: "line" });
    state = advance(p, state);
    expect(state.frame).toMatchObject({ kind: "ending", title: "Together", reached: true });
    expect(state.route).toEqual(["gate", "aside", "end"]);
  });

  it("reports loops and broken links instead of hanging", () => {
    const p = clone(project);
    p.scenes[0].events = [{ id: "j", type: "jump", note: "", target: "gate" }];
    expect(start(p).frame).toMatchObject({ kind: "error" });
    p.scenes[0].events = [{ id: "j", type: "jump", note: "", target: "deleted" }];
    expect(start(p).frame?.kind === "error" && start(p).frame).toBeTruthy();
  });

  it("previews from any event with the stage as it would be there", () => {
    const stage = stageAt(project, project.scenes[0], 3);
    expect(stage.characters.map((c) => c.id)).toEqual(["alice"]);
    const state = start(project, { sceneId: "gate", index: 3 });
    expect(state.frame?.kind).toBe("choice");
    expect(state.stage.background).toBe(project.assets[0].id);
    expect(skip(project, start(project)).frame?.kind).toBe("choice");
  });

  it("never treats an unknown variable as true", () => {
    expect(evaluate([{ variableId: "ghost", op: "!=", value: 1 }], {})).toBe(false);
    expect(evaluate([{ variableId: "x", op: ">", value: 1 }], { x: "2" })).toBe(false);
    expect(evaluate([], {})).toBe(true);
  });
});

describe("the story map", () => {
  it("draws a port per option, branch and jump, and lays out from the start", () => {
    const gate = project.scenes[0];
    expect(ports(gate).map((p) => p.kind)).toEqual(["choice", "condition-true", "condition-false", "call", "jump", "next"]);
    expect(ports({ ...gate, next: null }).map((p) => p.kind)).not.toContain("next");
    expect(edges(project).filter((e) => e.source === "gate").every((e) => e.target === "end" && !e.broken)).toBe(true);
    expect(reachable(project)).toEqual(new Set(["gate", "end"]));
    const layout = autoLayout(project);
    expect(layout.gate.x).toBeLessThan(layout.end.x);
  });
});

describe("connected knowledge", () => {
  const doc = (path: string, text: string): KnowledgeDoc => ({ sourceId: "docs", path, text, hash: path, size: text.length, modified: "" });

  it("indexes documents and finds passages by name", () => {
    const index = new KnowledgeIndex();
    index.setSource("docs", [
      doc("characters/alice.md", "# Alice\nA quiet violinist.\n\n## Personality\nStubborn about practice."),
      doc("world/lore.md", "# The town\nThe river floods every spring. Nobody talks about the bridge."),
      doc("story/chapter_02.md", "## Library\nAlice: I've never been here before.\nBob: You have. Last spring."),
    ]);
    expect(index.search("bridge flood", 2)[0].chunk.path).toBe("world/lore.md");
    expect(index.search("violinist", 1)[0].chunk.path).toBe("characters/alice.md");
    const excerpts = retrieve(index, "Turn chapter_02.md into scenes", new Set(["docs"]), new Map([["docs", "My VN"]]));
    expect(excerpts[0]).toMatchObject({ path: "story/chapter_02.md", section: "", source: "My VN" });
    expect(retrieve(index, "bridge", new Set(["other"]), new Map())).toEqual([]);
    expect(chunk(doc("big.md", "word ".repeat(2000))).length).toBeGreaterThan(1);
  });

  it("suggests what a document is for", () => {
    expect(suggestRole("characters/alice.md", "")).toBe("character");
    expect(suggestRole("story/chapter_01.md", "")).toBe("story");
    expect(suggestRole("world/lore.md", "")).toBe("world");
    expect(suggestRole("notes.md", "Alice: hi\nBob: hey\nAlice: bye\n")).toBe("story");
    expect(suggestRole("alice.md", "## Personality\nkind")).toBe("character");
  });

  it("notices changed documents and what they affect", async () => {
    expect(await fingerprint("a")).not.toEqual(await fingerprint("b"));
    const files = recordFiles([], [doc("characters/alice.md", "x")]).map((f) => ({ ...f, syncedHash: f.hash }));
    const changes = compare(files, [{ ...doc("characters/alice.md", "y"), hash: "changed" }, doc("new.md", "n")]);
    expect(changes.changed.map((d) => d.path)).toEqual(["characters/alice.md"]);
    expect(changes.added.map((d) => d.path)).toEqual(["new.md"]);
    const affected = impact(project, "docs", "characters/alice.md");
    expect(affected.characters.map((c) => c.id)).toEqual(["alice"]);
    expect(affected.appearing.map((s) => s.id)).toEqual(["gate"]);
    expect(affected.lines).toBe(1);
  });

  it("writes documentation from the project", () => {
    const docs = projectDocs(project, "## script");
    expect(Object.keys(docs).sort()).toEqual(["README.md", "assets.md", "characters.md", "routes.md", "scenes.md", "story.dlv", "variables.md"]);
    expect(docs["routes.md"]).toContain("“Walk” → Ending");
    expect(docs["characters.md"]).toContain("## Alice");
  });
});
