/**
 * Entry point — the port of `label start` in `game/script.rpy`.
 *
 * Deliberately short, for the same reason the Ren'Py original is: the backend directs
 * the story (PRD §20), the playback rules live in `game/machine.ts`, and this file
 * only decides which screen is on top.
 */

import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { ChoiceMenu } from "./components/ChoiceMenu";
import { DialogueBox } from "./components/DialogueBox";
import { FreeTextInput } from "./components/FreeTextInput";
import { SceneHud } from "./components/SceneHud";
import { StoryLog } from "./components/StoryLog";
import { LandingPage } from "./components/LandingPage";
import { LegalPage } from "./components/LegalPage";
import { DocsPage } from "./components/DocsPage";
import {
  EndingOverlay,
  GenerationErrorModal,
  ExpiredScreen,
  OfflineScreen,
  SetupScreen,
  TitleScreen,
} from "./components/Screens";
import { RelationshipStatus } from "./components/RelationshipStatus";
import { Stage } from "./components/Stage";
import { StageFrame } from "./components/StageFrame";
import { useDecalove } from "./hooks/useDecalove";
import { useTypewriter } from "./hooks/useTypewriter";
import { humanise } from "./game/art";
import "./writing.css";
import { languagePath, stripLanguagePrefix, useI18n } from "./i18n";
import { WritingWorkspaceProvider } from "./writing/workspace";

const CoursesPage = lazy(() => import("./components/CoursesPage"));
const WritingStudio = lazy(() => import("./components/WritingStudio"));
const EditorApp = lazy(() => import("./editor/EditorApp"));

function currentPage() {
  const hash = window.location.hash.replace(/^#\/?/, '').split("?")[0];
  if (["privacy", "terms", "docs"].includes(hash)) return hash;
  if (["play", "courses", "studio", "editor", "game"].includes(hash)) return hash;
  const path = stripLanguagePrefix(window.location.pathname).replace(/\/+$/, "").split("?")[0];
  if (["privacy", "terms", "courses", "docs"].includes(path)) return path;
  return "home";
}

function currentWorkspace() {
  return new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("workspace") ?? "current";
}

/** `label decalove_intro` — three lines before the player is asked anything. */
const INTRO = [
  "Six weeks into the school year, a transfer student walks into Class 2-B.",
  "Everyone else has already decided who they are.",
  "You haven't.",
];

export default function App() {
  const { lang } = useI18n();
  const [page, setPage] = useState(currentPage);
  const [workspaceKey, setWorkspaceKey] = useState(currentWorkspace);
  const [exercise, setExercise] = useState("");
  useEffect(() => {
    const navigate = () => {
      setPage(currentPage());
      setWorkspaceKey(currentWorkspace());
      const root = document.getElementById("root");
      if (root) root.scrollTop = 0;
    };
    window.addEventListener("hashchange", navigate);
    window.addEventListener("popstate", navigate);
    return () => {
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("popstate", navigate);
    };
  }, []);
  const goHome = () => {
    if (stripLanguagePrefix(window.location.pathname)) {
      window.history.pushState(null, "", languagePath(lang));
      setPage("home");
    }
    window.location.hash = "/";
  };
  if (page === "play") return <GamePlayer onHome={goHome} />;
  if (page === "docs") return <DocsPage onHome={goHome} onPlay={() => { window.location.hash = "/play"; }} />;
  if (page === "privacy" || page === "terms") {
    return <LegalPage initialTab={page} onHome={goHome} />;
  }
  if (page === "home") return <LandingPage onPlay={() => { window.location.hash = "/play"; }} />;
  if (page === "editor" || page === "game") {
    return (
      <Suspense fallback={<div className="writing-app writing-loading" role="status">Opening the game editor…</div>}>
        <EditorApp page={page} />
      </Suspense>
    );
  }
  return (
    <Suspense fallback={<div className="writing-app writing-loading" role="status">Opening the writing room…</div>}>
      <WritingWorkspaceProvider key={workspaceKey}>
        {page === "courses" ? <CoursesPage onPractice={(prompt) => { setExercise(prompt); window.location.hash = "/studio"; }} />
          : <WritingStudio exercise={exercise} onExerciseUsed={() => setExercise("")} />}
      </WritingWorkspaceProvider>
    </Suspense>
  );
}

function GamePlayer({ onHome }: { onHome: () => void }) {
  const game = useDecalove();
  const { state } = game;
  const [logOpen, setLogOpen] = useState(false);

  // What the box is currently saying. An ambient line displaces the beat's own text
  // while the engine is still writing; it is italic and never a spinner (PRD §11).
  const { ambient, current: step, world } = state;
  const line = useMemo(() => {
    if (ambient) return { speaker: null, color: null, text: ambient, muted: true };
    if (!step) return { speaker: null, color: null, text: "", muted: false };
    const spoken = step.dialogue;
    if (spoken?.text) {
      const character = world?.characters.find((c) => c.id === spoken.speaker);
      return {
        speaker: character?.name ?? humanise(spoken.speaker),
        color: character?.palette?.[0] ?? null,
        text: spoken.text,
        muted: false,
      };
    }
    return { speaker: null, color: null, text: step.narration ?? "", muted: false };
  }, [ambient, step, world]);

  const beat = ambient ? `ambient:${state.ambientSeen}` : (step?.step_id ?? "");
  const typed = useTypewriter(line.text, beat);

  // A click mid-line completes it; only a click on a finished line advances. This is
  // the behaviour every visual novel has, and it is why the typewriter is lifted out
  // of the text box.
  const onStageClick = () => {
    if (logOpen || state.deciding || state.typing || state.error) return;
    if (!typed.done) {
      typed.complete();
      return;
    }
    game.advance();
  };

  // Keyboard parity with the click: Space/Enter advance (or complete the line), L opens
  // the log, Escape closes it. Never when an input or a decision menu owns the keyboard.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing =
        Boolean(target) &&
        (/^(INPUT|TEXTAREA|SELECT)$/.test(target!.tagName) || Boolean(target!.isContentEditable));
      const onControl =
        Boolean(target) &&
        (/^(BUTTON|A|SUMMARY)$/.test(target!.tagName) || Boolean(target!.isContentEditable));
      if (event.key === "Escape" && logOpen) {
        event.preventDefault();
        setLogOpen(false);
        return;
      }
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
      // Space/Enter belong to a focused control; advancing the story instead would
      // make the log, fullscreen and relationship buttons unusable by keyboard.
      if ((event.key === " " || event.key === "Enter") && onControl) return;
      if (state.phase !== "story") return;
      if (event.key.toLowerCase() === "l") {
        event.preventDefault();
        setLogOpen((open) => !open);
        return;
      }
      if (
        (event.key === " " || event.key === "Enter") &&
        !logOpen &&
        !state.deciding &&
        !state.typing &&
        !state.busy
      ) {
        event.preventDefault();
        onStageClick();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (state.phase === "boot") {
    return <StageFrame><Booting /></StageFrame>;
  }

  if (state.phase === "offline") {
    return (
      <StageFrame>
        <OfflineScreen message={state.message} onBack={game.backToMenu} />
      </StageFrame>
    );
  }

  if (state.phase === "expired") {
    return (
      <StageFrame>
        <ExpiredScreen onBack={game.backToMenu} />
      </StageFrame>
    );
  }

  if (state.phase === "menu") {
    return (
      <StageFrame>
        <TitleScreen
          title={state.world?.title ?? "Decalove"}
          onStart={game.startNewGame}
          onHome={onHome}
        />
      </StageFrame>
    );
  }

  if (state.phase === "setup") {
    return (
      <StageFrame>
        <SetupScreen busy={state.busy} onSubmit={game.submitSetup} />
      </StageFrame>
    );
  }

  if (state.phase === "intro") {
    return (
      <StageFrame>
        <Intro onDone={game.finishIntro} />
      </StageFrame>
    );
  }

  return (
    <StageFrame>
      {/* The whole stage is the advance target, as clicking anywhere is in Ren'Py. */}
      <div className="absolute inset-0 cursor-pointer" onClick={onStageClick}>
        <Stage step={state.current} world={state.world} />
        <RelationshipStatus
          standing={state.standing}
          delta={state.standingDelta}
          world={state.world}
          seq={state.standingSeq}
        />
        <DialogueBox
          speaker={line.speaker}
          speakerColor={line.color}
          text={typed.shown}
          fullText={line.text}
          revealed={typed.done}
          emotion={step?.dialogue?.emotion}
          muted={line.muted}
          showAdvanceHint={typed.done && !state.deciding && !state.typing && !state.busy}
        />
      </div>

      <SceneHud
        scene={state.scene}
        world={state.world}
        step={state.current}
        waiting={state.waiting}
        deciding={state.deciding}
        onOpenLog={() => setLogOpen(true)}
      />

      {state.deciding && !state.typing && !state.busy && !state.error && !logOpen && state.current && (
        <ChoiceMenu
          choices={state.current.next_choices}
          onPick={game.chooseOption}
          onSubmitCustom={game.submitFreeText}
          onFreeText={() => game.openFreeText(true)}
        />
      )}

      {state.typing && !state.busy && !state.error && (
        <FreeTextInput
          onSubmit={game.submitFreeText}
          onCancel={() => game.openFreeText(false)}
        />
      )}

      {state.phase === "ended" && <EndingOverlay onBack={game.backToMenu} />}
      {state.error && (
        <GenerationErrorModal message={state.error.message} onRetry={game.retry} onBack={game.backToMenu} />
      )}

      <StoryLog
        open={logOpen}
        onClose={() => setLogOpen(false)}
        history={state.history}
        world={state.world}
        playerName={state.profile.name}
      />
    </StageFrame>
  );
}

/** `label decalove_intro`: three lines over the void, click-advanced. */
function Intro({ onDone }: { onDone: () => void }) {
  const [index, setIndex] = useState(0);
  const typed = useTypewriter(INTRO[index] ?? "");

  return (
    <div
      className="absolute inset-0 cursor-pointer bg-vn-void"
      onClick={() => {
        if (!typed.done) {
          typed.complete();
          return;
        }
        if (index + 1 >= INTRO.length) onDone();
        else setIndex(index + 1);
      }}
    >
      <DialogueBox
        speaker={null}
        speakerColor={null}
        text={typed.shown}
        showAdvanceHint={typed.done}
      />
    </div>
  );
}

function Booting() {
  return (
    <div className="absolute inset-0 flex items-center justify-center bg-vn-void">
      <span className="text-[22px] text-vn-idle">Reaching the story engine…</span>
    </div>
  );
}
