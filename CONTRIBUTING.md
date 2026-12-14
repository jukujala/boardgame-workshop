# Contributing

Pull requests are welcome for `cardkit` and for new games.

## What to contribute

- **cardkit**: fixes and features that any game can use, such as export
  targets, layout helpers, table and playtest tools, simulation and art
  generation. Game-specific logic belongs in the game's own folder, not in
  `cardkit/`. For a larger change, open an issue first so we can agree on the
  approach.
- **New games**: add your game as a folder under `games/<your-game>/`. See
  "A game folder" in the [README](README.md) and use `games/imperion/` as
  the worked example.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run playwright install chromium
```

## Before you open a pull request

- `uv run pytest` passes. Add tests for a change to `cardkit/`.
- `uv run cardkit check <game>` reports 0 errors for every game you touched,
  and for `imperion` if you changed `cardkit/`.
- Follow the conventions in [AGENTS.md](AGENTS.md): edit the game's sources,
  never `build/`; positions in % of the face and font sizes in `cqh`; every
  CSV column typed in `game.yaml`; every asset listed in `assets.yaml`.
- Don't commit API keys, `.env`, `build/` or `work/`.
- Keep a pull request to one topic, and say what changed and why.

## Licence

`cardkit` and the rest of the repository are under the
[GPL-3.0](LICENSE). By contributing, you agree to license your contribution
under the licence of the part it changes.

A new game may carry its own `LICENSE` in its folder, as Imperion does. Without
one, it is under the repository's GPL-3.0. Include art, fonts or other assets
only if you have the right to share them under that licence, and record the
source and licence of any asset you didn't make.
