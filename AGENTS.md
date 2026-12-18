# boardgame-workshop

Board and card game prototypes as plain files, built by `cardkit` into
playtest material: PNG cards, print-and-play PDF, Tabletop Simulator sheets,
The Game Crafter uploads, and a rulebook PDF.

## Sources of truth

Everything about a game lives in `games/<game>/`. Edit these, never `build/`.

| File | Holds |
|---|---|
| `rules.md` | The rules as players read them. Also `> [!design]` notes (never printed) and ```` ```rule-card ```` blocks (become rule cards). |
| `game.yaml` | Manifest: every component, its face size, data file, column types, back and export targets; tokens too. |
| `data/*.csv` | One row per card design. Gameplay facts as typed values, plus card text. `id` is stable; `count` gives copies. |
| `components/<name>/template.html` | Card structure (Jinja2, extends `card.html`). |
| `components/<name>/style.css` | Card layout. |
| `components/<name>/card.py` | Optional `derive(card, game) -> dict` for display-only fields. |
| `theme.css` | Shared colours, fonts, helpers for all components. |
| `theme.js` | Optional game script (`script:` in game.yaml) with page hooks. |
| `assets/assets.yaml` | Every image and font by id, with a description. |
| `style.md` | Optional. How generated assets of each kind look: prose plus ```` ```art-style ```` blocks. |
| `engine.py` | Optional. The rules of `rules.md` as code, one rule set: `simulate()` and bots for `cardkit simulate`, `run_table()` for `cardkit table run` (see `games/imperion/engine.py`). |
| `setup.py` | Optional. `setup(table, game, by)`: the zones of a table game and how they start, for playtests. Optional `card_text`, `zone_summary` and `GROUPED_ZONES` make the table's text read like the physical table (`cardkit/table/render.py`; see the table view loop). |

When rules change, update `rules.md` first, then the CSVs and rule-card blocks
that depend on it, in the same change.

## Playtesting

For a playtest, read [the agent instructions](docs/AGENTS_playtesting.md)
for the relevant procedure, seat prompts, debrief and session files.
[Playtesting](docs/playtesting.md) explains how to choose a test.

## The Game Crafter

For deck setup and uploads, follow the [agent instructions](docs/AGENTS_tgc.md).
The [printing guide](docs/tgc.md) covers account setup, proofing and ordering.
[Printers](docs/printers.md) lists the other printers, their export targets and
what each one makes besides cards.

## Commands

```bash
uv run cardkit info imperion        # components, counts, placeholder assets
uv run cardkit check imperion       # validate; --json for machine-readable output
uv run cardkit build imperion       # raw PNGs, only changed cards; -c land_card --id 3 for one card
uv run cardkit compare imperion     # current cards vs <game>/reference/<component>/<id>.png, if present
uv run cardkit diff main imperion   # current cards vs the same game at another commit
uv run cardkit preview imperion     # live-reloading browser view (for the human)
uv run cardkit export all imperion  # pdf | tts | tgc | printenbind | mbprint | mpc | rulebook | all
uv run cardkit art prompt imperion land_sais      # assembled prompt, slot, request; --json
uv run cardkit art generate imperion land_sais -n 4 [--model X] [--final] [--note "less fog"]
uv run cardkit art sheet imperion [land_sais ...] # candidates inside the real cards
uv run cardkit art pick imperion land_sais 3      # post-steps, into assets/, provenance
uv run cardkit table new imperion --players 3      # create a table
uv run cardkit table view <table> --seat P1       # move, tokens, commit, reveal, note, log, replay
uv run cardkit table serve <table> --seat P1      # a person plays P1 in the browser; table wait blocks until a move
uv run cardkit table run <table> --bot P2=greedy   # engine.py referees: bots, people or agents decide
uv run cardkit simulate imperion -n 2000 --bots greedy,greedy,cheap  # engine.py, many games
uv run pytest
```

Setup once: `uv sync && uv run playwright install chromium`.

## The layout loop

When asked to change how a card looks:

1. Edit `style.css` (or `template.html`) of that component.
2. `uv run cardkit build <game> -c <component> --id <id>` and read the printed
   PNG path to look at the result. Check two or three cards with different
   text lengths, not just one.
3. When the request is to match a reference or an earlier version, measure
   with `cardkit compare` or `cardkit diff`, not by eye.
4. `uv run cardkit check <game>` must have 0 errors before you finish.

## The table view loop

When adding or changing a game's `setup.py`, before its first playtest:

1. `uv run cardkit table new <game> --players 3 --seed 1 --name view-check`.
2. Play a few rounds by hand with `cardkit table move/tokens` until a zone is
   busy (a full influence or tableau, a mixed pile). An opening view alone
   misses this: the zone that caused a miscount in Imperion's first game was
   empty at the start.
3. Read `cardkit table view view-check --seat P1`, then `--seat P2`. Can a
   player tell what each card is, read its icons, count the groups that
   matter and see any order that matters, without decoding ids? Are the other
   seat's private cards and counts still hidden?
4. Where the defaults fall short, add `card_text`, `zone_summary` or
   `GROUPED_ZONES` to `setup.py` (`cardkit/table/render.py` documents them).
   Describe and count only; no rules.
5. Delete the table: `rm -r work/table/<game>/view-check`.

## Raw cards and export targets

`cardkit build` renders the **raw card**: the face edge to edge, at the
`face` size in game.yaml, with no bleed, border or safe zone. Making it
printable is the job of an export target (`exports:` per component), which
fits the face with `raw`, `bleed` (re-render with bleed) or `frame` (put on
a border: scaled, or with `reflow: true` re-rendered in the border's inner
shape so the border is even). Safe-zone warnings come from `bleed` targets at export time.
Never add print margins to a layout to satisfy a printer.

## Layout conventions

- Everything goes in `.face`. Positions are fractions of the face, written as
  % (`top: 9.28%` = 0.0928 of the face height). Do not use px for positions
  or sizes, and do not express a correction as px: fold it into the %.
- Font and icon sizes in `cqh` (1cqh = 1% of face height), so the layout
  scales with the face.
- A `.layer` is absolutely positioned with `left/top/width/height` in % of its
  parent. Layers nest: a child's % are relative to its layer.
- `.at-center` makes left/top the centre point of the element, `.at-left` the
  middle of its left edge.
- Elements that should run past the face edge when printed with bleed:
  `.full-bleed`, or `.bleeds` with `left: calc(-1 * var(--bleed))` and so on.
  Anything else cut by the face edge is a `check` error.
- Game-specific page behaviour goes in a game script (`script:` in game.yaml)
  or a component's `script.js`, as a hook:
  `window.cardkitHooks = (window.cardkitHooks || []).concat([(card) => ...])`.
  Hooks run after text fitting, before the layout checks. Imperion's
  `theme.js` uses one for `.ink`, Pillow-style text centring that only
  exists to match the original cards; new games should not copy it.
- Text boxes get class `text` (checked for overflow) or `fit` (shrinks to fit,
  then checked). Layers holding plain text are checked for overflow too.
- `.center` (flex, both axes) and `.middle` (vertical only) align content.
- In templates: `{{ rich(card.x) }}` for one line or paragraph of card text,
  `{{ md(card.x) }}` for multi-paragraph text with lists, `{{ icon("id") }}`
  for one icon, `{{ asset("id") }}` for an image URL, `{{ qr(text) }}` for a
  QR code as SVG filling its (square) box. Inline icon size is
  `--icon-size` times the asset's `scale` (assets.yaml); `--icon-mid` sets how
  high the icon's centre sits above the text baseline.

## Card data

Declare every CSV column's type under `columns:` in game.yaml (text, int,
float, bool, enum, asset; `required: true`). Types are never guessed: an
undeclared column is text. Wrong types, unknown enum values and unknown
assets are errors that stop the build.

## Card text

Markdown plus `{asset_id}` for inline icons: `{farmer}{arrow} 2x {influence}`.
An unknown id is a build error that lists the valid ids.

## Assets

- Add the entry to `assets/assets.yaml` before using an id. `description`
  describes the image itself, for AI image generation. Art that belongs to one
  card (named in a CSV asset column) needs none: its subject comes from the
  card's fields through the `subject` template in `style.md`.
- An entry without a file renders as a labelled placeholder, so cards can be
  designed before art exists. There is no draft/final status: an asset is
  whatever file is committed.
- Images and fonts are committed to git. `build/` is not.

## Generated assets

`cardkit art` turns `style.md` + an asset's `description` + the card rows that
use it into a prompt, sends it to an image model, and puts candidates in
`work/art/<game>/<asset_id>/` (not committed). The design is in
`docs/design.md` ("Art generation") and the choices in `docs/decisions.md`.

- Style words go in `style.md`, never in `description`; `description` says what
  this one image shows. Each ```` ```art-style ```` block (one per asset kind)
  holds `prompt`, `composition`, `avoid`, a `subject` template filled from the
  card's columns (`"{city}, {empire}. {flavor}"`), `fields` that map a column's
  values to words for that template (`{empire}` to a colour name), `model`, `background`,
  `post` steps, `anchors` (accepted images sent as references) and an optional
  fallback `slot`. Format: `cardkit/art/style.py`.
- The slot (aspect and pixels) is measured from the elements that show the
  asset in the card pages, with the print bleed. Set `aspect` (or
  `size: {width, height}`) on the asset when uses disagree, no card uses it,
  or it is an inline text icon (its width only follows the current file). `art prompt` prints the slot and which rule gave it.
- Models are one line each in `cardkit/art/models.yaml`. Keys come from
  `OPENAI_API_KEY` / `OPENROUTER_API_KEY` in the environment or a git-ignored
  `.env` at the repo root. Never write a key into the repo.
- Manual route: any image dropped into the candidates folder is a candidate
  (named by its file stem), so a chat window or an image editor works too.
- Always review with `art sheet` before `art pick`. Pick edits the asset's
  `file:` in assets.yaml and records `assets/provenance.yaml`; `cardkit info`
  lists generated assets whose prompt (style, description or card fields)
  changed since.
- Generating costs money: use `--dry-run` to check what would be sent, and keep
  `-n` small while exploring.

## Code

- `cardkit/` is the shared library. Keep game-specific logic in the game folder
  (`card.py`, templates); add to `cardkit/` only what a second game would use.
- Data stays plain JSON-serialisable dicts. `build/json/<component>.json` holds
  the render dict of every card for inspection.
- Run `uv run pytest` after changing `cardkit/`.
- Add PR review comments to the PR, unless otherwise asked.
- Work in the main checkout, so changes show up at once in the user's preview
  and builds. Use a git worktree only when the user asks for one. Commit on a
  branch, not on main: `git switch -c <branch>` carries uncommitted changes
  along. Other agents may share the checkout: before switching branches, run
  `git status`, and ask the user if there are changes you didn't make. After
  merging, switch back to main and delete the branch.
- When a worktree is asked for: `git worktree add .worktrees/<branch> -b
  <branch> main` (the folder is git-ignored), then work and run commands
  there. Ignored files are not copied: `uv run` makes the worktree its own
  `.venv`, `build/` and `work/` start empty. Link `.env` (art API keys),
  `CLAUDE.local.md` and `AGENTS.override.md` from the main checkout as needed.
  A root `AGENTS.override.md` replaces this file for Codex, so have it
  instruct Codex to read the worktree's `AGENTS.md` and any local
  instructions. After merging, remove the worktree with `git worktree remove`
  and delete the branch.
- PRs are squash-merged, so each PR becomes one commit on main. Its message
  describes the final change, not the PR's history: a title line, why, then
  what changed. Never paste the PR's commit messages one after another, and
  leave out review rounds and fixes to code that main never had. Write the
  proposed message in the PR description under `## Squash message`, keep it
  current as the PR changes, and merge with exactly that message.
- Keep local main checkout and origin in sync after merging.

