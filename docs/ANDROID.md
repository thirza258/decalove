# DecaLove Android

A native Kotlin/Jetpack Compose client for the DecaLove story engine. The app is a
presentation and interaction layer only: the FastAPI backend remains the source of truth
for narrative generation, validation, relationships, memories, story progression and
endings.

```
android/app/src/main/java/com/decalove/app/
  core/          network, Room cache, DataStore, logging, result types
  data/          API DTOs, mappers, repository, cache, preferences
  domain/        models, authored opening, playback reducer, repository contract
  presentation/  home, library, new game, gameplay, characters, settings, about
  navigation/    Navigation Compose graph
  ui/            theme and visual-novel components
  di/            Hilt modules and qualifiers
  work/          cache cleanup
```

## Verified API contract

Every route below was read from the running FastAPI source in `api/app/routes/games.py`
and exercised by the backend tests (`api/tests/test_client_contract.py`,
`api/tests/test_game_flow.py`). The client does not assume a route or field from the
product brief when the implementation differs.

| Method | Route | Used for |
|---|---|---|
| `GET` | `/health` | Settings server check; reports storage, narrative, assets and image mode |
| `GET` | `/api/v1/worlds` | World, cast, locations, palettes, ambience, authored gallery copy |
| `POST` | `/api/v1/games` | New game. The server creates the authored opening immediately |
| `GET` | `/api/v1/games` | Story library IDs (limit 50) |
| `GET` | `/api/v1/games/{id}` | Save state, relationships, scene clock, queue depth, timestamps |
| `DELETE` | `/api/v1/games/{id}` | Delete a story with confirmation |
| `GET` | `/api/v1/games/{id}/steps/batch` | Buffered playback; long-poll via `wait_ms`; replay via `after_index` |
| `GET` | `/api/v1/games/{id}/steps/next` | Single-beat fallback; the client uses the batch endpoint |
| `POST` | `/api/v1/games/{id}/actions` | Free-text action; returns `202` with batch id and intent |
| `POST` | `/api/v1/games/{id}/choices` | Choice submission; returns `202` with batch id |
| `POST` | `/api/v1/games/{id}/skip` | Fast-forward the server cursor through the authored opening |
| `POST` | `/api/v1/games/{id}/generation/retry` | Explicit retry after a failed web story turn |
| `GET` | `/api/v1/assets/{id}/view` | Generated image bytes (via `AssetRef.url`) |
| `GET` | `/api/v1/static/images/{path}` | Authored background and sprite art |

### Additive backend fields used by the library and gallery

The Android client needs library metadata and authored character copy that the Ren'Py
client never showed. Both changes are optional fields with defaults, so existing web and
Ren'Py clients are untouched:

- `GameStateOut.total_steps`, `updated_at`, `last_played_at` — progress and sorting in
  the story library. Tests: `test_state_exposes_library_metadata_without_the_step_ledger`.
- `CharacterOut.personality`, `speech`, `likes`, `dislikes` — gallery copy. Secrets are
  deliberately not exposed. Test:
  `test_world_endpoint_gives_the_client_placeholder_palettes`.

## Playback protocol

The Android reducer is a port of `frontend/src/game/machine.ts`, which is the port of the
Ren'Py loop. The rules that matter:

1. **The server delivers, the client shows.** `GET /steps/batch` advances the server
   cursor and returns up to 20 steps. The client appends them to a local buffer and
   presents one beat per tap.
2. **One decision per ordinary run.** A blocking `choice`/`prompt` step opens the
   decision panel. The player may pick a backend-provided option or type an action. The
   202 response starts generation; the client then plays the buffered tail and prefetches
   the next batch.
3. **Long polling is control flow, not an error.** `pending` shows in-world ambience
   from the world payload, waits `retry_after_ms`, and polls again. It never shows a
   spinner over the story.
4. **`failed` is recoverable.** The client offers retry, which calls
   `/generation/retry`; the same turn is retried, not a substituted continuation.
5. **`ended` is terminal.** The ending step is presented once if returned; no choice is
   offered, and the save stays in the library.
6. **`after_index` protects against a lost response.** The client sends its highest
   received index. The backend replays `after_index+1..cursor` when `WEB_MODE` is on;
   document the deployment's mode if cross-device recovery matters.
7. **Request ids.** Every action/choice uses a UUID `request_id` saved in Room before the
   upload. Retry reuses it, and the backend returns the existing batch instead of
   applying a second turn.
8. **The authored opening is local.** New Game renders the same 20 authored steps as
   `frontend/src/game/opening.ts` and `game/decalove/60_static_opening.rpy`. The choice
   is server index 14; handoff is index 19. The client calls `/skip` at those points.
   Unit test: `OpeningTest`.

## Wiring and state

- **Network**: Retrofit + OkHttp + kotlinx.serialization. Paths are relative; a
  `ServerUrlInterceptor` rewrites them onto the configured `/api/v1/` base. `/health` is
  special-cased to the server root. Connection 15 s, read 40 s, call 45 s; the long poll
  asks the server for at most 4 s, so a slow successful poll cannot masquerade as an
  outage.
- **Server choice**: debug defaults to `http://10.0.2.2:8000/api/v1/` (Android emulator
  host). The URL can be changed in Settings in debug/staging. Release builds ignore
  runtime overrides and use `-PDECALOVE_API_BASE`.
- **Cache**: Room stores game summaries, fetched steps, history, read markers, pending
  submissions, a save snapshot and the world. Steps are written before the UI presents
  them, so a process death can replay what was delivered. The server's ledger remains
  authoritative.
- **Preferences**: DataStore stores display, motion, haptics, handedness and New Game
  defaults. No tokens or provider keys are stored.
- **Images**: Coil with disk and memory caches. Generated assets are fetched through the
  API's same-origin `/assets/{id}/view` proxy rather than following an object-store URL to
  another host; missing or unavailable assets fall back to authored static art, then to
  the palettes the world endpoint provides. A missing image never blocks playback.
- **Background work**: WorkManager prunes step caches older than 30 days and history
  older than 90 days. It does not generate story content.

## Missing backend capabilities (deliberately not faked on Android)

| Capability | Backend state | Android behaviour |
|---|---|---|
| Text-to-speech / character voices | No audio or TTS endpoint exists. The editor can store audio for authored projects, but the story engine exposes none. | No synthetic voices. The app does not create a second voice pipeline. Text gameplay is unaffected. A future shared backend `/audio` contract is required. |
| Accounts / authentication | Anonymous server-issued game IDs only. No account or token API. | No mobile-only account system, no invented login. The About screen explains the ownership limitation. |
| Story ownership / enumeration | `GET /games` is global and unauthenticated, and `GET /games/{id}` returns the save including the player's exact typed decisions. | The library uses this route to find games created by other clients, as the cross-client requirement asks. **Do not expose a shared deployment publicly without a shared ownership/authentication design.** This is an inherited backend gap, not something Android can safely invent. |
| Relationship history | Only current relationship axes and per-step deltas are exposed. | Gallery and in-game HUD show current authoritative values and the delta attached to the beat on screen. They do not reconstruct history. |
| Character memories | Not exposed to clients. | Not displayed. The backend remains the memory owner. |
| Playtime | Not tracked by the server. | Last-played timestamps are shown; playtime is omitted rather than fabricated. |
| Multiple worlds | The engine serves one authored world. | New Game reads `/worlds`; world selection will appear when the backend serves more than one. |
| Dialog voice/music/sound | No runtime audio route. | No audio dependencies or controls are shipped for a feature that cannot work. |

These are documented gaps, not client-side substitutions. The PRD's rule is preserved:
do not duplicate backend logic in Kotlin and do not invent a second source of truth.

## Build and run

Requirements: JDK 17, Android SDK platform 35 and build-tools 35.0.0.

```bash
cd android
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

The API must be reachable from the device. An emulator reaches the host at
`http://10.0.2.2:8000/api/v1/`; a physical device needs the host LAN address and a
debug build. A different local port can be baked into a debug build with
`-PDECALOVE_DEBUG_API_BASE=http://10.0.2.2:8001/api/v1/`. Debug and staging allow
cleartext for local development; the production network security config refuses it.

Run the offline test seams from `api/`:

```bash
cd api && .venv/bin/python -m pytest -q
```

Android checks:

```bash
cd android
./gradlew :app:testDebugUnitTest
./gradlew :app:assembleDebugAndroidTest   # compiles Compose UI tests
./gradlew :app:lintDebug
```

The instrumentation tests need a device or emulator:

```bash
./gradlew :app:connectedDebugAndroidTest
```

An optional live contract test creates and deletes one save on a real local API,
without requesting a model-generated batch:

```bash
DECALOVE_API_TEST_URL=http://127.0.0.1:8001/api/v1/ \
  ./gradlew :app:testDebugUnitTest
```

## Release

`.github/workflows/release.yml` builds the Android debug APK, signed release APK and AAB
on tags (`v*`) or manual dispatch and runs the unit tests first. The public GitHub
release receives only the signed release APK, AAB and `SHA256SUMS`; the debuggable APK is
kept as an internal workflow artifact because it permits cleartext development servers
and a runtime server override.

Repository configuration:

| Kind | Name | Purpose |
|---|---|---|
| Variable | `DECALOVE_API_BASE` | Production `https://host/api/v1/`; required |
| Secret | `ANDROID_KEYSTORE_BASE64` | Base64 of the release JKS |
| Secret | `ANDROID_KEYSTORE_PASSWORD` | Keystore password |
| Secret | `ANDROID_KEY_ALIAS` | Key alias |
| Secret | `ANDROID_KEY_PASSWORD` | Key password |

Local signing uses the same property names in `android/local.properties` or environment:
`DECALOVE_RELEASE_STORE_FILE`, `DECALOVE_RELEASE_STORE_PASSWORD`,
`DECALOVE_RELEASE_KEY_ALIAS`, `DECALOVE_RELEASE_KEY_PASSWORD`.

```bash
cd android
./gradlew :app:bundleRelease :app:assembleRelease \
  -PDECALOVE_API_BASE="https://api.example.com/api/v1/" \
  -PDECALOVE_VERSION_NAME="0.1.0" \
  -PDECALOVE_VERSION_CODE="1"
```

Without signing properties the release variant produces an unsigned artifact; the
workflow fails early instead of publishing one.

## Security and accessibility

- No provider keys, backend credentials or production secrets in the APK.
- HTTPS enforced in release; cleartext only in debug/staging overlays.
- Logging is status/URL only (BASIC) and never logs prose, player names or typed actions.
- Image URLs are constrained to HTTP(S); non-HTTP absolute values are treated as paths.
- Compose renders story text as plain text. No HTML from the server is interpreted.
- Duplicate choice/action taps are blocked in the client and idempotent on the server.
- High contrast, reduced motion, text-only mode, font scaling, dialogue opacity,
  haptics, left-handed controls, TalkBack descriptions and system display size are
  supported. The stage and dialogue expose semantic descriptions; the typewriter still
  announces the full line.
- Landscape and portrait layouts use the same stage proportions and keep controls
  reachable. Reading keeps the screen awake; leaving the game releases it.