# DecaLove desktop

The desktop app is a local-first visual novel player. It plays offline out of the box,
with no account, API key, Docker, MongoDB, MinIO or Redis. Language models, voices and
images are optional. Each one can run on this computer or with a cloud provider you
choose. This document covers how the app is built and how to run, test and release it.
The product requirements are in [PRD_LOCAL_FIRST_DESKTOP_VN.md](PRD_LOCAL_FIRST_DESKTOP_VN.md).

```
desktop/     PySide6 window: library, player, saves, settings, diagnostics
engine/      the engine sidecar: SQLite, providers, privacy guard, IPC server
shared/      the IPC contract and paths, imported by both sides
packaging/   PyInstaller spec and the packaged-build smoke test
api/app/     the story engine (Director, Narrative Agent, Validator, memory), reused as is
```

## Architecture

There are two processes and one binary.

- **The UI** (`python -m desktop`, or `DecaLove`) is the window. Widgets never import
  engine code. They call the engine only through `desktop/bridge.py`, which sends
  JSON-RPC over a local socket and passes every reply back to the GUI thread through a
  queued Qt signal. No engine call blocks the window.
- **The engine** (`python -m engine`, or `DecaLove --engine`) owns all state. It builds
  the existing story engine (`app.runtime.build_runtime`) on desktop backends through the
  `RuntimeOverrides` seam: SQLite repositories, a local asset store, and the providers the
  player configured. The engine never imports Qt.

The UI starts the engine with a clean environment, so inherited API keys and cloud
settings do not reach it. It writes a random per-launch secret on the engine's stdin. The
engine answers with one JSON line saying where to connect. stdin stays open. When the UI
exits or crashes, the pipe closes and the engine shuts down, so no orphan lingers. If the
engine crashes, the window shows a banner with **Restart the engine**. After a restart it
reopens the story where the player was.

As in the web app, the engine owns relationships, world state and endings. Model output
is a proposal: it is validated before it is queued, and its effects apply only when it is
delivered.

### IPC contract (`shared/contracts/protocol.py`)

- JSON-RPC 2.0, one UTF-8 JSON message per line. Every message carries
  `protocol_version: 1`. Any other version gets `UNSUPPORTED_VERSION`.
- The transport is a Unix domain socket in a private (0700) directory. Windows uses
  `127.0.0.1` on an ephemeral port. Nothing listens on a network interface.
- The first request on a connection must be `session.hello` with the secret. It is
  compared in constant time. A wrong secret, or any other first request, closes the
  connection. A connection that sends no hello within 5 seconds is dropped.
- Every method's params are validated against a strict schema: unknown fields are
  refused. Messages over 8 MiB close the connection. More than 32 requests in flight on
  one connection get `BUSY`.
- To cancel, send `$/cancel {"id": ...}`. The request answers `CANCELLED` and commits
  nothing.
- The engine pushes three events: `generation.progress` (real status changes, never a
  fake percentage), `provider.health` and `engine.notice`.
- Deleting a story or a save needs `confirm: true` in the params.
- Unexpected errors return a generic message. The details go only to the engine log.

### Reading position and batches

The engine delivers steps in batches that run ahead of the reader. A batch can contain a
decision, followed by its tail: the lines that play after the answer while the response
is written. The UI therefore tells the engine what the player has read (`game.mark_read`).
`game.resume` returns the unread lines and any decision the player saw but has not
answered, so a relaunch, a crash or a loaded save resumes on the exact line. While a
decision is open, `game.next_batch` offers that decision again. The story never runs on
without the player's answer. `desktop/playback.py` holds this ordering without Qt and is
tested against the real engine.

## Data

Stories, settings and art live in the OS application-data folder, never in the install
folder:

- macOS: `~/Library/Application Support/DecaLove`
- Windows: `%APPDATA%\DecaLove`
- Linux: `$XDG_DATA_HOME/DecaLove`, or `~/.local/share/DecaLove` when that is unset

`DECALOVE_DATA_DIR` or `--data-dir` overrides the location. The folder is owner-only
(0700) and is laid out as `config/`, `database/`, `saves/`, `assets/{characters,
backgrounds,cgs,audio,generated}`, `cache/{llm,tts,images}`, `backups/` and `logs/`.

- **SQLite** uses WAL with `synchronous=FULL`, and all access runs on one thread. Steps
  are stored one row per step. Delivered steps are never rewritten, so a 3,000-step story
  costs the same to save as a new one.
- Schema migrations are versioned. Before a migration, the old database is copied to
  `backups/`. Data written by a newer version is refused with a clear message.
- Before an unsafe write, the engine checks free disk space and refuses when the disk is
  nearly full (under 200 MB). Autosave is skipped with a notice and never deletes manual
  saves.
- **Saves** are unlimited manual slots, plus one rolling quick slot and one rolling auto
  slot per story. Loading a save first keeps the current position as **Before loading**.
- **Export/import** uses `.dlstory` zip files: the story's rows, its generated art and a
  manifest. Imported files are untrusted. Before anything is written, every record is
  validated as the engine will read it. Unexpected file names (path traversal), columns
  that are not the table's own, and rows that name another story are refused. Imported
  art is stored under a path the engine chooses, must actually be an image, and never
  replaces art already in the library or its shared cache. An import keeps the story's id when the story is
  new to this computer. A story that is already here is imported as an independent copy,
  and its game-derived ids are derived again.
- **Your own art** can go in `assets/backgrounds/<location>.png` and
  `assets/characters/<id>_<expression>.png` (or `<id>.png`). Without art, the player draws
  placeholders in each place's and character's palette. A story never waits for art.

## Providers and privacy

There are three independent domains: the story model (LLM), voices (TTS) and images.
Each has its own endpoint, model, key, timeout and test button.

| Domain | Works with |
|---|---|
| LLM | Any OpenAI-compatible chat API: Ollama, LM Studio, llama.cpp server (local), and OpenRouter, OpenAI and others (cloud). Primary, optional fallback, and an explicit cloud-fallback switch. Structured output is negotiated in this order: strict JSON schema, then JSON mode, then a schema in the prompt. The engine validates every answer. |
| TTS | OpenAI-compatible `/audio/speech`: Kokoro-FastAPI, openedai-speech, LocalAI, OpenAI. Each character can have its own voice. Audio is cached. |
| Images | AUTOMATIC1111/Forge (`--api`), OpenAI images, OpenRouter. Draft, standard and high quality. A placeholder is used on failure. |

With the LLM off, which is the default, the authored scripted narrator writes the story.
When a configured model fails, the engine falls back to that narrator, so play is never
blocked. Failures are classified as auth, rate-limited, unavailable/timeout, malformed or
privacy, and the diagnostics page shows which one occurred.

**Local-only is enforced at the network boundary**, not just shown in the UI. Every
provider's HTTP client is built on `engine/netguard.py`'s `GuardedTransport`. Before any
connection, it checks these rules:

- The destination is classified by resolved address. Loopback, private and link-local
  addresses are local; anything else, including an unresolvable host, is cloud.
- In local-only mode, cloud destinations are refused.
- In every mode, only the endpoints the player configured for that domain are allowed.
- Cloud destinations must use HTTPS. TLS verification is never turned off.
- A budget hard stop refuses cloud requests once the monthly budget is used up.

Cloud stays off at the boundary until the player has accepted the disclosure of what
cloud providers receive. **Providers and logs → Verify local-only** reports which
endpoints could send data out, and runs the guard against a cloud host without any
network traffic. There is no telemetry.

API keys are stored in the OS credential store (Keychain, Credential Manager, Secret
Service) through `keyring`. Where none is available, they go in an owner-only file, and
Settings says so. Keys are never written to `settings.json`, never returned over IPC,
redacted from logs (by value and by `sk-…`/`Bearer` shape) and never exported.

Usage records provider-reported tokens per endpoint and location. A cost appears only
when you enter a price, and it is labelled an estimate. You can set a soft budget, a
warning threshold and an optional hard stop.

**No artificial limits.** There is no story-length, chapter, playtime, turn or save-slot
cap. Endings are allowed once a story earns one, no earlier than a configurable minimum.
The **Endless** setting never ends a story. After an ending, **New Game+** starts a fresh
story with the same player.

## The window

- **Library**: search, sort (last played, title, created), pin, archive, rename, export,
  import and confirmed delete. Each card shows the world, last played, playtime, lines read
  and saves.
- **New game**: name, pronouns, tone, route and romance focus. The authored opening plays
  at once, with no model needed.
- **Player**: scene, sprites and expressions, dialogue with a typing effect, choices,
  free-text actions, backlog, quick save and load, auto, skip (read lines only, by
  default), voice playback and a hidden-by-default relationship panel. A persistent
  ● Local / ☁ Cloud indicator and an unobtrusive generation status are always shown.
- **Keys**:
  - Space or Enter: next line
  - 1–9: choose
  - H: backlog
  - F5 / F9: quick save / quick load
  - A: auto
  - S: skip
  - V: voice
  - R: relationship panel
  - Esc: library
  - F1: show this list
- **Settings**: privacy mode and presets (local-first, hybrid, cloud-first), each provider
  domain, budget, story options, display options and **Local model setup**. Display
  options are text speed, font size, high contrast, reduced motion, text-only, auto pause,
  skip-read and voice volume.
- **Providers and logs**: engine health, provider status and recent refusals, usage, the
  local-only check, a database integrity check, the engine log and **Open data folder**.

Strings go through `tr()`, and controls have accessible names, so the UI is ready for
localisation and screen readers.

**Binding: PySide6 (LGPL-3.0)**, chosen once for the whole app. PyQt is never imported.
The packaged app ships Qt as shared libraries, which LGPL allows for distribution with
proprietary or permissive code. Users may replace those libraries. Keep the Qt licence
notices with any redistribution.

## Run from source

Use Python 3.12.

```bash
python3.12 -m venv desktop/.venv
desktop/.venv/bin/pip install -r desktop/requirements-build.txt
desktop/.venv/bin/python -m desktop                  # the window; starts the engine itself
desktop/.venv/bin/python -m desktop --data-dir /tmp/decalove-test
```

## Tests

```bash
desktop/.venv/bin/python -m pytest -q                # engine, IPC, launcher, playback and UI (offscreen)
DECALOVE_SOAK_STEPS=3000 desktop/.venv/bin/python -m pytest -q -k multi_thousand   # long soak
cd api && .venv/bin/python -m pytest -q              # the story engine's own suite
```

- `engine/tests` covers:
  - the IPC contract (auth, version, schema, size, cancellation, back-pressure)
  - offline play, resume, saves, export/import and path traversal
  - the privacy guard, with a mock transport
  - provider failure classification
  - a 240-step soak with restarts
- `desktop/tests` covers:
  - the real sidecar process: quit and relaunch, crash recovery, scrubbed environment, a
    newer-schema refusal
  - the playback order
  - an offscreen window: new game → choice → save → library, and engine crash → restart

The 3,000-step soak restarts every 25 turns. It took about 70 s on an M-series Mac.

## Packaging and releases

```bash
desktop/.venv/bin/pyinstaller packaging/decalove.spec --noconfirm
python packaging/smoke.py dist/DecaLove.app/Contents/MacOS/DecaLove      # or dist/DecaLove/DecaLove(.exe)
```

The spec builds one folder with one binary: `DecaLove`, plus `DecaLove.app` on macOS. The
binary is both the window and, with `--engine`, the sidecar. `packaging/smoke.py` runs the
packaged binary the same way the window does, then plays to the opening choice and
answers it.

`.github/workflows/release.yml` runs when a `v*` tag is pushed:

1. The story-engine and desktop suites run on Ubuntu.
2. Windows, macOS (arm64) and Linux builds are made with PyInstaller. Each is
   smoke-tested and archived. The macOS archive is made with `ditto`, which keeps the Qt
   framework symlinks.
3. One job publishes a GitHub release with the archives and `SHA256SUMS.txt`.

Tags with a hyphen (`v0.2.0-rc1`) publish a pre-release. The version is stamped from the
tag.

```bash
git tag v0.1.0 && git push origin v0.1.0
```

Large models are never bundled or downloaded by the app. Players install the local
servers and models they want. Those models' licences apply, as do the hardware,
electricity and storage they use.

## Not done yet

These items are deliberately left out of this version, or not yet verified:

- **Code signing, notarisation and an update channel.** Release builds are unsigned, so
  SmartScreen and Gatekeeper warn on first launch. There is no auto-update.
- **Release coverage.** Builds are made for macOS arm64 only (no Intel build), Windows
  x86_64 and Linux x86_64. The release job needs all three builds, so if one OS fails,
  nothing is published.
- **CI on real runners.** The release workflow has been parsed but not yet run. The
  Windows windowed binary's stdio pipe handling has a fallback (`_ensure_stdio`) that has
  not been exercised on Windows. Its smoke step is the check.
- **Image adapters:** Diffusers (in-process SDXL) and ComfyUI are not wired for the
  desktop. A1111/Forge, OpenAI and OpenRouter are.
- **Streaming** of model output is not implemented. Turns arrive as validated batches.
  The player always has the tail or ambience to read while a turn is written.
- **Job queues.** There are no separate narrative, TTS and image queues with
  priorities. The narrative path never waits on media: voice requests are independent,
  and art is back-filled and falls back to placeholders. Explicit job queues with
  persisted state and deduplication for TTS and images are still to come.
- **Local model management.** There is no capability auto-detection beyond the
  connection test and structured-output step-down. There is no per-task routing beyond
  primary, fallback and the intent model. There is no in-app model download.
- **Interface.** There are no configurable shortcuts yet (the keys are fixed and listed
  under F1), no subtitles for voice, no CG gallery and no cover art on library cards.
- **Migration from the web stack.** Mongo-based story data is not migrated. Stories
  move between desktops through `.dlstory` export.
