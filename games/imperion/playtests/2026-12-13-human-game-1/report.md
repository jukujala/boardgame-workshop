# Human seat playtest 1: Imperion, three players

The first game with a person at the table. The designer played P1 in the
browser (`cardkit table serve`, PR 16); two seat agents played P2 and P3. It
followed `docs/playtesting.md` ("Human seat"), with the two-message debrief
for the agents.

## Setup

- **Players**:
  - **P1**: the designer, in the browser page.
  - **P2 and P3**: seat agents, one long-lived subagent each, started with
    the seat prompt from `docs/playtesting.md` and told that one other seat
    was a person.
  - **Referee**: the Claude Code session. It told the person each step in
    the conversation, waited with `table wait --by P1` in the background, and
    checked every move.
- **Mode**: players. Every seat made its own moves, including bonuses. The
  referee moved the played cards to the pool at the end of each round.
- **Rules given to seats**: the printed rulebook only (`cardkit table rules
  imperion`), Clarifications included. The person is the designer.
- **Table**: seed 1213, commit `76cbe38`. `table.json` and `log.jsonl` are in
  this folder. `cardkit table replay games/imperion/playtests/2026-12-13-human-game-1`
  rebuilds the replay page. Numbers like [61] are log moves.
- **Time**: about 30 minutes from setup to the score (12:20 to 12:50),
  including the referee's turns and the agents' bids.
- **Research question**, the person's own: does a 1-army bid win cheaply
  when the others bid diplomats, even with a weak card? Game 2 had named
  this counter but nobody tried it. The agents were not told.

## Result

| Seat | Score | Lands | Land sets | Icons | Tokens |
|---|---|---|---|---|---|
| P2 (agent) | 14.5 | 6 | 6 | 1 | 1.5 (3 armies) |
| P1 (person) | 14 | 4 | 7 | 1 | 2 (4 armies) |
| P3 (agent) | 8 | 4 | 3 | 0 | 1 (1 army, 1 diplomat) |

| Round | Bids (played card power) | Winner |
|---|---|---|
| 1 | P1 1 army (3), P2 diplomat (15), P3 diplomat (7) | P1 |
| 2 | P2 2 armies (18), P3 2 armies (9), P1 1 army (5) | P2 on card power |
| 3 | all three a diplomat (P2 28, P1 12, P3 1) | P2 on card power |
| 4 | P3 4 armies (8), P2 3 armies (27), P1 3 armies (22) | P3 |
| 5 | all three a diplomat (P1 26, P2 16, P3 4) | P1 on card power |
| 6 | P2 4 armies (23), P1 4 armies (20), P3 1 army (6) | P2 on card power |

The two leaders' lands and sets:
- **P2**: Pasargadae, Nineveh, Susa, Persepolis, Amarna and Rhodes. Its sets
  were Susa 2, Nineveh 2, Persepolis 1 and Rhodes 1.
- **P1**: Thebes, Alexandria, Heliopolis and Sardis. It scored 7 from sets
  (Thebes 2, Alexandria 2, Heliopolis 2, Sardis 1), all built on five
  farmers.

Of the 21 lands, 14 were taken, 8 of them with diplomats. The Persia pile ran
out in round 5. The tokens totalled 20 armies and 8 diplomats at the end. The
agents' own score counts (P2 "about 14.5", P3 8) matched the referee's.

## Research question: the 1-army bid

- **Round 1: it worked.** The person bid 1 army with the lowest card on the
  table (Phanes, 3). Both agents bid a diplomat, so 1 army won [61–65]. The
  person took the winner's land (Thebes) and first pool pick (Amasis II,
  influence icon) for half a point. Both agents still took their diplomat
  lands.
- **Round 2: the agents adjusted at once.** Both bid 2 armies and named the
  round 1 win as the reason. P3: "P1 won last round with just 1 army, so 2
  should win unless someone pushes harder." P2: "2 armies loses only to a bid
  of 3 or more. P1 won round 1 with a bid of 1." The person bid 1 again and
  came last [82–84].
- **Afterwards: no settled price.** Rounds 3 and 5 went back to all
  diplomats, decided on card power. Rounds 4 and 6 were army fights at 3 to 4
  armies, with one seat each time bidding the most that could not be beaten.

The person's summary: the plan "was to test if bidding one army when behind
works, but agents did adjust to it on 2nd round". The cheap bid works once,
against players who don't expect it. After that, the diplomat bid stops being
an automatic choice. Diplomats were bid on 8 of 14 chances here, against 8 of
9 in game 2. The person found that the most interesting part: "it was more
interesting as agents didn't just bid diplomat always when they could".

This is one game against agents that adjust in a single round. It does not
show what people do.

## Ties

Four rounds of six were decided on card power, as in game 2:
- rounds 3 and 5, where every bid was a diplomat;
- rounds 2 and 6, where the top army bids were equal.

P2, dealt 28, 27 and 23, won three rounds, two of them on ties. P3, dealt six
farmers of power 1 to 9, lost every tie. It picked last from a one-card pool
in rounds 1, 3 and 5, and rated luck 6. Its "one problem" was "low card power
has no upside". P2's "keep" was the opposite view: the tie-break makes the
card you play "a bid in itself". Game 2 split the same way.

## Rules report

### Rulings

None were needed. Nobody asked a rules question. P3 checked the
Clarifications on its own for the empty-pile case in round 6, and bid an army
instead of a diplomat that would buy nothing.

### Gaps the seats raised after play

- **Order of the winner's land and the diplomat land** (P2). The rulebook
  lists them in that order. P2 still called it ambiguous; the referee's
  prompt ("in the rules' order") settled it.
- **"Select a bonus from any of the above"** for a noble pair (P2): read as a
  free choice. P2 took 2 armies as "a sure point"; the person took the farmer
  draw.

### Player mistakes

- **Reward order**, not corrected, no effect:
  - Round 1: P1 took the pool card before the land [67–68].
  - Round 1: P2 spent its diplomat before taking its pool card [69–71].
- **A missed bonus**, caught by the referee: in round 6 the person said done
  after taking a fourth farmer [176]. "Every pair counts" gives a second
  farmer draw, which the referee pointed out [177].
- **Planning slip, repeated**: P3 called its diplomat land "sure" in rounds 1,
  3 and 5. Each time a seat ranked ahead of it took that land first: Thebes,
  then Susa, then Heliopolis (P2's target). In the debrief P3 said it
  "underrated how often the players ahead would change the top of the pile".
  The rules were clear; this is play, not a gap.

### Referee mistake

- **Commit names** [60–65]: the referee told the agents to name their bid
  `bid1`, while the page's default was `bid`. The person kept the default, so
  round 1 needed two reveals and a note [63]. From round 2 everyone used
  `bid`. The person asked why a bid needs a name at all.

## The seat page (stage 2)

The person played the whole game in the browser page without a stuck step.
In their words: "the page worked", but "the browser page is simulator, so it
was bit awkward" and "a bit slow to simulate": every move, including each
bonus and returning a bid, is a click on a generic table. They expect this to
improve only with a rules engine (stage 3), which can do the bookkeeping.

The issues:

1. **The commit name is a needless field.** A bid should not need a name.
   The page could hide it and use the round's default, and the referee's
   prompts should never name it.
2. **"Done" is still a separate message.** On steps with several moves
   (rewards) the referee had to wait for the person to say "done" in the
   conversation. Three times it waited for a note that never came; the person
   answered in the chat.
3. **Bonuses are on the player.** The person missed one farmer draw. A
   physical table has the same risk, so this belongs to the game, not the
   page. A count line such as "farmer 4 (2 pairs)" would help.
4. **A public total gets hidden by a bid.** Before a commit, everyone sees a
   seat's tokens. Once the bids are in, the reserve shows "tokens hidden",
   because its count would give the bid away. But the seat's total (reserve
   plus bid) is still public, and the page could keep showing it.
5. **Too much scrolling.** Each zone holds only a few cards, yet takes a full
   row. Zones side by side would fit the table on fewer screens.
6. **Waiting is quiet.** The agents took 7 to 100 seconds per step. The person
   learned of progress from the referee's messages in the conversation, not
   from the page.

`table wait --op commit` was used for every bid and never missed a move; no
question note interrupted it.

## Design observations

- **The diplomat land is less certain than it looks.** A higher-ranked seat
  can take the top of your pile first: the winner's land, or a diplomat on
  the same empire. This happened four times (rounds 1, 3 and 5 to P3, and
  round 5 to P2).
- **Same-empire set lands snowball.** P2 took 4 of 7 Persia lands. With
  Persepolis and Nineveh scoring Persia cards, its 4 Persia cards scored again
  and again. The person did the same with Egypt (Thebes, Alexandria,
  Heliopolis) and five farmers.
- **Single-symbol pair lands can be worth 1 point.** P3's Babylon (noble +
  noble) and Sparta (soldier + soldier) scored no sets. P3 picked last and
  never got the cards; it calls this "a small sample".
- **Played cards come back.** P3 drafted back two of its own played cards
  from the pool and would keep that loop.
- **Running score is slow.** P2 counted its land sets by hand for the round 6
  bid, which decided the game by half a point. Both agents asked for a
  points-so-far line. Game 2's seats asked for the same.

## Player feedback

- **P1, the person** (first impressions; ratings skipped as the designer):
  - stands out: the agents "didn't just bid diplomat always when they could";
  - best moment: winning the round with a diplomat bid as well, in round 5;
  - worst moment: bidding high and losing (rounds 4 and 6, 3 and 4 armies).
- **P2**: keep the tie-break; look into diplomat efficiency (a land of at
  least 1 point for a token worth 0.5, refilled by bonuses).
- **P3**: keep drafting your own played cards back; look into low card power
  having no upside.

Ratings and full answers: `ratings.md`.

## Process

- **Steps**: about 40 referee messages to the agents and about 20 prompts to
  the person, over 30 minutes.
- **Waiting on the person**: `table wait` in the background, with the seq
  noted before each prompt and `--op commit` for bids. No move was missed and
  no wait timed out.
- **Merged steps**: in round 6 all three played their last card at once [163].
  Elsewhere, the last seat to play got its card and bid in one message.
- **Privacy**: observations went to a private scratch file, not the log. The
  agents' debrief answers were kept from the person until it had given its
  own.
