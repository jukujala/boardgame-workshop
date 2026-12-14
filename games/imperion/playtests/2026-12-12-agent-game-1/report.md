# Agent playtest 1: Imperion, three players

The first game on the table (`cardkit table`), following `docs/playtesting.md`.

## Setup

- **Players**: 3 seat agents (P1, P2, P3), one long-lived subagent each; the
  referee was the Claude Code session.
- **Mode**: players. Seats made every move themselves, including bonuses; the
  referee checked them and moved played cards to the pool at the end of each
  round.
- **Rules given to seats**: the printed rulebook only (`cardkit table rules
  imperion`), Clarifications included. No rule cards.
- **Table**: seed 1212, commit `0ac8c07`. `table.json` and `log.jsonl` are in
  this folder; `cardkit table replay games/imperion/playtests/2026-12-12-agent-game-1`
  rebuilds the replay page.
- Numbers like [93] are log moves (`cardkit table log <folder>`).

## Result

| Seat | Score | Lands | Land sets | Icons | Tokens |
|---|---|---|---|---|---|
| P2 | 12.5 | 7 | 5 | 0 | 0.5 |
| P1 | 10.5 | 4 | 5 | 0 | 1.5 |
| P3 | 9.5 | 3 | 3 | 2 | 1.5 |

Six rounds. P2 won rounds 1, 2 and 5, P3 round 3, P1 rounds 4 and 6. 14 of the
21 lands were taken: 6 as winner's lands, 8 with diplomats.

| Round | Bids (played card power) | Winner |
|---|---|---|
| 1 | all three a diplomat (P2 26, P3 23, P1 21) | P2 on card power |
| 2 | P2 2 armies (27), P1 2 armies (18), P3 diplomat (30) | P2 on card power |
| 3 | P3 3 armies (29), P2 diplomat (19), P1 diplomat (11) | P3 |
| 4 | P1 4 armies (16), P3 2 armies (15), P2 diplomat (20) | P1 |
| 5 | P2 3 armies (6), P1 2 armies (13), P3 2 armies (2) | P2 |
| 6 | P1 2 armies (12), P3 2 armies (4), P2 diplomat (5) | P1 on card power |

## Rules report

### Rulings the referee had to make

Each one is an open question for the designer; none is in the rulebook yet.

1. **Mixing a bid** [59]: a bid is armies or exactly one diplomat, never both.
   Ruled from "bid one diplomat instead of armies". Asked by P3 before play.
2. **Diplomat spend order** [70]: several diplomats spent on the same pile take
   lands in the round's ranking order. Came up in round 1 (P3 and P1 both on
   Egypt).
3. **Paid armies** [93]: go to the supply; losers' armies return to their
   reserve.
4. **Diplomat bids and ties** [61]: a diplomat ranks as 0 armies and ties with
   other 0 bids, broken by card power. Seats assumed this but asked.

### Questions the rulebook answers, but not where players looked

- **Which "card number" breaks ties** [58]: the power of the card played this
  round. "Higher card number" made P3 ask.
- **Influence icons** [60]: P2 could not tell which population cards carry
  one. The Clarifications explain `{influence}` only on land scoring rows.
- **Diplomat timing**: all three seats called it unclear that diplomats are
  spent after everyone takes a population card. The rulebook says it, in the
  Diplomacy section; seats wanted it in the round's phase list.
- **Game length**: only in the Clarifications; P1 suggested putting it in Setup.
- **The hand never scores**: P3 called this "the most important strategic fact
  in the game" and noted that the rules never say it plainly. Every hand card
  is played into a later pool.
- **The last round's played cards**: nothing says what happens to them (they
  just leave the game).

Not tested by this game: the star in a land's corner, looking through a land
pile, an empty land pile (Egypt ended with one card), an empty deck.

### Player mistakes

- **P2 counted 8 lands at scoring; it holds 7** [190]. Its claimed 13.5 was
  12.5. The winner was not affected. Asked afterwards, P2 said it wrote the 8
  "from a rough sense" without counting. Its view listed `influence:P2: 13
  cards` as one unordered list in which lands and population cards differ only
  by the `land_card:` / `population_card:` prefix. **Cause: the table, not the
  rules.** At a real table lands are square cards and sit apart at a glance;
  the text view hides that. Fix for the table (generic, not Imperion rules):
  group a zone's cards by component, with a count per component.
- No illegal or wrong moves otherwise. All bonuses (noble pair choosing the
  artisan bonus, soldier pair, artisan pair, farmer pair drawing from the deck,
  diplomat icons) were claimed correctly and at the right time. P1 and P3
  scored themselves exactly.

## Design observations

From the referee's view and the seats' feedback. For the designer to judge.

- **Diplomats are strong and always spent.** 8 diplomat bids, 8 lands. Every
  seat said spending is always right: a land is at least 1 point, a kept
  diplomat 0.5. Round 1 was three diplomat bids and three lands for nobody's
  armies. P2 won with 4 of its 7 lands from diplomats.
- **Losing bids are free.** Since losers keep their bid, P2 and P3 both
  reasoned that a maximum bid costs nothing unless it wins, and it improves the
  pick order. Late in the game bids became "all in or a diplomat".
- **Ties decide a lot.** Rounds 1, 2 and 6 were decided by card power. The
  high cards (26 to 30, all nobles) won every tie in rounds 1 to 3. P3 regretted
  playing its 30 and 29 early: its late tie-breakers were 15, 2 and 4, and it
  lost Corinth on a 2-2 tie.
- **Winners deny diplomat targets.** In rounds 2, 3 and 5 the winner took, as
  its winner's land, the land an opponent's diplomat would have taken. A real
  decision the rules create.
- **Forced steps.** The last round's play is forced (one card each), and the
  last pool pick is forced. P2 suggested a choice in the last round.
- **Scoring rows.** "Three of the same symbol" (Sardis) was hard to fill;
  Corinth's two points dominated the last round.
- **What seats found interesting**: which card to play (tie-breaker, diplomat
  target and next pool at once), diplomat against armies judged from the
  visible reserves, and land plus pool card chosen together for a set.

## Player feedback

Summaries of the four after-game answers. The rated questionnaire, with each
seat's scores and full answers, is in `ratings.md`.

**P1 (10.5)**: Unclear: diplomat timing and order, whether diplomat and 0 bids
tie, mixing bids, how losers are ordered, whether only new pairs give bonuses,
game length outside Setup. Interesting: pricing bids against visible reserves,
diplomat against armies, land plus card synergy. Flat: card choice (hand of
artisans), late picks, the diplomat spend. Would change: high cards deciding
ties, the diplomat's value, round count into Setup. Plan: cheap diplomat lands
early, then win outright with an army lead in rounds 4 and 6. Worked; lost
round 2 on a tie and misjudged P2's all-in in round 5.

**P2 (12.5, winner)**: Unclear: whether a diplomat winner keeps its diplomat
(only in Clarifications), diplomat order, what a noble pair may choose, the
last round's played cards, influence icons. Interesting: card choice as
tie-breaker and diplomat target, diplomat against armies, denying lands.
Forced: the diplomat spend, the last play and pick, all-in bids. Would change:
make diplomats and losing bids cost something, give the last round a choice,
rebalance the scoring rows. Plan: cheap diplomat lands plus high cards to win
ties early. Worked: 7 lands, 4 by diplomat.

**P3 (9.5)**: Unclear: which card breaks ties, mixing bids, diplomat timing,
that the hand never scores. Interesting: which card to play when, diplomat
against armies. Forced: all-in bids, picking last three times, the last card.
Would change: cheaper or rarer ties (fewer lands wins, or both pay), a small
cost for losing bids, the rulebook points above, Corinth's late weight. Plan:
diplomat lands early and empire sets; spent the two highest cards too early.

## Process

How the agent playtest itself went, measured from the seat transcripts.

- **Time**: about 11 minutes of wall clock for the whole game (setup to last
  move), 62 seat steps (one referee message to one reply). A step took 9 s on
  average (3 to 25 s); the seats were busy for 9.7 minutes in total, some of it
  in parallel during bids.
- **Effort per step**: 1 or 2 shell calls (usually `view`, then the move),
  about 1,400 output tokens. Half of the calls chained several table commands.
  No step showed long deliberation; the longest (25 s) was P3's last bid, an
  explicit calculation.
- **Context**: each seat grew from about 40k tokens (rules read once) to about
  75k by the end. The cost is in re-reading that context on every step, so the
  number of round trips matters more than how long agents think.
- **Discipline**: seats used only `table` commands, only as their own seat;
  no file reads, no views without `--seat`. They waited when told to, asked
  before guessing (7 questions before round 1, from P2 and P3; none after), and
  explained each
  move in one or two sentences as asked.
- **Play**: reasonable and goal-directed. Seats priced bids against the
  opponents' visible reserves and played cards, denied lands, planned sets
  across several lands, and kept a running score. One careless sum (P2's land
  count).
- **What would make it cheaper**: fewer round trips. Steps that do not
  interact can be merged: a pool pick and a diplomat on an uncontested pile, or
  forced plays asked of everyone at once. The referee did this from round 3 on.
  Bookkeeping mode would cut the end-of-round moves further.
