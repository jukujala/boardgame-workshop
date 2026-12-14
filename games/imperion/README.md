# Imperion: Rise to Power

**[Read the rules](rules.md)** for setup, turn order and scoring.
Edit `rules.md` first when changing how the game works. It also contains
design notes and the `rule-card` blocks that become quick-reference cards.

## Cards and artwork

- [game.yaml](game.yaml) lists components, card sizes, data types and export settings.
- [Land cards](data/land_cards.csv) and [population cards](data/population_cards.csv) hold card values and text, one design per row.
- [components/](components/) contains each card type’s templates and layouts.
  [theme.css](theme.css) defines shared styles and [theme.js](theme.js) centres text.
- [assets/](assets/) holds artwork, icons, card backs and fonts.
  [assets.yaml](assets/assets.yaml) maps asset IDs to files.
- [style.md](style.md) describes how to generate new artwork.

## Playtesting

- [setup.py](setup.py) sets up the table and formats what players see.
- [engine.py](engine.py) implements the rules and bots for simulations and table games.
- [playtests/](playtests/) collects session notes and results.

Cardkit writes generated cards and exports to `build/`. Make edits in the source files above.
