/**
 * Plays a project: the editor's preview and playtest, and a published web build.
 *
 * The same runtime and the same 1280x720 visual-novel screen in both, so what an author
 * previews is what players get. Playtest adds the debug panel: variables to edit, the
 * route so far, jumps between scenes and "edit this", which returns to the exact event.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import type { RefObject } from "react";
import { editorApi } from "./api";
import { characterLabel, sceneLabel, spriteFor } from "./model";
import type { Project, Scalar } from "./model";
import { rootAttributes, useEditorPrefs } from "./prefs";
import { advance, choose, initialValues, skip, start } from "./runtime";
import type { Pointer, RuntimeState } from "./runtime";
import { ValueInput } from "./ui";
import { AssetSource, useAssetUrl } from "./util";

function useReveal(text: string, token: string, cps: number) {
  const [count, setCount] = useState(0);
  const [shown, setShown] = useState(token);
  if (shown !== token) { setShown(token); setCount(0); }
  useEffect(() => {
    if (!text || cps <= 0) return;
    const timer = window.setInterval(() => setCount((n) => (n >= text.length ? n : n + 1)), 1000 / cps);
    return () => window.clearInterval(timer);
  }, [text, token, cps]);
  const done = cps <= 0 || count >= text.length;
  return { text: done ? text : text.slice(0, count), done, complete: () => setCount(text.length) };
}

/** `play()` returns a promise in browsers and nothing in some test DOMs; neither may throw. */
function safePlay(audio: HTMLAudioElement) {
  try {
    const started = audio.play() as Promise<void> | undefined;
    started?.catch?.(() => undefined);
  } catch { /* autoplay can be refused until the next click */ }
}

function useScale(host: RefObject<HTMLDivElement | null>) {
  const [scale, setScale] = useState(0.5);
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setScale(Math.max(0.1, Math.min(width / 1280, height / 720)));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [host]);
  return scale;
}

export function Player({ project, from, values, debug, title, onClose, onEdit, onRoute }: {
  project: Project; from?: Pointer; values?: Record<string, Scalar>; debug: boolean; title?: string;
  onClose?: () => void; onEdit?: (at: Pointer) => void; onRoute?: (route: string[]) => void;
}) {
  const url = useAssetUrl();
  const [prefs, setPrefs] = useEditorPrefs();
  const [state, setState] = useState<RuntimeState>(() => start(project, from, values));
  const [auto, setAuto] = useState(prefs.autoAdvance);
  const frameHost = useRef<HTMLDivElement>(null);
  const scale = useScale(frameHost);
  const music = useRef<HTMLAudioElement | null>(null);
  const voice = useRef<HTMLAudioElement | null>(null);
  const frame = state.frame;
  const line = frame?.kind === "line" ? frame.event : null;
  const cps = prefs.motion === "reduced" ? 0 : line?.textSpeed ?? project.settings.textSpeed;
  const typed = useReveal(line?.text ?? "", line ? `${line.id}:${state.log.length}` : "", cps);

  const next = () => {
    if (frame?.kind === "line" && !typed.done) { typed.complete(); return; }
    if (frame?.kind === "line" || frame?.kind === "wait") setState((s) => advance(project, s));
  };

  // Music follows the stage; sounds play once per step; a voice line plays with its line.
  useEffect(() => {
    const wanted = state.stage.music;
    if (!wanted) { music.current?.pause(); return; }
    const src = url(wanted.assetId);
    if (!music.current) music.current = new Audio();
    const audio = music.current;
    if (!audio.src.endsWith(src)) { audio.src = src; audio.currentTime = 0; }
    audio.loop = wanted.loop;
    audio.volume = wanted.volume;
    safePlay(audio);
  }, [state.stage.music, url]);
  useEffect(() => {
    for (const sound of state.sounds) {
      const audio = new Audio(url(sound.assetId));
      audio.volume = sound.volume;
      safePlay(audio);
    }
  }, [state.sounds, url]);
  useEffect(() => {
    voice.current?.pause();
    if (line?.voiceAssetId) {
      voice.current = new Audio(url(line.voiceAssetId));
      safePlay(voice.current);
    }
  }, [line, url]);
  useEffect(() => () => { music.current?.pause(); voice.current?.pause(); }, []);

  useEffect(() => {
    if (frame?.kind === "wait") {
      const timer = setTimeout(() => setState((s) => advance(project, s)), frame.seconds * 1000);
      return () => clearTimeout(timer);
    }
    if (frame?.kind === "line" && typed.done && (auto || frame.event.autoAdvance)) {
      const timer = setTimeout(() => setState((s) => advance(project, s)), 900 + frame.event.text.length * 25);
      return () => clearTimeout(timer);
    }
  }, [frame, typed.done, auto, project]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) return;
      if (event.key === "Escape" && onClose) { event.preventDefault(); onClose(); return; }
      if ((event.key === " " || event.key === "Enter") && !(target && /^(BUTTON|A)$/.test(target.tagName))) { event.preventDefault(); next(); return; }
      if (frame?.kind === "choice" && /^[1-8]$/.test(event.key)) {
        const option = frame.options[Number(event.key) - 1];
        if (option) setState((s) => choose(project, s, option.id));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const scene = project.scenes.find((s) => s.id === state.pointer?.sceneId || (frame && "at" in frame && frame.at?.sceneId === s.id));
  const at = frame && "at" in frame ? frame.at : null;
  const background = project.assets.find((a) => a.id === state.stage.background);
  const speaker = project.characters.find((c) => c.id === line?.speakerId);

  return (
    <div className={`ed-player${debug ? "" : " release"}`} role="dialog" aria-modal="true" aria-label={title ?? "Preview"}>
      <div className="ed-player-stagehost">
        <div className="ed-player-frame" ref={frameHost}>
          <div className="ed-vn" style={{ transform: `scale(${scale})` }} onClick={next}>
            {background ? <img key={background.id} className="bg fade-in" src={url(background.id)} alt=""
              style={{ filter: state.stage.blur ? `blur(${state.stage.blur}px)` : undefined }} />
              : <div className="placeholder-bg">{state.stage.backgroundHint || ""}</div>}
            {state.stage.tint && <div style={{ position: "absolute", inset: 0, background: state.stage.tint, mixBlendMode: "multiply", opacity: .45 }} />}
            {[...state.stage.characters].sort((a, b) => a.layer - b.layer).map((placed) => {
              const character = project.characters.find((c) => c.id === placed.id);
              const sprite = spriteFor(character, placed.expression);
              return (
                <div key={placed.id} className="char fade-in" style={{ left: `${placed.x * 100}%`, zIndex: placed.layer + 1,
                  transform: `translateX(-50%) scale(${placed.scale}) scaleX(${placed.flip ? -1 : 1})` }}>
                  {sprite ? <img src={url(sprite)} alt={characterLabel(character)} /> : (
                    <div className="silhouette" style={{ background: `linear-gradient(180deg, ${character?.color ?? "#5a6c8a"}, #10141f)` }}>
                      <b>{characterLabel(character, "?").charAt(0)}</b><span>{placed.expression}</span>
                    </div>
                  )}
                </div>
              );
            })}
            {line && (
              <div className="ed-vn-box" aria-live="polite">
                {line.speakerId && <div className="ed-vn-name" style={{ color: speaker?.color }}>{characterLabel(speaker, line.speakerId)}</div>}
                <div className={`ed-vn-text${line.speakerId ? "" : " narration"}`} style={{ marginTop: line.speakerId ? 0 : 22 }}>{typed.text}</div>
                {typed.done && <span className="ed-vn-hint">click to continue ▾</span>}
              </div>
            )}
            {frame?.kind === "choice" && (
              <div className="ed-vn-choices" onClick={(e) => e.stopPropagation()}>
                {frame.event.prompt && <h3>{frame.event.prompt}</h3>}
                {frame.options.map((option, index) => (
                  <button key={option.id} className="ed-vn-choice" onClick={() => setState((s) => choose(project, s, option.id))}>
                    <kbd>{index + 1}</kbd>{option.text || "…"}
                  </button>
                ))}
              </div>
            )}
            {frame?.kind === "ending" && (
              <div className="ed-vn-ending" onClick={(e) => e.stopPropagation()}>
                <h2>{frame.title}</h2>
                <p>{frame.reached ? `${frame.endingKind === "normal" ? "" : `${frame.endingKind[0].toUpperCase()}${frame.endingKind.slice(1)} ending · `}${title ?? project.meta.title}`
                  : debug ? "The story stopped here without an ending event." : project.meta.title}</p>
                <button className="ed-button primary" onClick={() => setState(start(project))}>Play again</button>
              </div>
            )}
            {frame?.kind === "error" && <div className="ed-vn-error" onClick={(e) => e.stopPropagation()}>⚠ {frame.message}</div>}
          </div>
        </div>
        <div className="ed-player-controls" role="toolbar" aria-label="Playback">
          <button className="ed-button" onClick={() => setState(start(project, from, values))}>↻ Restart</button>
          <button className="ed-button" onClick={() => setState((s) => skip(project, s))} title="Fast-forward to the next choice">⏭ Skip to choice</button>
          <button className="ed-button" aria-pressed={auto} onClick={() => { setAuto(!auto); setPrefs({ autoAdvance: !auto }); }}>{auto ? "⏸ Auto" : "▶ Auto"}</button>
          {debug && at && onEdit && <button className="ed-button" onClick={() => onEdit(at)}>✎ Edit this</button>}
          {onClose && <button className="ed-button" onClick={onClose}>✕ Close <span className="ed-kbd">Esc</span></button>}
        </div>
      </div>
      {debug && (
        <aside className="ed-player-side" aria-label="Playtest tools">
          <strong>Playtest</strong>
          <h3>Now</h3>
          <p style={{ margin: 0 }}>{scene ? sceneLabel(scene) : "—"}{at ? ` · event ${at.index + 1}` : ""}</p>
          <h3>Variables</h3>
          {!project.variables.length && <p className="ed-faint" style={{ margin: 0 }}>No variables.</p>}
          {project.variables.map((variable) => (
            <label key={variable.id} className="ed-field" style={{ marginBottom: 6 }}>
              <span style={{ color: "#a3acb5" }}>{variable.name}</span>
              <ValueInput variable={variable} value={state.values[variable.id] ?? variable.initial}
                onChange={(value) => setState((s) => ({ ...s, values: { ...s.values, [variable.id]: value } }))} />
            </label>
          ))}
          <button className="ed-button small" onClick={() => setState((s) => ({ ...s, values: initialValues(project) }))}>Reset variables</button>
          <h3>Jump to scene</h3>
          <select aria-label="Jump to scene" value="" onChange={(e) => { if (e.target.value) setState(start(project, { sceneId: e.target.value, index: 0 }, state.values)); }}>
            <option value="">Choose a scene…</option>
            {project.scenes.map((s) => <option key={s.id} value={s.id}>{sceneLabel(s)}</option>)}
          </select>
          <h3>Route so far</h3>
          <div className="route">{state.route.map((id, i) => <span key={`${id}-${i}`}>{sceneLabel(project.scenes.find((s) => s.id === id), id)}</span>)}</div>
          {onRoute && state.route.length > 1 && <button className="ed-button small" style={{ marginTop: 8 }} onClick={() => onRoute(state.route)}>Show route on the story map</button>}
          <h3>Recent lines</h3>
          <div style={{ fontSize: ".9em", color: "#a3acb5" }}>
            {state.log.slice(-6).map((entry, i) => <p key={i} style={{ margin: "0 0 4px" }}>{entry.speakerId ? `${characterLabel(project.characters.find((c) => c.id === entry.speakerId), entry.speakerId)}: ` : ""}{entry.text}</p>)}
          </div>
        </aside>
      )}
    </div>
  );
}

/** `#/game?build=<id>`: a published web build, played without any editor around it. */
export function PublishedGame({ buildId }: { buildId: string }) {
  const [prefs] = useEditorPrefs();
  const [build, setBuild] = useState<{ title: string; version: string; debug: boolean; project: Project } | null>(null);
  const [error, setError] = useState("");
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    editorApi.published(buildId, abort.signal).then(setBuild)
      .catch((failure) => { if (!abort.signal.aborted) setError(failure instanceof Error ? failure.message : "This game could not be loaded."); });
    return () => abort.abort();
  }, [buildId]);
  const assetUrl = useMemo(() => (assetId: string) => editorApi.buildAssetUrl(buildId, assetId), [buildId]);
  const attributes = rootAttributes({ ...prefs, theme: "dark" });
  if (error || !build) {
    return <div className="editor-app" {...attributes}><div className="editor-message" role={error ? "alert" : "status"}>
      <h1>{error ? "This game is not available" : "Loading…"}</h1>{error && <p>{error}</p>}</div></div>;
  }
  return (
    <div className="editor-app" {...attributes}>
      <AssetSource.Provider value={assetUrl}>
        {playing ? <Player project={build.project} debug={build.debug} title={build.title} onClose={() => setPlaying(false)} /> : (
          <div className="editor-message" style={{ textAlign: "center", justifyItems: "center" }}>
            <h1 style={{ font: "400 44px Georgia, serif" }}>{build.title}</h1>
            <p>{build.project.meta.description}</p>
            <p className="ed-faint">Version {build.version}{build.project.meta.author ? ` · by ${build.project.meta.author}` : ""}</p>
            <button className="ed-button primary" style={{ fontSize: 18, padding: "10px 26px" }} onClick={() => setPlaying(true)}>Start</button>
            <p className="ed-faint">Made with the DecaLove Game Editor</p>
          </div>
        )}
      </AssetSource.Provider>
    </div>
  );
}
