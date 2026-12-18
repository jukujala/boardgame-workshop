# Design

Why boardgame-workshop is built the way it is. For how to use it, see
[AGENTS.md](../AGENTS.md).

## Goal

A fast, professional iteration loop for physical card and board games, with an
AI agent doing most of the editing: you say what should change, the agent edits
plain files, and you see the cards update. Not a black box that generates a game
from a prompt.

It replaces [pycards](https://github.com/jukujala/pycards) (2021), which worked
but had Python layout code with pixel coordinates, rules and data in Google
Docs and Sheets, and a slow edit-render-look loop.

## Decisions

The main choices and the alternatives rejected are in [decisions.md](decisions.md).

## Shape of the pipeline

```
CSV row --typed by game.yaml columns--> card dict --card.py (optional)--> render dict (JSON)
        --template.html + style.css--> card page (HTML) --Chromium--> raw PNG
        --export target: raw | bleed | frame--> TGC images, print PDF, TTS sheets
```

Every intermediate step is plain data or a file you can open: render dicts in
`build/json/`, card pages in `build/html/` (the preview shows these), PNGs in
`build/png/`.

### Inputs (the game folder, `games/<game>/`)

- **`game.yaml`**: the manifest; lists every component with its face size, data file, column types, back and export targets, plus tokens.
- **CSV row** (`data/*.csv`): one card design; a stable `id`, a `count` of copies, gameplay facts and card text.
- **`rules.md`**: the rules for players; its `rule-card` blocks are the rows of the rule card component.
- **`template.html`** (`components/<name>/`): the card's structure; Jinja2 that extends `card.html` and places layers on the face.
- **`style.css`** (`components/<name>/`): where those layers sit and how big they are, in % of the face and `cqh`.
- **`card.py`** (optional, `components/<name>/`): `derive(card, game)` adds display-only fields, such as "6." for power 6.
- **`theme.css`, `theme.js`** (optional): colours, fonts and page hooks shared by all components of the game.
- **`assets/assets.yaml`** and its files: every image and font by id; an id without a file renders as a labelled placeholder.
- **`style.md`** (optional): how generated art looks, one `art-style` block per kind of asset (art, icon, back); see "Art generation" below.
- **`setup.py`** (optional) defines the table's zones and starting deal. It can also describe cards and groups of cards for players.
- **`engine.py`** (optional) implements the rules in `rules.md` for live play and simulation, and defines the game's bots.

### Defaults from cardkit

- **`cardkit/templates/card.html`**: the base page every card extends; it sets the face size and holds the `.card > .face` structure.
- **`cardkit/templates/back_image.html`**: the default card back, the component's `back` asset covering the face and bleed; a component's own `back.html` replaces it.
- **`cardkit/static/card.css`**: layout helpers for all games (`.layer`, `.at-center`, `.full-bleed`, `.fit`, inline icons, ...).
- **`cardkit/static/card.js`**: runs in the card page; shrinks `.fit` text, runs game hooks, then checks overflow, edge cuts and the safe zone.
- Templates are looked up in the component folder first, then `games/<game>/templates/`, then cardkit; so a game can override any default by name.

### Steps

1. **Load and type** (`project.py`): read `game.yaml`, read each CSV row and convert its values by the declared column types. The result is the **card dict**: one row as typed values (`power: 6`, `bonus: null`). Wrong types and unknown enum values or assets are errors on that card.
2. **Derive** (`html.py`): `card.py`'s `derive()` adds display fields. The result is the **render dict**: the card dict plus derived fields, component, id and copies; all of them are in `build/json/<component>.json`.
3. **Page** (`html.py`): render `template.html` with the render dict into one HTML page per card (`build/html/<component>/<id>.html`), linking card.css, the asset CSS, `theme.css` and `style.css`. Card text is Markdown with `{icon}` references, turned into HTML here.
4. **Screenshot** (`browser.py`): headless Chromium opens each page, waits for `card.js` to fit text and check the layout, saves the **raw PNG** of the face (`build/png/`) and collects issues. Unchanged pages are skipped by a content hash.
5. **Export** (`export.py`): each export target fits the face for its use: `raw` as is, `bleed` re-renders the page with bleed around the face, `frame` puts it on a border, scaled uniformly or, with `reflow: true`, re-rendered in the shape inside the border. Then the targets are assembled: print-and-play PDF with crop marks, Tabletop Simulator sheets, Game Crafter images (and upload), files for card printers ([printers.md](printers.md)): one-card-per-page PDF/X-1a or one PNG per card.
6. **Rulebook** (`rules.py`): `rules.md` without design notes and rule-card blocks, converted to Typst, to PDF.

`cardkit check` runs steps 1 to 4 without saving PNGs and reports every issue; `compare` and `diff` compare raw PNGs with reference images or another commit.

## Art generation

`cardkit art` (`cardkit/art/`) makes the images that `assets.yaml` lists. It
sits beside the card pipeline and feeds it files; the cards do not know how an
image was made. The choices behind it are in [decisions.md](decisions.md), and
what worked for prompts in AGENTS.md ("Generated assets").

```
style.md block + asset description + fields of the card that uses it
        --> prompt (plain code, no LLM) --> image model, or a file dropped in by hand
        --> candidates in work/art/<game>/<asset>/ (not in git)
        --> contact sheet: each candidate rendered inside the real card
        --> pick: crop, resize, convert --> assets/ + assets/provenance.yaml
```

1. **Prompt** (`prompt.py`): the kind's style prompt, the asset's description and
   the `subject` template filled from the card row (`{city}, {empire}. {flavor}`).
   `fields` map a column to words, such as an empire to its card colour. The same
   inputs always give the same prompt; `art prompt` prints it.
2. **Slot** (`slot.py`): the shape and pixel size the image must fill, measured in
   Chromium from the elements that show the asset, with the print bleed. An
   asset can override the measurement with `aspect` or `size: {width, height}`
   in `assets.yaml`. For an inline icon, the page gives the height. The aspect
   can come from the asset or the kind's `slot` in `style.md`. That slot also
   supplies defaults for assets no card uses yet.
3. **Generate** (`models.py`, `models.yaml`): OpenAI and OpenRouter backends,
   one line of config per model. The request is the smallest resolution tier
   that covers the slot. Each candidate gets a sidecar JSON with the prompt,
   model, size and cost; `generate` prints the cost of the run and the total.
4. **Sheet** (`sheet.py`): a static page with every candidate in its card, next
   to the current file.
5. **Pick** (`post.py`, `work.py`): the kind's post-steps (crop, resize, convert;
   trim, pad and recolour for icons), the file into `assets/`, and its prompt
   hash, model and date into `provenance.yaml`. `cardkit info` lists assets
   whose prompt has changed since.

## Playtesting

The shared table (`cardkit/table/`) tracks cards, tokens and what each seat
can see. The referee decides which moves are legal. Keeping those jobs
separate lets a game reach the table as soon as it has a `setup.py`, while
the rules are still changing.

`cardkit table new` runs the game's setup with a seed. Each table lives in
`work/table/<game>/<name>/`. The header (`table.json`) records the seats,
seed and commit. Each command rebuilds the state from the setup and moves
recorded in `log.jsonl`. The same log drives the HTML replay.

Who plays and who referees are independent choices. Agents use seat views
in the CLI and people can play in the browser. A manual referee follows
`rules.md`. With an engine, `cardkit table run` calls the game's `run_table()`
to prompt players, apply the rules and handle scoring. Bots can fill seats.

Imperion uses the same rules for live play and simulation. Its engine can
replay decisions from a live game to resume between rounds. For repeated
games, `cardkit simulate` calls the engine's `simulate()` with bots and
aggregates the results. Using the same seed and player count reproduces
the opening deal at a live table, so a surprising result can be investigated
one decision at a time.

See [Playtesting methods and tools](playtesting.md) for choosing a test and
[the agent instructions](AGENTS_playtesting.md) for running one.
