# PRD — DecaLove Local-First Visual Novel Desktop

**Status:** Proposed  
**Target:** Windows, macOS, Linux  
**Desktop UI:** PyQt6 (or PySide6; choose one binding and standardise)  
**Runtime:** PyQt UI process + Python engine sidecar communicating over versioned IPC

## 1. Product Summary

DecaLove becomes a dedicated desktop visual novel application where players can start, customise, generate, save, replay, and continue long-running stories on their own computer.

The application supports three provider modes:

1. **Cloud:** Cloud LLM, cloud text-to-speech (TTS), and cloud image generation.
2. **Local:** Local LLM, local TTS, and local image generation.
3. **Hybrid:** Independently select a provider for each task. For example, local LLM + cloud TTS + local image generation.

The game must remain playable without an account, subscription, hosted DecaLove server, or network connection.

**Product promise:** Your stories live on your computer. Play for as long as you want, use the AI providers you choose, and keep playing when the internet is unavailable.

“Unlimited” means no artificial DecaLove limits on playtime, chapter count, story steps, or save slots. It does not mean cloud inference is free or that local hardware has infinite capacity. Cloud providers may enforce billing, quotas, and rate limits; local generation is bounded by hardware, storage, and model licences.

## 2. Repository Context and Direction

The current repository contains a FastAPI narrative engine, React client, Ren'Py client, agent-based story pipeline, local asset storage, cloud image generation, and optional local SDXL support. The current README does not describe a PyQt desktop client or a desktop IPC layer.

This PRD introduces PyQt and IPC as a new desktop application architecture. Preserve reusable story-engine capabilities—Director, Narrative Agent, Validator, character state, memory, quality checks, content/world registry, and asset abstractions—rather than rewriting them without evidence. The desktop MVP must not depend on the web client, Ren'Py runtime, hosted API, Docker, MongoDB, MinIO, or Redis.

## 3. Goals

- Deliver a polished native desktop visual novel player built with PyQt.
- Make local play the default; cloud services are optional and explicitly configured.
- Keep LLM, TTS, and image providers independently selectable.
- Support fully offline play, save/load, and long-running stories.
- Preserve the existing AI-directed narrative engine and deterministic state validation.
- Keep playback responsive while narrative, voice, and image generation run in background jobs.
- Store saves, story history, settings, and generated assets locally.
- Give players control over quality, latency, privacy, cost, model choice, and storage.
- Package the application so normal users do not need to install Python or Docker.

## 4. Non-Goals

- No general-purpose game editor, visual scripting suite, or Ren'Py replacement.
- No mandatory account, subscription, telemetry, cloud save, or central DecaLove service.
- No multiplayer.
- No promise of unlimited cloud API usage or free hosted generation.
- No execution of model-generated code, shell commands, or arbitrary operating-system actions.
- No requirement that every scene has generated art or voice; authored, cached, and placeholder assets are valid.

## 5. Desktop and IPC Architecture

### 5.1 Process responsibilities

**Desktop UI process:** PyQt application. Owns windows, navigation, rendering, user input, audio playback, settings, and application lifecycle.

**Engine process:** Python sidecar. Owns game orchestration, narrative agents, state transitions, provider adapters, asset jobs, persistence, validation, and background scheduling.

The engine must be independently testable and must not import PyQt. The UI must not directly mutate story state or call provider SDKs.

### 5.2 IPC transport and contract

Use a versioned JSON-RPC 2.0-style contract over a local-only socket. Prefer QLocalSocket/QLocalServer where supported; provide a loopback-only TCP transport with an ephemeral port and random per-launch credential as a fallback. A transport adapter must hide platform differences from the message contract.

Requirements:
- Request/response envelopes include protocol version, request ID, method, and validated parameters.
- Engine-to-UI notifications report job progress, playback events, provider health, and errors.
- Every command and event has a documented schema.
- Correlate responses to requests; support cancellation and timeouts.
- Stream progress for long-running jobs rather than blocking the UI.
- Enforce message-size limits, connection timeouts, and backpressure.
- Bind only to local interfaces; never expose the engine to the LAN by default.
- Authenticate the UI-to-engine connection with a per-launch secret and restrictive local permissions.
- Reject unsupported protocol versions and unknown commands with structured errors.
- Never log API keys, credentials, or private prompts by default.

Example request:

~~~json
{
  "jsonrpc": "2.0",
  "id": "req_123",
  "method": "game.submit_action",
  "params": {
    "game_id": "game_123",
    "action": {"type": "choice", "choice_id": "choice_2"}
  },
  "protocol_version": 1
}
~~~

Example event:

~~~json
{
  "jsonrpc": "2.0",
  "method": "generation.progress",
  "params": {
    "game_id": "game_123",
    "job_id": "job_123",
    "stage": "narrative",
    "status": "running",
    "progress": null
  },
  "protocol_version": 1
}
~~~

Progress may be indeterminate if a provider exposes no token-level progress. Never fabricate percentages.

### 5.3 Lifecycle and recovery

- UI starts the engine with a clean environment and per-session IPC credential.
- Engine reports protocol version, data directory, capabilities, and health.
- UI displays actionable startup failures.
- UI requests graceful shutdown; engine checkpoints jobs and closes storage.
- UI detects stale sockets and offers safe restart.
- In-progress generation is recoverable; only validated, delivered state is authoritative.
- Add schema migrations and compatibility checks before opening user data.

### 5.4 Suggested package boundaries

~~~text
desktop/
  app/                  # PyQt entry point and lifecycle
  ui/                   # screens, widgets, themes, accessibility
  ipc/                  # transport, client, schemas, event dispatch
  services/             # UI-facing application services
engine/
  runtime/              # orchestration and task scheduler
  domain/               # story, character, world and save models
  agents/               # director, narrative, memory, validator
  providers/llm/
  providers/tts/
  providers/image/
  assets/               # local asset catalogue and cache
  persistence/          # SQLite repositories and migrations
shared/contracts/       # versioned IPC and DTO schemas
tests/                  # contract, integration, desktop, engine
~~~

This is a target boundary, not a mandate to move every file immediately. Refactor incrementally behind stable interfaces.

## 6. Local-First Storage

### 6.1 Data directory

Use the OS application-data directory by default, with a configurable custom location. Keep user data outside the installation directory.

~~~text
DecaLove/
  config/
  database/decalove.sqlite3
  saves/<game-id>/
  assets/characters/
  assets/backgrounds/
  assets/cgs/
  assets/audio/
  models/manifests/
  cache/llm/
  cache/tts/
  cache/images/
  backups/
  logs/
~~~

### 6.2 Persistence requirements

- SQLite is the default embedded database; no database server is required.
- Use schema migrations, transactions, and crash-safe writes.
- Persist sessions, player profiles, world state, relationships, delivered steps, memories, choices, generation jobs, and asset references.
- Store large media files on disk; keep metadata, hashes, dimensions, duration, MIME type, and relative paths in SQLite.
- Use atomic save snapshots and manifests.
- Saves remain usable after provider or model changes.
- Provide integrity checks, recovery, backup, and restore.
- Never silently delete saves or generated assets during cleanup.
- Support portable story export/import, including referenced assets and validation.
- Allow exports to exclude regenerable cache data.

## 7. Provider Architecture: Cloud, Local, Hybrid

LLM, TTS, and image generation are independent provider domains. Do not couple them to one vendor or one global AI setting.

Each domain must expose provider selection, model/voice, endpoint, credential, parameters, timeout, concurrency, health check, optional fallback chain, and a clear local/cloud indicator.

Provide Cloud-first, Local-first, and Hybrid presets, but allow independent overrides.

### 7.1 LLM

**Cloud:** OpenRouter, OpenAI-compatible endpoints, direct adapters where useful, and configurable custom endpoints.

**Local:** Ollama, llama.cpp server, LM Studio-compatible endpoints, and optionally embedded inference in a later phase.

Requirements:
- Structured-output capability detection and validation.
- Streaming where supported, with non-streaming fallback.
- Timeouts, cancellation, bounded retries, and classified errors.
- Model capability profiles: context size, output limit, structured output, tools, and vision.
- Separate task routing for narrative, intent classification, summarisation, memory extraction, and quality review.
- A deterministic offline narrator remains available when no model is reachable.

### 7.2 TTS

**Cloud:** Adapters for common TTS APIs and compatible endpoints.

**Local:** Piper, Kokoro, supported Coqui/XTTS runtimes, and documented local HTTP TTS servers.

Requirements:
- Per-character voice assignment, language, and pronunciation hints.
- Voice preview, speaking-rate controls, volume, speed, play/pause/stop, and auto-play.
- Asynchronous generation and cache keyed by text, voice, model, and parameters.
- Dialogue highlighting synchronised to audio when timing metadata exists.
- Text-only fallback; TTS failure must never block story progression.
- Explicit control over sending dialogue to cloud TTS.

### 7.3 Image generation

**Cloud:** OpenRouter image models and direct image-generation APIs.

**Local:** Stable Diffusion/SDXL through Diffusers, ComfyUI API, and A1111-compatible API where practical.

Requirements:
- Separate asset types for sprites, expressions, backgrounds, CGs, and thumbnails.
- Character consistency profiles using stable descriptions, reference images, and seeds.
- Persist prompts, negative prompts, seed, model, dimensions, provider, and generation parameters.
- Separate, low-priority image queue.
- Cache and reuse generated assets.
- Authored or placeholder fallback.
- Image failure must never block dialogue.
- Player controls for enabling generation, quality, resolution, and cache size.

### 7.4 Fallback and privacy rules

Fallback is configured independently per task. For example, a local LLM failure may use cloud only if the player has explicitly enabled cloud fallback. Cloud TTS rate limits may fall back to local TTS, then text-only. Image failures may use cached art or placeholders.

**Never silently send content to a cloud provider in local-only mode.** Enforce this at the routing/network boundary, not merely in the UI. Every cloud fallback must be explicitly enabled and visible.

## 8. Unlimited Play and Narrative Runtime

### 8.1 No artificial limits

- No subscription gate or server-side entitlement check.
- No app-enforced cap on total story steps, chapters, playtime, or save slots.
- Do not force an ending at a fixed step count. Endings are narrative outcomes, not session termination.
- Support post-ending epilogues/continue mode or new routes/new game plus.
- Maintain performance on long histories with summaries, memory retrieval, and bounded prompt context.
- Provide user-controlled save retention and cache cleanup.

This is unlimited in product policy, not infinite computation. Cloud quotas, costs, local hardware, model licences, and disk space remain real constraints and must be disclosed.

### 8.2 Story generation guarantees

Preserve the existing architecture where practical:
- Deterministic Director plans scenes from committed state.
- Narrative model proposes beats, dialogue, choices, and bounded state changes.
- Validator checks schema, continuity, player agency, relationship deltas, cast, world rules, and decision-point invariants.
- Only delivered and validated beats commit authoritative state.
- Failed or speculative generations never mutate the save.
- Support traditional choices and natural-language player actions.
- Generate in background while the player reads already-available content.

### 8.3 Long-running story strategy

- Keep a complete event/step ledger.
- Maintain rolling summaries at chapter/arc boundaries.
- Retrieve relevant character memories and unresolved threads instead of injecting the entire history into each prompt.
- Separate immutable authored canon from mutable playthrough state.
- Make context and memory budgets configurable.
- Provide story-history diagnostics.
- Compaction must never delete the underlying event ledger.

### 8.4 Offline guarantee

With no internet and no local generative models, players can still start and play included authored worlds, make choices, use deterministic/scripted narrative fallback, save/load, view available art/audio, and access the library.

With local models configured, narrative, TTS, and image generation can run offline, subject to model/runtime and hardware availability.

## 9. PyQt Player UX

### 9.1 Navigation

- Home / Library.
- Continue Playing.
- New Game.
- Story Details.
- Save Manager.
- Settings.
- Provider and Model Status.
- Local Model Setup.
- Logs / Diagnostics.

Do not make the web writing studio or broad game editor primary desktop navigation. This product scope is the visual novel player.

### 9.2 Player screen

- Full scene/background area with character sprites and expressions.
- Dialogue panel and speaker name.
- Choice menu with keyboard and mouse navigation.
- Optional natural-language action input.
- Character voice playback and auto-play.
- Backlog/history.
- Quick save/load.
- Auto, skip-read, text speed, font size, and accessibility controls.
- Unobtrusive generation status.
- Optional relationship/status panel, hidden by default.

### 9.3 Library and new game

Library cards show cover, title, world, last played, playtime, and save status. Support search, sort, filter, pin, archive, and confirmed deletion.

New Game supports included worlds or guided premises; protagonist name, pronouns, tone, route preference, content boundaries, art style, and provider profile. The opening must be authored and playable immediately; do not require model generation before the first screen.

### 9.4 Accessibility

Keyboard-first navigation, configurable shortcuts, scalable fonts, high contrast, reduced animation, text-only mode, subtitles, volume controls, screen-reader labels, and localisation-ready strings.

## 10. Settings, Cost, and Privacy

### Provider settings
Separate LLM, TTS, and image settings. Include provider, endpoint, model, credential, parameters, timeout, concurrency, fallback chain, test connection, and capability report.

Store secrets in OS credential storage where available (Keychain, Credential Manager, Secret Service). Mask secrets in UI and redact them from logs and exports.

### Privacy
- Persistent local/cloud indicator in the player.
- Before first cloud use, explain what data is sent: story context, character descriptions, image prompts, or dialogue text for TTS.
- Local-only mode disables cloud endpoints and cloud fallbacks at the routing layer.
- No telemetry or analytics by default.
- Provide data-flow documentation and a “verify local-only” diagnostic.

### Cost
- Show provider-reported usage and cost when available; label estimates as estimates.
- Optional per-session/monthly soft budgets and warning thresholds.
- Optional hard stop for cloud requests.
- Do not imply local inference has zero electricity, storage, or hardware cost.

## 11. Background Jobs and Responsiveness

Use bounded independent queues:
- Narrative: highest priority.
- TTS: medium priority.
- Image generation: lower priority.
- Maintenance/indexing: lowest priority.

Support concurrency limits, cancellation, deduplication, idempotent job IDs, persisted job state, transient-error retries, backpressure, and queue limits. Pre-generation is optional and cost-aware; do not generate every branch by default. A slow image model must never block narrative generation.

## 12. Security and Reliability

- Treat provider responses as untrusted; validate all outputs before use.
- Never execute model-generated code or commands.
- Restrict file access to the DecaLove data directory except explicitly selected model/output paths.
- Prevent path traversal in imported archives and asset references.
- Protect IPC with local binding, random session credentials, schema validation, and message limits.
- Require TLS verification for cloud endpoints.
- No insecure TLS bypass in normal UI.
- Store secrets outside plain-text settings.
- Handle timeouts, rate limits, authentication errors, malformed outputs, missing models, OOM, and offline state.
- Support crash-safe writes and database backups.
- Support Windows, macOS, and Linux without requiring administrator privileges for normal play.
- Document third-party dependencies and model licences.

## 13. Migration and Reuse Strategy

1. Audit reusable domain models, Director, Narrative Agent, Validator, memory, quality, content registry, and asset interfaces.
2. Remove assumptions that remote FastAPI, MongoDB, MinIO, or Redis are mandatory for desktop sessions.
3. Introduce SQLite repositories and local filesystem assets as first-class defaults.
4. Wrap engine operations behind application services callable through IPC.
5. Keep FastAPI as an optional development/API adapter if useful, not a required runtime.
6. Keep web and Ren'Py clients out of desktop MVP acceptance criteria; avoid breaking them.
7. Add import/compatibility tooling for existing story data and assets where feasible.
8. Document data that cannot be migrated losslessly.

## 14. Phased Delivery

### Phase 0 — Architecture and IPC foundation
- Inventory modules and identify reusable engine code.
- Define domain DTOs and versioned IPC schemas.
- Choose PyQt6 vs PySide6 and document licence implications.
- Implement engine lifecycle, IPC handshake, health, logs, cancellation, and crash recovery.
- Add contract tests and minimal PyQt shell.

**Exit:** UI can start/stop engine, issue requests, receive events, recover after engine restart, and reject invalid messages.

### Phase 1 — Native offline VN MVP
- Implement SQLite repositories and local asset store.
- Implement library, new game, player, backlog, settings, save/load.
- Integrate one included authored world and deterministic offline narrator.
- Add keyboard controls, accessibility basics, and portable save export/import.
- Remove mandatory remote services from desktop launch path.

**Exit:** Clean install plays, saves, closes, reopens, and continues with network disabled and no API keys or external services.

### Phase 2 — Cloud LLM
- Add provider interfaces and OpenRouter/OpenAI-compatible adapters.
- Add credential storage, model selection, connection tests, structured-output validation, streaming, timeouts, and fallback controls.
- Integrate Director/Narrative/Validator.
- Add usage and estimated-cost visibility.

**Exit:** Configured cloud model supports long-running branching stories; network failure never corrupts saves.

### Phase 3 — Local LLM and hybrid routing
- Integrate Ollama and OpenAI-compatible local endpoints.
- Add capability detection and task-specific model routing.
- Enforce local-only and explicit cloud fallback.
- Add hybrid presets and provider health dashboard.

**Exit:** Narrative can run locally; providers can be independently selected; local-only mode makes no cloud requests.

### Phase 4 — TTS
- Add cloud and local TTS adapters.
- Add character voice profiles, preview, cache, playback controls, and text-only fallback.
- Add audio queue prioritisation and optional auto-play.

**Exit:** TTS can be enabled/disabled per story; failure never blocks reading or saving.

### Phase 5 — Image generation
- Add cloud adapters and local SDXL/Diffusers + ComfyUI adapters.
- Add character consistency profiles, seeds, metadata, caching, and queue.
- Add quality/resolution controls and placeholder fallback.

**Exit:** Media generates asynchronously, is reused across sessions, and failure never blocks gameplay.

### Phase 6 — Long-session robustness
- Add unlimited-step persistence, compaction, memory retrieval, and event-ledger diagnostics.
- Add backup/restore, portable story bundles, migration validation, and disk-space management.
- Add crash recovery and performance soak tests.

**Exit:** Automated multi-thousand-step playthrough survives restarts with intact state/history and no product-imposed story-length cap.

### Phase 7 — Release and distribution
- Package Windows, macOS, and Linux builds.
- Bundle lightweight dependencies; make large model downloads opt-in.
- Add signed releases where supported, update channel, diagnostics export, and install/uninstall tests.
- Publish privacy, provider, model licence, and troubleshooting documentation.

**Exit:** New user can install, launch, play offline, configure a provider, and update without manually setting up Python or Docker.

## 15. Functional Requirements and Priority

| ID | Requirement | Priority |
|---|---|---|
| DESK-001 | PyQt desktop shell and navigation | P0 |
| IPC-001 | Versioned authenticated local IPC | P0 |
| IPC-002 | Request correlation, events, cancellation, restart handling | P0 |
| GAME-001 | VN player: scene, sprites, dialogue, choices | P0 |
| GAME-002 | Natural-language action input | P1 |
| GAME-003 | No artificial story-step or forced-ending cap | P0 |
| SAVE-001 | SQLite persistence and crash-safe saves | P0 |
| SAVE-002 | Portable export/import and backups | P1 |
| OFF-001 | Fully playable authored offline mode | P0 |
| LLM-001 | Cloud LLM adapter and secure credentials | P1 |
| LLM-002 | Local LLM adapter | P1 |
| LLM-003 | Independent task routing and explicit fallback | P1 |
| TTS-001 | Cloud and local TTS with character voices | P2 |
| IMG-001 | Cloud and local image generation | P2 |
| ASSET-001 | Local asset cache and metadata | P0 |
| PRIV-001 | Local-only enforcement and cloud-use disclosure | P0 |
| COST-001 | Cloud usage visibility and optional budgets | P1 |
| PERF-001 | Non-blocking UI and independent job queues | P0 |
| REL-001 | Long-session recovery and soak tests | P1 |
| DIST-001 | Windows/macOS/Linux packaging | P1 |

## 16. Acceptance Test Matrix

### Offline
- Launch on a clean machine with network disabled.
- No API key, Docker, MongoDB, MinIO, Redis, or account exists.
- Start a story, make choices, save, exit, relaunch, and continue.
- Verify local-only mode makes no cloud requests.
- Missing local models produce a clear fallback, not a crash.

### IPC
- Invalid schema, stale ID, unsupported version, oversized message, and unauthenticated connection are rejected.
- Engine crash during generation leaves last committed state loadable.
- Cancellation abandons a job without committing unvalidated output.
- UI remains responsive during long requests.

### Providers
- LLM, TTS, and image providers configure independently.
- Local-only mode cannot invoke cloud fallback.
- Hybrid mode routes tasks to configured providers.
- Rate limits, timeouts, authentication errors, and malformed responses are handled distinctly.
- API keys never appear in logs or exports.

### Visual novel and media
- Choice and free-text actions produce valid scenes.
- Relationships and memories survive restart.
- TTS failure never prevents reading.
- Image failure never prevents scene progression.
- Cached media is reused after restart.
- Media queues cannot starve narrative jobs.

### Unlimited play
- Run a multi-thousand-step automated session.
- Restart at multiple points and verify state and ledger consistency.
- Summarisation never removes the underlying event history.
- No app-enforced chapter, playtime, turn, or save-slot subscription limit exists.
- Disk exhaustion is reported before unsafe writes; saves are never silently deleted.

## 17. Definition of Done

A feature is not complete merely because its screen or provider adapter exists. It is complete when UI, IPC contract, engine behaviour, persistence, and failure paths are integrated; automated tests cover success and failure; local-only privacy is tested at the network boundary; long-running operations are cancellable; user data survives restart and upgrade; and documentation explains setup, provider limitations, model licences, and troubleshooting.

## 18. Decisions That Must Remain Explicit

1. Choose PyQt6 or PySide6 once; do not mix bindings. Review licence obligations before distribution.
2. Use a transport abstraction and versioned IPC contract; UI widgets never call engine internals.
3. Local-first is a guarantee: no hidden cloud fallback, telemetry, account dependency, or remote save.
4. Unlimited play means no artificial caps; disclose real provider quotas and hardware/storage constraints.
5. Media is optional; TTS and image failures degrade independently.
6. The engine owns state: models propose, deterministic validation and delivery commit.
7. Preserve working code; refactor incrementally and retain existing narrative-engine regression coverage.
