# Imperion: art style

How generated art for Imperion looks. The prose is for people and agents; the
```` ```art-style ```` blocks are what `cardkit art` sends to an image model,
together with each asset's `description` in `assets/assets.yaml` and the card
fields named in `subject`. See AGENTS.md ("Generated assets").

## World

The eastern Mediterranean and the Near East in the 6th to 4th century BC: Egypt of the late
dynasties, the Greek city states and the Achaemenid Persian empire. Cities of
mud brick, limestone and painted temples; triremes and merchant ships; bronze
armour, chariots and cavalry.

Anachronisms to keep out: Roman arches and aqueducts, domes, minarets,
medieval castles, gunpowder, glass windows, and anything modern. Famous
monuments may be shown as they stood in their own time, whole and painted
rather than as ruins.

## Palette

The cards use the "Weathered fresco" empire colours in `theme.css`: Egypt
sandstone `#D7B97E`, Greece terracotta `#87574F`, Persia verdigris `#8DB2A8`,
neutral `#DAD5CB`. The art sits between two black rules on the empire colour.
The land-art prompt names that colour (`card_colour` below) and asks for colours
that sit well next to it, not for a painting in it.

## Land art

Impressionist paintings in a wide strip of the land card, about 2.8:1. There is
no composition line: with one ("wide panorama, landmark in the middle
distance") every land came out as the same distant view. Without it the model
paints a closer scene from the card's flavor text, which is more varied.

Land art has no `description` in `assets.yaml`: the card is the subject, and
the `subject` template below fills in its city, empire and flavor text.

```art-style
kind: art
prompt: Impressionist painting of an ancient Mediterranean or Near Eastern
  landscape in the 6th to 4th century BC.
  The image will be used as board game card art, shown between black lines on a
  card coloured {card_colour}. Use colours that go well with {card_colour}; the
  painting does not need to use that colour itself.
avoid: [text, lettering, signatures, frames, borders, vignettes, Roman arches, domes, minarets, medieval buildings, modern objects]
subject: "{city}, {empire}. {flavor}"
fields:
  card_colour: {from: empire, Egypt: sandstone, Greece: weathered terracotta red, Persia: pale verdigris green}
model: gpt-image-2.6-sunburst   # won the first comparison, 2026-12-11
post: [{crop: {position: 0.5}}, resize, {convert: webp}]
anchors: []
```

## Icons

Icons are not regenerated as a batch; one goes through the pipeline when it is
asked for. The current icons have their rounded square in the file. Icons shown
in card text are square unless the asset sets its own `aspect`.

```art-style
kind: icon
prompt: A simple bold board-game icon, flat black glyph on a plain white
  background, clear silhouette, readable at a small size.
avoid: [text, lettering, gradients, shadows, frames]
slot: {aspect: 1, width: 512}
post: [trim, {pad: 0.08}, {convert: png}]
```

## Card backs

```art-style
kind: back
prompt: Card back for a classical board game, a symmetric decorative pattern in
  the style of a Greek or Egyptian fresco, flat colours, no central text.
avoid: [text, lettering, logos, photographs]
post: [{crop: {position: 0.5}}, resize, {convert: png}]
```
