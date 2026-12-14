# Simulation 1: the rulebook against "low-first", and a tiered deal

The first runs of `cardkit simulate` (stage 3). They compare the rulebook with
the variant the designer chose after the first human playtest
(`2026-12-13-human-game-1`), where P3's low hand picked last again and again.

- **low-first**: rewards go in card order, lowest card first, and the lowest
  card starts the next round. The bids still decide the winner, who pays and
  takes a land when its turn in that order comes.
- **Engine**: `games/imperion/engine.py`. It replays both games played after
  the reward-order change (agent game 2, human game 1) to the referee's
  scores, card for card.
- **Reproducing**: these runs need commit `3bce2ed`. Since PR 21 the engine
  has one rule set, the new rulebook: `low-first+tiered` with two tiers, 1-15
  and 16-30, and the winner starting the next round.
- **Runs** (after PR 19's review fix: the winner's land counts before its pool
  pick): 5000 games each, 3 players, seeds 1 to 5000. Game k is the deal
  of `cardkit table new imperion --players 3 --seed k`. 16 s per run.

```bash
uv run cardkit simulate imperion -n 5000 --variant standard
uv run cardkit simulate imperion -n 5000 --variant low-first
uv run cardkit simulate imperion -n 5000 --variant standard --bots greedy,greedy,cheap
uv run cardkit simulate imperion -n 5000 --variant low-first --bots greedy,greedy,cheap
```

## Bots

- **greedy**: plays a random card; bids its diplomat whenever the played
  card's empire has a land left, else 0 to 2 armies at random; takes the land
  and pool card that score most now; always spends the diplomat; takes armies
  from a noble pair.
- **cheap**: greedy, but bids 1 army whenever it has one: the designer's
  counter from human game 1.

They play by fixed habits. They never play a low card on purpose to pick
first, which low-first rewards, and they don't learn from the other bids the
way the agents did in round 2 of human game 1.

## Results

With a 5000-game sample, a win rate is about ±1.3 points (95%).

| | standard | low-first |
|---|---|---|
| **Three greedy bots** | | |
| Hand power: correlation with score | +0.32 | +0.22 |
| Highest hand wins | 50.7% | 46.1% |
| Lowest hand wins | 19.3% | 23.1% |
| Rounds won: correlation with score | +0.64 | +0.55 |
| Diplomat lands: correlation with score | +0.21 | +0.36 |
| Rounds decided on card power | 58.9% | 59.0% |
| Winning margin, mean | 2.92 | 2.71 |
| Seat win rates P1 / P2 / P3 | 33.8 / 33.8 / 32.4 | 33.5 / 35.9 / 30.6 |
| **Two greedy, one cheap** | | |
| cheap's win rate (fair: 33.3%) | 37.0% | 28.4% |
| Hand power: correlation with score | +0.13 | +0.01 |
| Highest hand wins / lowest hand wins | 39.4% / 27.5% | 34.2% / 32.9% |

## Reading

1. **The deal decides a lot under the rulebook.** With greedy bots, the seat
   dealt the highest cards wins half the games, and the lowest wins 1 in 5.
   This matches P3's experience in human game 1.
2. **Low-first reduces it, without anyone playing low on purpose.** The gap
   between the highest and lowest hand narrows from 31 to 23 points. Bots that
   chose to play low for the first pick might narrow it further, or overshoot;
   these bots can't show which.
3. **Low-first makes the 1-army counter stop paying.** Under the rulebook,
   always bidding 1 army beats greedy bots (37%). Under low-first it loses
   (28%): winning gives only the land, and the pool pick goes to the low card.
4. **Diplomats matter more under low-first** (correlation +0.21 to +0.36).
   A likely reason, not checked: a diplomat bid with a low card now takes its
   land early in the order, before a higher card's diplomat empties the pile.
5. **Seat order doesn't matter with these bots.** With three identical bots
   the seats are interchangeable: card powers are all different, so turn
   order never breaks a tie, and the bots ignore the others' plays and bids.
   Low-first's P2 35.9% / P3 30.6% on seeds 1 to 5000 was sampling noise
   (seeds 10001 to 11000 give 33.9 / 32.9 / 33.2; found in PR 19's review).
   Seat order needs bots that react to each other before it can be judged.

## The tiered deal

The designer's second idea: split the population cards by power into 1-10,
11-20 and 21-30, and deal each hand 2 cards from each tier. The rest are
shuffled into one deck, and the pool is dealt from it. The variants
`standard+tiered` and `low-first+tiered` combine it with either rule set,
with the same seeds and bots.

```bash
uv run cardkit simulate imperion -n 5000 --variant standard+tiered
uv run cardkit simulate imperion -n 5000 --variant low-first+tiered
```

| Three greedy bots | standard | low-first | standard+tiered | low-first+tiered |
|---|---|---|---|---|
| Highest hand wins | 50.7% | 46.1% | 38.4% | 37.1% |
| Lowest hand wins | 19.3% | 23.1% | 29.0% | 30.5% |
| Hand power: correlation with score | +0.32 | +0.22 | +0.11 | +0.06 |
| Seat win rates P1 / P2 / P3 | 33.8 / 33.8 / 32.4 | 33.5 / 35.9 / 30.6 | 33.1 / 34.1 / 32.8 | 34.0 / 33.1 / 32.9 |
| Winning margin, mean | 2.92 | 2.71 | 2.67 | 2.59 |
| Diplomat lands: correlation with score | +0.21 | +0.36 | +0.23 | +0.35 |
| **cheap's win rate, with two greedy** | 37.0% | 28.4% | 38.3% | 29.7% |

1. **The tiered deal does most of the work.** The gap between the highest
   and lowest hand falls from 31 points to 9 under the rulebook, and to 7
   with low-first. Every hand still differs inside each tier, so some gap
   remains.
2. **The two ideas do different things.** The tiered deal evens out the
   hands; low-first changes what a low card is for. They add up, but most of
   the evening comes from the deal.
3. **The 1-army counter depends on the reward order, not the deal.** It beats
   greedy bots under either deal with the rulebook (37 to 38%), and loses
   under either deal with low-first (28 to 30%).
4. **No seat imbalance** (34.0 / 33.1 / 32.9). The one under low-first with
   the regular deal was noise (reading 5 above).
5. **Physical cost:** a tiered deal needs the three tiers sorted before each
   game, or three decks kept apart in the box. Card backs, or a mark on the
   front, could show the tier.

## Next

- A bot that plays low on purpose under low-first, to see whether the variant
  makes low cards too strong (the designer's worry about bonus pool cards).
- 2 and 4 players.
- A human game under low-first: these bots can't say whether choosing between
  a high card and a low card is a decision players enjoy.
