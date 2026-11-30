/**
 * The story map: scenes as cards, every way between them as a line. Drag cards to arrange
 * them, drag from a port (a choice option, a branch, "then") onto a scene to connect it.
 */

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, WheelEvent as ReactWheelEvent } from "react";
import { addScene, duplicateScene, updateEvent, updateScene } from "./edit";
import { NODE_HEADER, NODE_WIDTH, PORT_HEIGHT, autoLayout, edges, nodeHeight, ports, positions, reachable } from "./graph";
import type { Port } from "./graph";
import { sceneLabel } from "./model";
import type { Issue, Project, StoryEvent } from "./model";
import { useProject } from "./projectContext";
import { useWorkspace } from "./workspaceContext";

interface View { x: number; y: number; k: number }

function connect(project: Project, sceneId: string, port: Port, target: string | null): Project {
  if (port.kind === "next") return updateScene(project, sceneId, { next: target });
  const scene = project.scenes.find((s) => s.id === sceneId);
  const event = scene?.events.find((e) => e.id === port.eventId);
  if (!event) return project;
  if (event.type === "choice") {
    return updateEvent(project, event.id, { options: event.options.map((o) => (o.id === port.optionId ? { ...o, target } : o)) } as Partial<StoryEvent>);
  }
  if (event.type === "condition") return updateEvent(project, event.id, (port.kind === "condition-true" ? { thenTarget: target } : { elseTarget: target }) as Partial<StoryEvent>);
  return updateEvent(project, event.id, { target } as Partial<StoryEvent>);
}

export function MapCanvas({ project, issues = [], selected, onSelect, onOpen, onChange, route = [], search = "", chapter = "", readOnly = false, highlight }: {
  project: Project; issues?: Issue[]; selected?: string | null; onSelect?: (id: string) => void; onOpen?: (id: string) => void;
  onChange?: (change: (p: Project) => Project, group?: string) => void; route?: string[]; search?: string; chapter?: string;
  readOnly?: boolean; highlight?: Set<string>;
}) {
  const svg = useRef<SVGSVGElement>(null);
  const placed = useMemo(() => positions(project), [project]);
  const [view, setView] = useState<View>(() => fit(project, placed, 900, 520));
  const [moving, setMoving] = useState<{ id: string; dx: number; dy: number; x: number; y: number } | null>(null);
  const [pan, setPan] = useState<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const [draft, setDraft] = useState<{ scene: string; port: Port; x: number; y: number; fx: number; fy: number } | null>(null);
  const reach = useMemo(() => reachable(project), [project]);
  const all = useMemo(() => edges(project), [project]);
  // Fit to the canvas actually on screen (a review pane is far smaller than the map).
  useLayoutEffect(() => {
    const rect = svg.current?.getBoundingClientRect();
    if (rect && rect.width > 0 && rect.height > 0) setView(fit(project, placed, rect.width, rect.height));
    // Only when the canvas appears; afterwards the author's pan and zoom are theirs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const troubled = new Map<string, number>();
  for (const issue of issues) if (issue.sceneId && issue.severity !== "info") troubled.set(issue.sceneId, (troubled.get(issue.sceneId) ?? 0) + 1);
  const needle = search.trim().toLowerCase();
  const routeEdges = new Set(route.slice(1).map((id, i) => `${route[i]}>${id}`));

  const at = (id: string) => (moving?.id === id ? { x: moving.x, y: moving.y } : placed[id]);
  const local = (event: { clientX: number; clientY: number }) => {
    const rect = svg.current!.getBoundingClientRect();
    return { x: (event.clientX - rect.left - view.x) / view.k, y: (event.clientY - rect.top - view.y) / view.k };
  };
  const nodeAt = (point: { x: number; y: number }) => project.scenes.find((s) => {
    const p = at(s.id);
    return point.x >= p.x && point.x <= p.x + NODE_WIDTH && point.y >= p.y && point.y <= p.y + nodeHeight(s);
  });

  function onWheel(event: ReactWheelEvent) {
    if (event.ctrlKey || event.metaKey || !event.shiftKey) {
      const rect = svg.current!.getBoundingClientRect();
      const factor = Math.exp(-event.deltaY * (event.ctrlKey ? 0.01 : 0.0015));
      const k = Math.min(2.2, Math.max(0.2, view.k * factor));
      const mx = event.clientX - rect.left, my = event.clientY - rect.top;
      setView({ k, x: mx - (mx - view.x) * (k / view.k), y: my - (my - view.y) * (k / view.k) });
    } else {
      setView({ ...view, x: view.x - event.deltaX, y: view.y - event.deltaY });
    }
  }

  return (
    <svg ref={svg} className={pan ? "panning" : undefined} role="application" aria-label="Story map" onWheel={onWheel}
      onPointerDown={(e: ReactPointerEvent) => {
        if (e.target !== svg.current) return;
        svg.current!.setPointerCapture(e.pointerId);
        setPan({ x: e.clientX, y: e.clientY, vx: view.x, vy: view.y });
      }}
      onPointerMove={(e) => {
        if (pan) setView({ ...view, x: pan.vx + e.clientX - pan.x, y: pan.vy + e.clientY - pan.y });
        if (moving) { const p = local(e); setMoving({ ...moving, x: p.x - moving.dx, y: p.y - moving.dy }); }
        if (draft) { const p = local(e); setDraft({ ...draft, x: p.x, y: p.y }); }
      }}
      onPointerUp={(e) => {
        if (pan) setPan(null);
        if (moving) {
          const { id, x, y } = moving;
          setMoving(null);
          const original = placed[id];
          if (Math.abs(original.x - x) > 2 || Math.abs(original.y - y) > 2) {
            onChange?.((p) => {
              // Placing one card fixes every card where it is, so nothing else jumps.
              const fixed = p.scenes.map((s) => (s.position ? s : { ...s, position: placed[s.id] }));
              return { ...p, scenes: fixed.map((s) => (s.id === id ? { ...s, position: { x: Math.round(x), y: Math.round(y) } } : s)) };
            }, `map-move:${id}`);
          }
        }
        if (draft) {
          const target = nodeAt(local(e));
          setDraft(null);
          if (target) onChange?.((p) => connect(p, draft.scene, draft.port, target.id));
        }
      }}>
      <defs>
        <marker id="ed-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
        </marker>
      </defs>
      <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
        {all.filter((edge) => !edge.broken).map((edge) => {
          const source = project.scenes.find((s) => s.id === edge.source)!;
          const from = at(edge.source), to = at(edge.target);
          const index = ports(source).findIndex((p) => p.key === edge.port.key);
          const x1 = from.x + NODE_WIDTH, y1 = from.y + NODE_HEADER + index * PORT_HEIGHT + PORT_HEIGHT / 2;
          const x2 = to.x, y2 = to.y + 26;
          const bend = Math.max(40, Math.abs(x2 - x1) / 2);
          const onRoute = routeEdges.has(`${edge.source}>${edge.target}`);
          return <path key={`${edge.source}:${edge.port.key}`} className={`ed-edge ${edge.port.kind}${onRoute ? " route" : ""}`}
            d={`M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`} markerEnd="url(#ed-arrow)" />;
        })}
        {draft && <path className="ed-edge drafting" d={`M ${draft.fx} ${draft.fy} L ${draft.x} ${draft.y}`} />}
        {project.scenes.map((scene) => {
          const p = at(scene.id);
          const sp = ports(scene);
          const height = nodeHeight(scene);
          const lines = scene.events.filter((e) => e.type === "dialogue").length;
          const ending = scene.events.find((e) => e.type === "ending");
          const matches = needle && `${scene.name} ${scene.chapter} ${scene.tags.join(" ")}`.toLowerCase().includes(needle);
          const dim = (chapter && scene.chapter !== chapter) || (highlight && !highlight.has(scene.id));
          const issuesHere = troubled.get(scene.id);
          return (
            <g key={scene.id} transform={`translate(${p.x} ${p.y})`}
              className={`ed-node${selected === scene.id ? " selected" : ""}${matches ? " match" : ""}${dim ? " dim" : ""}${reach.has(scene.id) ? "" : " unreachable"}`}
              onPointerDown={(e) => {
                if (readOnly || (e.target as Element).classList.contains("port")) return;
                e.stopPropagation();
                const point = local(e);
                svg.current!.setPointerCapture(e.pointerId);
                setMoving({ id: scene.id, dx: point.x - p.x, dy: point.y - p.y, x: p.x, y: p.y });
                onSelect?.(scene.id);
              }}
              onDoubleClick={() => onOpen?.(scene.id)}>
              <title>{`${sceneLabel(scene)}${reach.has(scene.id) ? "" : " — not reachable from the start"}`}</title>
              <rect className="card" width={NODE_WIDTH} height={height} rx={10} />
              {highlight?.has(scene.id) && <rect width={NODE_WIDTH} height={4} rx={2} fill="#4f9a6a" />}
              <circle className="inlet" cx={0} cy={26} r={5} />
              <text className="title" x={12} y={22}>{truncate(sceneLabel(scene), issuesHere || project.settings.startSceneId === scene.id ? 16 : 24)}</text>
              <text className="meta" x={12} y={40}>{truncate(scene.chapter || "No chapter", 16)} · {lines} lines</text>
              {project.settings.startSceneId === scene.id && <text className="badge" x={NODE_WIDTH - 12} y={18} textAnchor="end" fill="#4f9a6a">START</text>}
              {issuesHere ? <text className="badge" x={NODE_WIDTH - (project.settings.startSceneId === scene.id ? 56 : 12)} y={18} textAnchor="end" fill="#c0503f">⚠ {issuesHere}</text> : null}
              {ending && <text className="badge" x={NODE_WIDTH - 12} y={36} textAnchor="end" fill="#b07a2a">🏁 {ending.type === "ending" ? truncate(ending.title, 10) : ""}</text>}
              {sp.map((port, i) => {
                const y = NODE_HEADER + i * PORT_HEIGHT + PORT_HEIGHT / 2;
                const broken = port.target && !project.scenes.some((s) => s.id === port.target);
                return (
                  <g key={port.key}>
                    <text className="port-label" x={NODE_WIDTH - 14} y={y + 4} textAnchor="end" fill={broken ? "#a1372a" : undefined}>
                      {port.kind === "choice" ? "“" : ""}{truncate(port.label, 24)}{port.kind === "choice" ? "”" : ""}{broken ? " ⚠" : ""}
                    </text>
                    <circle className={`port${port.target ? " connected" : ""}`} cx={NODE_WIDTH} cy={y} r={6}
                      aria-label={`Connect ${port.label}`}
                      onPointerDown={(e) => {
                        if (readOnly || !port.draggable) return;
                        e.stopPropagation();
                        svg.current!.setPointerCapture(e.pointerId);
                        const point = local(e);
                        setDraft({ scene: scene.id, port, x: point.x, y: point.y, fx: p.x + NODE_WIDTH, fy: p.y + y });
                      }}
                      onDoubleClick={(e) => { e.stopPropagation(); if (!readOnly && port.target) onChange?.((pr) => connect(pr, scene.id, port, null)); }}>
                      <title>{port.target ? "Drag to reconnect · double-click to disconnect" : "Drag onto a scene to connect"}</title>
                    </circle>
                  </g>
                );
              })}
            </g>
          );
        })}
      </g>
    </svg>
  );
}

function truncate(text: string, length: number) {
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function fit(project: Project, placed: Record<string, { x: number; y: number }>, width: number, height: number): View {
  if (!project.scenes.length) return { x: 40, y: 40, k: 1 };
  const xs = project.scenes.map((s) => placed[s.id].x), ys = project.scenes.map((s) => placed[s.id].y);
  const minX = Math.min(...xs), minY = Math.min(...ys);
  const maxX = Math.max(...xs) + NODE_WIDTH, maxY = Math.max(...project.scenes.map((s) => placed[s.id].y + nodeHeight(s)));
  const k = Math.min(1.1, Math.max(0.25, Math.min(width / (maxX - minX + 80), height / (maxY - minY + 80))));
  return { k, x: 40 - minX * k, y: 60 - minY * k };
}

export function StoryMap() {
  const { project, update, issues } = useProject();
  const ui = useWorkspace();
  const [search, setSearch] = useState("");
  const [chapter, setChapter] = useState("");
  const [key, setKey] = useState(0);
  const chapters = [...new Set(project.scenes.map((s) => s.chapter).filter(Boolean))];
  const selected = ui.selection.kind === "scene" ? ui.selection.id : ui.selection.kind === "event" ? ui.selection.sceneId : null;

  return (
    <div className="ed-map">
      <MapCanvas key={key} project={project} issues={issues} selected={selected} route={ui.route} search={search} chapter={chapter}
        onSelect={(id) => ui.select({ kind: "scene", id })} onOpen={(id) => ui.openScene(id)} onChange={update} />
      <div className="ed-map-bar" role="toolbar" aria-label="Story map tools">
        <button className="ed-button" onClick={() => {
          const [next, created] = addScene(project, "New scene", chapter);
          update(() => next);
          ui.select({ kind: "scene", id: created.id });
        }}>+ Scene</button>
        <button className="ed-button" title="Arrange scenes by how far they are from the start" onClick={() => {
          const layout = autoLayout(project);
          update((p) => ({ ...p, scenes: p.scenes.map((s) => ({ ...s, position: layout[s.id] })) }));
          setKey((k) => k + 1);
        }}>Auto-layout</button>
        <button className="ed-button" onClick={() => setKey((k) => k + 1)} title="Fit everything in view">Fit</button>
        {selected && <button className="ed-button" onClick={() => {
          const [next, copy] = duplicateScene(project, selected);
          if (copy) { update(() => next); ui.select({ kind: "scene", id: copy.id }); }
        }}>Duplicate</button>}
        <input aria-label="Find a scene" placeholder="Find a scene…" value={search} onChange={(e) => setSearch(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            const found = project.scenes.find((s) => `${s.name} ${s.chapter} ${s.tags.join(" ")}`.toLowerCase().includes(search.trim().toLowerCase()));
            if (found) ui.select({ kind: "scene", id: found.id });
          }} />
        {chapters.length > 0 && <select aria-label="Focus a chapter" value={chapter} onChange={(e) => setChapter(e.target.value)}>
          <option value="">All chapters</option>{chapters.map((c) => <option key={c}>{c}</option>)}</select>}
        {ui.route.length > 1 && <button className="ed-button" onClick={() => ui.setRoute([])}>Clear playtest route</button>}
      </div>
      <p className="ed-map-hint">Drag empty space to pan · scroll to zoom · drag a port (●) onto a scene to connect · double-click a scene to open it</p>
    </div>
  );
}

export function RoutesView() {
  const { project, issues } = useProject();
  const ui = useWorkspace();
  const reach = reachable(project);
  const chapters = [...new Set(project.scenes.map((s) => s.chapter))];
  const endings = project.scenes.flatMap((s) => s.events.filter((e) => e.type === "ending").map((e) => ({ scene: s, e })));
  const byCode = (codes: string[]) => issues.filter((i) => codes.includes(i.code));
  const group = (title: string, list: Issue[], empty: string) => (
    <div className="ed-card">
      <h3>{title} <span className={`ed-badge ${list.length ? "warning" : ""}`}>{list.length}</span></h3>
      {list.length ? <ul>{list.map((i, n) => (
        <li key={n}><button className="ed-link" onClick={() => i.sceneId && ui.openScene(i.sceneId, i.eventId)}>{i.message}</button></li>
      ))}</ul> : <p className="ed-muted">{empty}</p>}
    </div>
  );
  return (
    <div className="ed-routes">
      <div className="ed-route-columns">
        {chapters.map((chapter) => (
          <div className="ed-card" key={chapter || "none"}>
            <h3>{chapter || "No chapter"}</h3>
            <ul>{project.scenes.filter((s) => s.chapter === chapter).map((s) => (
              <li key={s.id}>
                <button className="ed-link" onClick={() => ui.openScene(s.id)}>{sceneLabel(s)}</button>
                {project.settings.startSceneId === s.id && <span className="ed-badge" style={{ marginLeft: 6 }}>start</span>}
                {!reach.has(s.id) && <span className="ed-badge warning" style={{ marginLeft: 6 }}>unreachable</span>}
                {s.events.some((e) => e.type === "ending") && <span aria-label="ending"> 🏁</span>}
              </li>
            ))}</ul>
          </div>
        ))}
        <div className="ed-card">
          <h3>Endings</h3>
          {endings.length ? <ul>{endings.map(({ scene, e }) => (
            <li key={e.id}>{reach.has(scene.id) ? "✓" : "✗"} <button className="ed-link" onClick={() => ui.openScene(scene.id, e.id)}>{e.type === "ending" ? e.title : ""}</button>
              <span className="ed-faint"> · {e.type === "ending" ? e.kind : ""} · {sceneLabel(scene)}</span></li>
          ))}</ul> : <p className="ed-muted">No endings yet.</p>}
        </div>
      </div>
      <div className="ed-route-columns" style={{ marginTop: 14 }}>
        {group("Unreachable scenes", byCode(["unreachable-scene", "unreachable-ending"]), "Every scene can be reached from the start.")}
        {group("Dead ends", byCode(["dead-end"]), "Every scene goes somewhere or ends deliberately.")}
        {group("Missing connections", byCode(["broken-target", "target-unset", "start-missing"]), "No broken links.")}
        {group("Circular routes", byCode(["endless-loop"]), "No loops without a way out.")}
        {group("Unfinished branches", byCode(["empty-scene", "empty-choice", "empty-option", "empty-condition"]), "Nothing left half-written.")}
      </div>
    </div>
  );
}
