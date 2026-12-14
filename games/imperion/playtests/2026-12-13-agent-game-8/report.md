# Agent playtest 8: the last round's cards join its pool

Three agent seats played one game under the engine referee (`cardkit table run`),
as in agent games 3 to 7, to test one rule: **in the last round, that round's
played cards join its pool before rewards**, so each player takes one card from
up to six (3 players). The rest are discarded. Game 7 tried a separate final
pool, a second pick each, which added about 2 points a seat; this keeps one pick.
Everything else is the rulebook of main: rewards in bid order, the two-tier
deal, half-point lands.

The question: with one pick from a bigger pool, does the last round still keep
icon cards in play and stay a contest, without inflating scores?

## Setup

- Table `agent-game-8`, seed 1815080766, at commit deff4c8 (branch `final-pool`).
  `table.json` and `log.jsonl` are in this folder.
- Seats: three subagents, same model, same prompt as games 3 to 7. They read
  only the rulebook through `cardkit table rules`.
- Starting hands (card numbers):
  - P1: 7, 9, 10, 20, 22, 25 (sum 93)
  - P2: 1, 3, 14, 19, 21, 27 (sum 85)
  - P3: 2, 13, 15, 18, 23, 24 (sum 95)
  - First pool: 5, 17, 29
- 69 prompts, all answered with a legal move. One move sent before its prompt
  was put back (P2's pool pick in round 5, sent with its land). About 6 minutes
  of play; the replay of the log matches the table.

## Result

| Seat | Lands | Sets | Icons | Tokens | Total | Before round 6 |
|---|---|---|---|---|---|---|
| P3 | 5 | 5 | 1 | 0.5 (1 diplomat) | **11.5** | 10 |
| P1 | 4 | 4 | 1 | 2 (2 armies, 2 diplomats) | 11 | 9 |
| P2 | 4 | 4 | 0 | 1.5 (1 army, 2 diplomats) | 9.5 | 6.5 |

| Round | Bids (in turn order) | Winner | Reward order |
|---|---|---|---|
| 1 | P1 2, P2 diplomat, P3 2 | P3 on card power (24 against 22) | P3, P1, P2 |
| 2 | P3 diplomat, P1 diplomat, P2 3 | P2 | P2, P3, P1 |
| 3 | P2 diplomat, P3 3, P1 3 | P1 on card power (25 against 23) | P1, P3, P2 |
| 4 | P1 diplomat, P2 2, P3 3 | P3 | P3, P2, P1 |
| 5 | P3 diplomat, P1 2, P2 3 | P2 | P2, P1, P3 |
| 6 | P2 1, P3 diplomat, P1 2 | P1 | P1, P2, P3 |

Round 6's pool: Pericles (20), Pausanias (18) and Persian peasants (1) from
round 5, plus River Nile (7), Papyrus makers (14) and Irrigation engineers (15)
played in round 6.

- **P1** won with 2 armies, took Amarna, then Pericles (a round 5 card): a
  soldier pair, a diplomat icon, ½ on Sparta. Round 6: +2.
- **P2** took River Nile (P1's round 6 card): a second Egypt card for Sais and
  Crete and a farmer pair, whose draw (Temple artisans) gave an artisan pair and
  a diplomat icon. Round 6: +3.
- **P3** took back its own Irrigation engineers: an artisan pair (a diplomat),
  ½ on Phoenicia; then spent a diplomat on Sardis. Round 6: +1.5.
- Discarded: Pausanias, Persian peasants, Papyrus makers. No icon card.

Two of the three picks were cards played in round 6, which would have been
discarded on main. The order didn't change in round 6: P3 led 10 to 9 before it
and won by 0.5.

## What the seats said about the merged pool

- **P1** bid 2 in round 6 because the pool already held Pericles, worth more
  than the 2 armies, and its rivals could bid at most 1. It played Pericles in
  round 5 knowing it would come back in the last pool. C7 6. Its one problem:
  with public reserves, the player who saved armies wins round 6 for certain
  and gets the first of six picks.
- **P2** bid its 1 army to pick ahead of P3's diplomat: "the merged pool gave me
  a better choice than the usual three cards would have." C7 4.
- **P3** kept Irrigation engineers for round 6 knowing it could take its own
  card back from the merged pool, and did. Without the rule, after P1 and P2 it
  would have had a round 5 card worth about the same. C7 4.

## Compared with games 6 and 7

| | Game 6 (discard) | Game 7 (two picks) | Game 8 (merged) |
|---|---|---|---|
| Rounds won on card power | 3 | 5 | 2 |
| All-diplomat rounds | 1 | 2 | 0 |
| Diplomat bids / chances | 5 / 16 | 8 / 12 | 7 / 15 |
| Winning army bids | 3, 3, 4, 2, 5 | 2, 4, 4, 1 | 2, 3, 3, 3, 3, 2 |
| Armies paid in all | 17 | 11 | 16 |
| Lands taken | 11 | 14 | 13 |
| Scores | 13.5 / 12 / 8 | 17.5 / 16 / 10 | 11.5 / 11 / 9.5 |
| Points per seat in round 6 | | 3, 1, 0.5 (final pool only) | 2, 3, 1.5 |
| C2 (several worthwhile options) | 4, 4, 5 | 4, 4, 4 | 4, 4, 4 |
| C3 (others' moves affected mine) | 6, 6, 6 | 6, 5, 6 | 6, 6, 6 |
| C7 (could affect the result at the end) | 2, 5, 3 | 3, 3, 6 | 6, 4, 4 |
| BoardGameGeek weight | 1.4–1.7 | 1.6–1.8 | 1.6–1.8 |

- **C7 rose for every seat**: 6, 4, 4, against 2, 5, 3 in game 6 and 3, 3, 6 in
  game 7. In game 7 only the seat with armies left had a real last round; here
  the last picker still chose from four cards.
- **Scores stayed low and close** (11.5 / 11 / 9.5, the closest of the agent
  games), against 17.5 / 16 / 10 with two picks.
- **Bids were read from public reserves.** P1 (round 3, 6), P2 (round 5) and P3
  (round 4) each made a bid they knew could not lose. Ties were fewer (2 rounds
  on card power, no all-diplomat round).
- **Diplomats into lands**: every diplomat bid was spent on a land (7 of 7).
  P2 and P3 named diplomats as stronger than armies: a land is worth at least
  1 point, a kept diplomat ½.

## Rules report

1. **Order of the pool pick and the diplomat spend** (P3, P2): the rules list
   them as steps 2 and 3. P3 read it as letting a diplomat gained from the pool
   pick be spent at once; it can't: only the diplomat you bid is spent (P3 spent
   its bid diplomat on Sardis and kept the one from its artisan pair). The order
   matters only a little: the pool card is in your influence before you choose
   whether to spend.
2. **"One card from six"** (P2): it first read the last pool as 5 cards; it was
   6 before P1's pick. The ruling's "from six" is right but reads as if each
   player sees six.
3. **Sending two rewards at once** (P2): the referee put back the second and
   asked again; a page or a table would let a player take both.
4. **Set progress per land** is not shown; all three counted by hand.

## Design observations

- The merged pool keeps the last round a contest for everyone (C7 6, 4, 4)
  without the 2-point jump of a second pick. Two round-6 cards were taken that
  would have been discarded.
- The simulation agrees: about 0.4 points more a seat than discarding, icon
  cards discarded fall from 0.6 to 0.2 a game, and the last round's winner wins
  a little less often (45% against 48%).
- The winner of round 6 still gets the first pick of six. P1 named this, with
  public reserves, as the problem: saving armies for a certain last-round win.
  Here P1 gained 2 and P2 3, so the first pick didn't run away with it.
- One game; the seats are the same model.
