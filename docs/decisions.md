# Decisions

The main design choices for boardgame-workshop, with the alternatives that were
rejected and why. For the overall design, see [design.md](design.md).

| Decision | Chosen | Rejected, and why |
|---|---|---|
| Build or adopt | Build a thin pipeline on standard web tooling | nanDECK, Squib: own DSLs and the coordinate-tuning loop we wanted to leave. Cider: closest in spirit (HTML + CSV) but a GUI app with no CLI, AGPL. Dextrous, Component.Studio, Tabletop Creator: layout lives in their cloud, not in git. AI "generate a game" tools: black box. |
| Card rendering | HTML/CSS templates, screenshot by headless Chromium (Playwright) | Pillow with a layout layer (writing a worse browser), SVG (poor text wrapping), Typst (weaker for layered image layouts, less known to agents). The backend is swappable per component (`backend:`). |
| Language | Python: Jinja2, Playwright, Pillow | TypeScript: better web tooling, but exporters and game simulators are more natural in Python. |
| Repo shape | Monorepo: `cardkit/` library and `games/<game>/` | Library repo plus a repo per game: extra friction while the library changes with every game. |
| Source of truth | The game folder: `rules.md`, `game.yaml`, CSV, templates, assets | Google Docs and Sheets: not diffable, not editable by an agent in the loop. |
| Card data | CSV with declared column types | YAML per card: better for long text, worse for scanning stats across cards. Guessing types per cell: a name "300" became a number and a misspelled empire rendered silently. |
| Code organisation | By component type: one folder holds a card's template, style and derived fields | By pipeline stage (pycards' assets / renderable card / render split): one change touched three files. |
| Raw card vs print | The raw card is the face edge to edge, nothing else. Each export target (Game Crafter, print-and-play, Tabletop Simulator) owns trim, bleed and safe zone, and fits the face with `raw`, `bleed` or `frame`. | Bleed and safe zone in the layout (the first implementation): positions became % of an inset box, the safe-zone check pushed elements inwards, and cards were forced into one product's shape. |
| Units | Positions in % of the face, sizes in `cqh` (% of face height) | Pixels: pycards had relative positions but pixel font and icon sizes, so a size change meant retuning everything. |
| Rule cards | Separate `rule-card` blocks in `rules.md`, next to the rule they summarise | Generated from the long rules: too long for a card. A separate CSV: drifts from the rules. |
| Rulebook | `rules.md` to PDF through Typst | Browser print CSS: weaker typography for long text. Pandoc and LaTeX: heavier install. |
| Assets | Registry in `assets.yaml` with a description per asset; a missing file renders as a placeholder box | A draft/final status: iteration ends with a commit, so the committed file is the state. GCS or Git LFS: not needed at current sizes (tens of MB). |
| Fonts | Bundled in the game folder (Tinos, SIL OFL 1.1, license included) | System installs: builds differ between machines. |
| Art prompts | Assembled in code from `style.md`, the asset's description and the card's fields | An LLM writing each prompt: not reproducible, and a style change would not reach every image. Style words in each description: a style change means editing every asset. |
| Art subject | The card's own fields (city, flavor); a description only where they are not visual enough | A description for every image: repeats the card, and drifts from it. |
| Art shape and size | Measured from the rendered card (the slot), with the print bleed | Set by hand per asset or kind: two assets of one kind can fill different shapes, and a layout change would need every value updated. |
| Image models | API backends (OpenAI, OpenRouter) plus a folder any tool can drop files into | One provider: models change fast. Subscriptions only: cardkit cannot hold a login, so they work through the drop folder. |
| Agent feedback | `cardkit check` (data, assets, templates, overflow, cut by edge), safe-zone warnings on bleed exports, `--json`, screenshots, `compare` and `diff` | Judging layout by eye: slow and misses regressions. |
