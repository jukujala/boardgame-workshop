# Blind read, 2026-12-12

Process: `docs/playtesting.md`. Questions and answer key:
`../blind-read-questions.md`. Rules at commit `7fd0216` (main).

Two fresh subagents, run in parallel:

- **Full**: the printed rulebook (`cardkit export rulebook`), no rule cards.
  Answers: `answers-full.md`.
- **Cards**: rule cards I to VII as rendered PNGs, no rulebook. Answers:
  `answers-cards.md`.

Both also had land cards 1 (Alexandria) and 3 (Heliopolis) and population
cards 6 (Persian roads) and 28 (Xerxes).

## Results

✓ correct, ~ correct but guessed or by the wrong reasoning, – not covered.
The status is the reader's own: stated, inferred or not covered.

| # | Question | Full | Cards |
|---|---|---|---|
| 1 | Three-player setup | ✓ stated | ✓ stated |
| 2 | Two- and four-player changes | ✓ stated | ✓ stated |
| 3 | Land piles, what is visible | ✓ inferred; looking through a pile not covered | ✓ stated; looking through a pile not covered |
| 4 | Steps of a round | ✓ stated | ✓ inferred (where diplomacy fits) |
| 5 | First player, rounds 1 and 2 | ✓ stated | – round 1 and clockwise not covered |
| 6 | Ranking with a tie and a diplomat | ✓ stated | ✓ stated |
| 7 | What each player takes, in order | ✓ (card's empire guessed from its name) | ✓ (card's empire guessed from name and colour) |
| 8 | Diplomat, empty pile | ~ not covered, guessed right | ~ not covered, guessed right |
| 9 | Diplomat bidder wins the round | ✓ inferred, unsure it is intended | ✓ inferred, unsure it is intended |
| 10 | Where played cards go | ✓ stated | ✓ stated |
| 11 | Farmer pair plus diplomat icon | ✓ inferred | ~ farmer pair stated; diplomat icon not covered, guessed right |
| 12 | Third and fourth farmer | ✓ inferred | ✓ inferred |
| 13 | Bonuses chain | ✓ inferred | ✓ inferred |
| 14 | Farmer pair, empty deck | ~ not covered, guessed right | ~ not covered, guessed right |
| 15 | Game length | ✓ inferred | ✓ inferred |
| 16 | Score example (8) | ~ 8, but Heliopolis read as one card per empire | ✓ 8, Heliopolis from card VII |
| 17 | A card in sets of two lands | ✓ (from the Alexandria example) | ✓ inferred, wants it stated |
| 18 | Tie for the win | ✓ stated | – not covered |

No reader gave a wrong final answer. Full: 15 ✓, 3 ~ (Q8, Q14, Q16).
Cards: 13 ✓, 3 ~ (Q8, Q11, Q14), 2 – (Q5, Q18).

## Gaps: neither material answers

- **Which empire a population card belongs to.** The cards carry no empire
  name, only a background colour, and no material says which colour is which
  empire. Both readers worked it out from card names ("Persian roads",
  "Xerxes"). This matters for diplomacy and for every land that scores
  empire sets.
- **Diplomat with an empty pile** (Q8) and **farmer pair with an empty deck**
  (Q14). Both readers guessed the designer's ruling, from "may spend" and
  from common sense.
- **Diplomat bidder who wins the round** (Q9). Both readers allowed it, and
  both flagged it as a possible exploit: bid a diplomat with a high card when
  others bid nothing, and take two lands for free.
- **Chaining** (Q13) and **every pair gives a bonus** (Q12): both inferred
  correctly from "every two cards" and "each new pair".
- **Where paid armies go**, and whether the token supply is limited.
- **Whether players may look through a land pile**, and how a pile is ordered.

## Misreadings

- **Heliopolis, full reader**: the rulebook has no symbol key, so the three
  blank card outlines meant nothing. The reader read them as one card from
  each empire. The total came out right by chance (with any three cards it
  would have been 9).
- **The star in a land's top corner**: both readers wondered whether it is
  the land's one point or a point on top of it.

## Cards vs rules

The rulebook has things the cards lack:

- First player in round 1, and play going clockwise (card II or III).
- No tie-breaker at the end (card VI).
- What a diplomat icon on a population card does (card V or VI).
- A population card counting again for other lands (card VI; the cards
  reader had to infer it).

The cards have one thing the rulebook lacks:

- The symbol key (card VII). Without it the full reader could not read
  Heliopolis and was unsure of the crown.

## Other reader notes

- Card VII shows empire colours for population cards (tan, dark red, teal)
  and different ones for lands (yellow, terracotta, blue), with no names. The
  cards reader found the mismatch confusing. The card faces do match: land and
  population cards share one colour per empire (`theme.css`). Only the land
  icon images (`egypt_land`, `greek_land`, `persian_land`) have their own,
  brighter colours, and no card uses them outside card VII.
- "Influence" means three things: the stack of won cards, the score, and the
  star icon. The rulebook's last phase says "this turn" where it means "this
  round".
- Can you bid armies and a diplomat together, or more than one diplomat?
  "Instead of armies" suggests not, but neither material says.
- "Nobles: any bonus above" leaves out the noble bonus itself. Readers took
  that as intended.

## Proposed fixes

For the designer to accept or reject; nothing here has been changed.

1. **Empire colour key**: name the empire next to each colour on card VII
   and in the rulebook, or print the empire on population cards. Recolour
   the three land icons to the empire colours in `theme.css`, or drop the
   land line from card VII, since no card uses those icons.
2. **Symbol key in the rulebook**: a short section like card VII, or a
   pointer to it.
3. **State the four rulings** that readers had to guess or were unsure of:
   empty pile keeps the diplomat, a winning diplomat bidder takes both
   lands, the farmer bonus gives nothing on an empty deck, bonuses chain.
   One line each.
4. **Cards**: add round 1's first player and clockwise play to card II, the
   diplomat icon to card V, "no tie-breaker" to card VI, and "a card counts
   again for other lands" to card VI.
5. **Smaller**: where paid armies go; that the star in a land's corner is
   its one point; "this turn" to "this round".
