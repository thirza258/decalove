# The DecaLove Game Editor

A visual-novel editor in the web client at `#/editor`: scenes, characters, dialogue,
choices and variables, a story map, a live preview, builds for the web and for Ren'Py,
and an AI agent and MCP server that change a project only through reviewed tool calls.

It is separate from the AI-directed story at `#/play`. Nothing here touches that game's
engine, saves, opening or Ren'Py client.

```
frontend/src/editor/   the editor (lazy-loaded), its runtime and its tests
api/app/editor/        schema, validator, tools, storage, MCP, agent, builds, Ren'Py export
api/app/routes/editor.py   the REST and MCP endpoints, under /api/v1/editor
```

## Using it

`#/editor` lists the projects this browser has opened and starts new ones from ten
templates (blank, traditional VN, dating sim, mystery, kinetic novel, choice-based
adventure, horror, comedy, school life, RPG dialogue). Like a writing workspace, a project
is reached by its private link `#/editor?project=<id>`: whoever has the link can edit it.

The workspace has three panes:

- **Left** — scenes grouped by chapter (drag to reorder or move between chapters), the cast,
  assets (upload, search, categories), variables and templates.
- **Centre** — the **Scene** view (the stage as it looks at the selected event, and the event
  list), the **Story map** (drag cards; drag a port ● onto a scene to connect it; double-click
  a port to disconnect; Auto-layout, Fit, search, chapter focus) and **Routes** (endings,
  unreachable scenes, dead ends, broken links, loops, unfinished branches).
- **Right** — the **Inspector** for whatever is selected, and **DecaLove AI**.

Below: **Problems** (Project Health, refreshed on every save), **Activity** (everything agents,
the importer and DecaLove did) and a read-only **Timeline** of the open scene.

Writing dialogue is typing. In a line, **Enter** starts the next line with the other speaker of
the conversation, **Backspace** on an empty line removes it, ↑/↓ move between lines, and pasting
several `Name: text` lines turns them into dialogue (new names become characters). Drag a
character or a picture onto the stage or into the list and the right event is created; drag a
character on the stage to move them (it snaps to the five positions; hold Alt to place freely).

Saving is automatic. Every change is an undo point (⌘Z / ⌘⇧Z); edits are cached in the browser
until the server has them, and a crash offers the recovered version on reopening. A save that
finds the project changed elsewhere (another tab, or an agent with Edit permission) asks whether
to load the latest version or keep yours. An editor with no unsaved changes follows such changes
by itself.

| Keys | |
| --- | --- |
| ⌘/Ctrl S, Z, ⇧Z, F, P | save, undo, redo, search, play from the selection |
| N, C, B, A, K | new dialogue, choice, background, music, character (no text field focused) |
| Space, Delete, Esc | preview from the selection, delete the selected event, deselect |

**▶ Play** opens the preview: the real 1280×720 visual-novel screen, with a playtest panel to
edit variables, jump between scenes, see the route taken (and draw it on the story map) and
**Edit this**, which returns to the exact event on screen. Every event has **Play from here**.

## The project

`api/app/editor/schema.py` defines version 1 of the format; `frontend/src/editor/model.ts`
mirrors it. `frontend/src/editor/fixtures/sample-project.json` names every field of every kind
and both test suites check it, so the two cannot drift apart unnoticed.

- **Scenes** hold ordered **events**: `background`, `show`, `hide`, `dialogue`, `choice`,
  `condition`, `set`, `jump`, `call`, `return`, `music`, `sound`, `wait`, `ending`. A scene's
  `next` is where it goes after its last event. A choice option or condition branch without a
  target continues in the same scene.
- **Characters** have named expressions, each optionally a sprite asset.
- **Variables** are `boolean`, `integer`, `float`, `string` or `enum`. Conditions and effects are
  structured values (`{variableId, op, value}`), never expressions: nothing is ever evaluated.
- **Assets** are metadata; the bytes live in the asset store under `editor/assets/<sha256>`, so
  the same file uploaded twice is one asset. PNG, JPEG, WebP, GIF (8 MB) and MP3, OGG, WAV (10 MB),
  checked by their first bytes, served with `nosniff` and a sandbox CSP.
- **Notes** on scenes, events, options, characters and assets are for writers only: never shown
  to players and never exported into a build.

A project can be exported as a folder people can read and diff (`project.json`, `settings.json`,
`scenes/<id>.json`, `characters/<id>.json`, `variables.json`, `templates/`, `assets/<category>/`,
`assets/manifest.json`, a generated `routes/routes.json` and the whole story as `story.dlv`), and
imported back, or duplicated.

Project Health (`api/app/editor/validation.py`) reports, among others: no or missing start scene,
broken targets ("Choice "Talk to Bob" points to a deleted scene."), dead ends, unreachable scenes
and endings, loops with no way out, missing or wrong-kind assets, art the story asks for but does
not have yet, unknown variables and type mismatches, characters shown without a sprite, and
unused assets. The dashboard's completion figure is the share of scenes with content, a
deliberate way onward and no problems of their own.

## DecaLove Script

A plain-text way to write a scene. The document importer reads it, `project_import_script` writes
with it over MCP, and DecaLove AI answers in it. Anything unrecognised is narration, so ordinary
prose imports as a kinetic novel.

```
# Chapter 1                              chapter (the deepest heading level is a scene,
## School Gate {#gate}                   the one above it a chapter; an id is optional)
[bg school_gate fade]                    background by asset name — kept as a hint if none matches
[show alice happy left]                  far-left, left, center, right, far-right, or "at 0.3"; "flip"
[hide alice]   [music theme]   [music stop]   [sound bell]   [wait 1.5]
Alice (happy): You came!                 dialogue, with an optional expression
The bell rings somewhere above us.       narration; "> text" always narration
? What do you say?                       a choice …
* Wave back -> Classroom                 … an option leading to a scene (by name or id)
* Say nothing [if courage < 2] {courage += 1, met = true}
[set courage += 1]   [toggle met]   [if courage >= 3 and met -> Rooftop | Library]
[jump Rooftop]   [call Flashback]   [return]   [ending good: Together]
@next Classroom                          where the scene goes when it ends
```

New speakers become characters, new expressions are added to them, and new variables are
created with a type inferred from use. Labels such as `Note:` or `Time:`, and lines whose "name"
is ordinary lowercase prose, stay narration.

## Builds

**Build** validates (stopping on errors unless told not to), resolves assets (leaving out unused
ones when optimizing), packages and publishes:

- **Web** — a frozen release played at `#/game?build=<id>`. The link plays the build and never
  reveals the project: assets are served through the build, and notes, sources and templates are
  stripped. Debug builds keep the playtest panel.
- **Ren'Py** — a `.zip` with `game/script.rpy`, `game/decalove.rpy`, images and audio. Create a
  project in the Ren'Py launcher, copy the `game/` contents in, then Launch or Build Distributions.
  Labels, image tags and variables are rebuilt from `[a-z0-9_]`, all text goes through Ren'Py
  escaping, and missing art becomes Ren'Py placeholders.

## Connected knowledge

**MCP & Knowledge** connects folders (File System Access, in Chromium browsers; elsewhere a
folder snapshot) and documents (Markdown, text, JSON, YAML, CSV). They are read and indexed **in
the browser**; the project keeps only paths, sizes and fingerprints. That is enough to notice a
changed document on the next scan (connected folders are rescanned every 30 seconds) and to say
what it affects: "alice.md changed … may affect Alice's profile, 3 scenes, 12 dialogue lines".

Each document is marked as a story source, a character definition, world building, a location
list, asset metadata, or ignored (DecaLove suggests a role from the path and content). Story
documents import as scenes and character sheets as characters, through the same review as an AI
plan; re-importing a changed document updates the scenes it created instead of duplicating them.
Nothing is overwritten silently: **Review & sync** shows the diff, **Ignore** accepts the new
version without changing the game. For character sheets you choose which fields the document
owns (information, personality, dialogue style, expressions).

**Source of truth** says which side leads (documents, the project, or neither), and **Generate
documentation** writes a synopsis, cast, scene summaries, routes, variables, an asset manifest and
the script into `decalove-docs/` of a folder connected with write access, or downloads them.

**Privacy.** With *Local* context (the default) document text never leaves the device. With
*Cloud AI*, a request may include the most relevant excerpts (selected by search, plus any file
named in the request) after a confirmation listing every file.

## DecaLove AI

Ask in plain words — "Add a rainy-night scene after the rooftop conversation", "Create a bad
ending if the player never talks to Alice". The agent (`api/app/editor/agent.py`) sees the
project's index, the scenes the request is about and any excerpts you agreed to send, and
answers with a **change plan**: DecaLove Script for new content plus tool calls for targeted edits.
The plan is validated and dry-run against the project; calls that cannot apply are listed and
skipped, never fatal. Nothing changes until you **Review** (summary, story graph before and
after, every changed line, the operations — untick any to edit the plan — and validation) and
**Apply**. *Review story* asks for findings instead of changes.

Applied changes from the agent, the importer and MCP clients are recorded in **Change history**
with who made them, from which documents, and the exact before-images: **View diff**, **Undo**
(the latest) or **Revert** (any, warning when later edits would be discarded).

The agent uses the server's OpenRouter models with the same failover as the writing studio.
Without a key it says so; the importer, quick actions (broken references, unused assets, rename a
character, generate documentation) and every editor tool keep working.

## The MCP server

Each project can serve MCP at `/api/v1/editor/mcp/<token>` (Streamable HTTP, JSON responses;
no SDK). The author creates the address in **MCP & Knowledge**, and can replace it (the old one
stops working at once) or revoke it. With Claude Code:

```bash
claude mcp add --transport http decalove https://<your-host>/api/v1/editor/mcp/<token>
```

The token is not the project id. It reaches the MCP tools and nothing else, so an agent cannot
use the editor's own routes (save, apply, revert, settings) to step past its permission. What an
agent may do is the author's choice, made in the editor and never changeable by an agent:

| Permission | Reads | Changes |
| --- | --- | --- |
| Read | ✓ | refused (mutating tools are not even listed) |
| **Suggest** (default) | ✓, including its own pending changes | collected into one proposal per session, reviewed in the editor |
| Edit | ✓ | applied at once, each recorded and revertible; settings changes become proposals |
| Full | ✓ | applied at once, including title, start scene and text speed |

Tools (underscored names, because MCP clients prefix them): `project_get_info`,
`project_search`, `project_validate`, `project_preview` (a text playthrough), `project_get_script`,
`scene_list`, `scene_get`, `character_list`, `character_get`, `variable_list`, `asset_list`,
`asset_find`, `story_graph`, `story_analyze`, `template_list`; and `scene_create`, `scene_update`,
`scene_delete`, `scene_move`, `dialogue_create`, `dialogue_update`, `dialogue_delete`,
`event_create`, `event_update`, `event_delete`, `event_move`, `choice_create`, `choice_update`,
`choice_connect`, `character_create`, `character_update`, `character_delete`, `variable_create`,
`variable_update`, `variable_delete`, `asset_update`, `template_create`, `project_update` and
`project_import_script`. Resources: `decalove://guide`, `decalove://project/summary`,
`decalove://project/script`. Tool failures come back as results with `isError` so the agent can
correct itself; every call appears in the Activity drawer.

`EDITOR_MCP_ENABLED=False` turns the endpoints off. Requests carrying an `Origin` outside
`CORS_ORIGINS` are refused. Agents cannot upload files, change the permission, apply their own
proposals or reach any other project.

## Not built yet

From the editor brief, deliberately left for later: editable timeline keyframes, camera moves and
other animation beyond transitions and position; custom scripting (Lua); plugins; real-time
collaboration; a CG gallery and save/load configuration; consuming *external* MCP servers as
knowledge sources; customisable shortcuts; and Phase 4's general game systems (maps, inventory,
combat). The schema's `kind: "visual-novel"` and the tool registry are where those would attach.
