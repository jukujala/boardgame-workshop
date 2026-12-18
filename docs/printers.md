# Printers

Where `cardkit export` can send a game to be printed, and what each printer
makes besides cards.

## Export targets

| Target | Output | For |
|---|---|---|
| `pdf` | A4 sheets with crop marks, from the `print` target | Print and cut at home |
| `tts` | Deck sheets of raw faces | Tabletop Simulator |
| `rulebook` | `rules.md` as PDF | Any printer, or reading |
| `tgc` | Product images, and upload by API | The Game Crafter |
| `printenbind` | PDF/X-1a, fronts file plus one back page | Print&Bind |
| `mbprint` | PDF/X-1a, front and back pages alternating | MB Print |
| `mpc` | One PNG per card plus `back.png` | MakePlayingCards |

## Printers

| | The Game Crafter | Print&Bind | MB Print | MakePlayingCards |
|---|---|---|---|---|
| Target | `tgc` | `printenbind` | `mbprint` | `mpc` |
| Site | [thegamecrafter.com](https://www.thegamecrafter.com/) | [printenbind.nl](https://www.printenbind.nl/en/card/card-deck) | [mbprint.pl](https://mbprint.pl/en/produkt/custom-game-cards-printing/) | [makeplayingcards.com](https://www.makeplayingcards.com/) |
| Prints in | USA | Netherlands | Poland | China (company in Hong Kong) |
| Import charges into the EU | Duties and VAT, collected by the courier or at checkout | None (EU) | None (EU) | None with Standard shipping, as their site says |
| Card sizes | Fixed products (mini, poker, square, ...) | Poker sizes, or custom 50–100 x 50–60 mm | Many fixed sizes and custom | Many fixed sizes |
| Smallest order | 1 game | 1 deck | 1 deck | 1 deck; decks come in steps (e.g. 18 cards) |
| Tokens | Wooden and cardboard parts | Not offered with card decks | Printed cardboard tokens, per sheet; no wooden parts | Clay chips only; no wooden or punch-out parts |
| Box | Tuck and two-piece boxes, from 1 | Not offered with card decks | Two-piece box from 10, card box from 100 | Tuck box from 1, rigid box |
| How files get there | API: `cardkit export tgc --upload` | Order form upload | Order form upload; they check files and send a payment link | Their online editor, card by card or with its autofill |
| Files | PNG per card, 300 DPI, 1/8 in bleed | PDF/X-1a, Fogra39L, 3 mm bleed | PDF, Fogra39, 3 mm bleed, front and back alternating | JPG or PNG, 300 DPI or more, 1/8 in bleed |
| Guide | [docs/tgc.md](tgc.md) | Order form's submission conditions | [File instructions](https://mbprint.pl/en/instruction/cards/) | [File help](https://www.makeplayingcards.com/help-file.aspx) |

cardkit exports cards only. Tokens, boards and boxes are ordered by hand, and
a box needs its own artwork.
