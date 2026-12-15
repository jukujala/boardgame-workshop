# Imperion: Rise to Power

Build a great empire by conquering lands and forging alliances.

- Number of players: 2-4.
- Time to play: 15-30 minutes.
- Designer: Jussi Kujala (jussi.kujala@iki.fi). All feedback is very welcome! :)

Imperion: Rise to Power is a short card game where players build a classical empire. The game mechanism combines set collection with blind auction.

The game box includes rule cards numbered from I to VII. This document is a longer version of the rules.

> [!design]
> This file is the source of truth for the rules. Two kinds of block are not
> printed in the rulebook:
>
> - `> [!design]` notes like this one, for designers and for AI agents.
> - ```` ```rule-card ```` blocks. Each one becomes a quick-reference rule card.
>   They sit next to the rules they summarise, so a rule change and its card
>   change in the same edit.
>

## Game setup

To begin the game,

- Each player receives 5 army tokens (black cubes) and two diplomat tokens (yellow cubes) except in a two-player game one diplomat token.
- Shuffle the square land cards into one face-down **land deck**. Turn its top three cards face up next to it: these are the **face-up lands**. A land's color shows its empire: Egypt, Greece or Persia.
- Split the population cards into low (1–15) and high (16–30). Shuffle each deck separately.
- Deal each player 3 low cards and 3 high cards face down. With four players, deal only 2 high cards each.
- Shuffle the remaining cards together to form the **population deck**.
- Create a **population pool** for the first round: deal as many population cards as there are players face-up to the table.
- The first player is the one closest to Athens Acropolis. Or have a philosophical discussion about it :-)

```rule-card
id: I
title: Setup
---
- Each player takes 5 {army} and 2 {diplomat}. In a two-player game, 1 {diplomat}.
- Shuffle the land cards into a face-down deck. Turn 3 face up.
- Shuffle population cards 1–15 and 16–30 separately. Deal each player 3 low and 3 high cards (2 high with four players).
- Shuffle the rest into one deck. Deal one card per player face up: the **population pool**.
```

## Gameplay

In Imperion, players engage in campaigns, which we later refer simply to rounds, to achieve the victory. During each round, players play one population card from hand and acquire land and population cards to their **influence**, which is a personal stack of face-up won cards used in the game end scoring. Turn order: winner of the previous round is the first player, then clockwise.

One round consists of the following phases:

- **Play a card**: in turn order play face up one population card from your hand.
- **Bid**: bid any number of army tokens. Secretly put tokens to your fist and reveal the bid at the same time.
- **Resolve the bid.** The highest army bid wins. The higher card number breaks ties. Only the winner pays their bid.
- **Gain rewards.** Players take rewards in the order of their bids, from the most armies to the fewest; ties go to the higher card number. Add cards to your influence as you take them. Whenever a face-up land is taken, turn the top card of the land deck face up at once.
  1. If you won, take any face-up land.
  2. Take one card from the population pool.
  3. If you bid a diplomat, you may spend it (see Diplomacy).
- **Prepare for the next round:** Move population cards played during this turn to the population pool of the next round. In the last round, add them to the pool before gaining rewards instead, so that you take your pool card from both rounds' cards.

```rule-card
id: II
title: Play and bid
---
1. In turn order, play one population card face up.
2. Hide any number of {army} in your fist. All reveal at once.
3. The highest {army} bid wins. Ties: higher card number.
```

```rule-card
id: III
title: Rewards
---
1. The winner pays the {army} they bid, and is first player next round.
2. Go from the highest {army} bid to the lowest (ties: higher card number; a {diplomat} bid counts as 0). Take all your rewards together:
   - the winner: any face-up land;
   - everyone: one card from the pool;
   - a {diplomat} bid: a land, see IV.
3. When a face-up land is taken, turn a new one face up at once.
4. Cards played this round become the next pool. In the last round they join this pool before step 2.
```

### Diplomacy

You may bid one diplomat instead of armies. When you take your rewards, you may spend the diplomat to take a face-up land of your played card's empire. If none is face up, you keep the diplomat.

```rule-card
id: IV
title: Diplomacy
---
Instead of {army}, you may bid one {diplomat}. It ranks as zero {army}.

When you take your rewards, you may spend the {diplomat} to take a face-up land of your played card's empire. If none is face up, keep the {diplomat}.
```

### Matching population symbol bonus

As you add cards to your influence, gain a bonus for every two cards of the same symbol.

- Two farmers: draw one population card from the deck into your influence.
- Two artisans: gain a diplomat token.
- Two soldiers: gain two army tokens.
- Two nobles: select a bonus from any of the above.

```rule-card
id: V
title: Pairs
---
Gain a bonus for each new pair in your influence:

- {farmer}{farmer}: draw a population card into influence.
- {artisan}{artisan}: gain 1 {diplomat}.
- {soldier}{soldier}: gain 2 {army}.
- {noble}{noble}: any bonus above.
```

### Population card bonus

Whenever you add a population card with a diplomat icon to your influence, gain one diplomat token.

## Game End Scoring

Finish the round in which players play their last cards. The player with the most influence points wins.

You gain points from:

- Each land in your influence is worth one point.
- For each land, score its bottom row once per complete set of population cards in your influence.
- Each influence icon on your population cards is one point.
- Each remaining token is a half point (no rounding).

No further tie breakers here, or you can again have a philosophical discussion on the merits of winning :-)

```rule-card
id: VI
title: Scoring
---
When hands are empty, finish the round. Most {influence} wins.

- Each land card: 1 {influence}.
- Each land also scores its bottom row once per complete set in your influence.
- Each {influence} icon on your population cards: 1 {influence}.
- Each remaining token: ½ {influence}.
```

```rule-card
id: VII
title: Symbols
---
- {farmer} farmer, {artisan} artisan, {soldier} soldier, {noble} noble
- {same_symbol}{same_symbol}{same_symbol} three population cards with the same symbol
- {egypt_pop}{greek_pop}{persia_pop} a population card of that empire
- {any_pop}{any_pop}{any_pop} three population cards of the same empire
- {egypt_land}{greek_land}{persian_land} a land of that empire
- {army} army, {diplomat} diplomat
- {influence} one influence point
```

## Clarifications

Short answers to questions that come up in play.

### Components

- **Empires by colour**: Egypt is sandstone, Greece red-brown, Persia sea-glass green. Population cards show their empire only by this colour.
- **Population symbols**: {farmer} farmer, {artisan} artisan, {soldier} soldier, {noble} noble.
- **Tokens**: {army} army, {diplomat} diplomat. A {diplomat} on a population card is the diplomat icon.
- **Scoring rows on lands**:
  - {same_symbol}{same_symbol}{same_symbol} three population cards with the same symbol.
  - {egypt_pop}{greek_pop}{persia_pop} a population card of the empire of that colour.
  - {any_pop}{any_pop}{any_pop} three population cards of the same empire, any empire.
  - {influence} one influence point.
  - {noble} {arrow} ½ {influence} half an influence point for each population card with that symbol.

### Rulings

- **Game length**: five rounds with four players, six with two or three.
- **Bids**: a bid is armies or one diplomat, never both.
- **Ties**: the card number is the number on the card you played this round. A diplomat bid ties with bids of zero armies.
- **Reward order**: the winner goes first, then the next highest bid, and so on. The winner takes their land before their pool card.
- **Paid armies** go back to the supply. The other players take their bid back.
- **Tokens are unlimited**: if the supply runs out, use any substitute.
- **Diplomat and winning**: if you win the round with a diplomat bid, you take the winner's land and may also spend the diplomat on a face-up land of your played card's empire.
- **No land for a diplomat**: if no land of your played card's empire is face up when you take your rewards, you gain nothing and keep the diplomat.
- **Refills come at once**: a land turned face up during rewards can be taken by any player later in the reward order, with a diplomat too.
- **Every pair counts**: each complete pair gives its bonus, so a fourth farmer gives the farmer bonus again.
- **Empty deck**: a farmer pair gives nothing when the population deck is empty.
- **Bonuses chain**: a card you gain from a bonus can complete another pair or carry a diplomat icon, and that triggers too.
- **Sets at scoring**: a population card counts in only one set of a land, but counts again for each other land.
- **Last round**: the cards played in the last round join that round's pool before rewards, so the pool holds six cards (with 3 players) and each player still takes one. The cards left over are discarded.

