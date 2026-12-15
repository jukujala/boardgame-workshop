# Running a playtest

Use the [overview](playtesting.md) to choose a test. Follow the relevant
sections here. Replace placeholders such as `<game>` and `<t>` (the table
name printed by `table new`) before running commands.

- [Blind read](#blind-read) for a rules check.
- [Manual referee](#manual-referee) for agent seats, optionally with a
  [human seat](#human-seat). Check a new setup using the
  [table view loop](../AGENTS.md#the-table-view-loop) first.
- [Engine referee](#engine-referee) for a mix of people, agents and bots.
  Use the engine prompts instead of the manual round procedure.
- [Simulation](#simulation) for many bot games.
- [Debrief and report](#playtest-debrief) after a live game.

Each session gets a folder `games/<game>/playtests/YYYY-MM-DD-<name>/` holding
the report and the raw material it came from (agent answers, logs). The report
names the commit that was tested.

## Before a playtest

For a focused test, the designer picks up to three questions before play.
Record what would support or weaken each idea. The referee watches for
those events without telling players what to look for. Save targeted
questions until after everyone has given their own feedback.

For example, to test whether Imperion's diplomat bid is too attractive,
record opportunities to use one, including times a player chose armies
instead. Later ask "When you had a diplomat available, what determined
your bid?" A player saving one for a later land may have a real trade-off
even if they eventually spend every diplomat.

## Blind read

Checks whether the rules can be learned from what players get, before anyone
plays. It needs no code.

### Material

Build the player materials from the commit under test. Paths below are
relative to `games/<game>/` for the outputs and the repo root for commands.

```bash
uv run cardkit build <game>
uv run cardkit export rulebook <game>
```

- **Full-rules reader**: `build/export/rulebook.pdf`. The printed rulebook
  leaves out designer notes and rule-card blocks.
- **Cards-only reader**: the rule card PNGs, `build/png/rule_card/*.png`.
- **Both**: a few component PNGs that the questions refer to, as a player at
  the table would have the cards in front of them.

Copy the material into a scratch folder of its own, so that a reader is
pointed only at those files and never at the repo.

### Questions

Each game has a fixed question set with an answer key:
`games/<game>/playtests/blind-read-questions.md`. Questions cover setup, a
round and scoring, mostly as concrete situations ("P3 bid a diplomat and
played card 6: what do they get?"). Include questions whose answer the
designer has ruled on but that the rules may not state: those are the point.

Check the answer key against the tested rules and card data before scoring.
Keep the questions fixed between runs, so that runs on different commits can
be compared. Add questions; do not reword old ones.

### Readers

Two independent subagents, started fresh, run in parallel:

- one gets the full-rules material, the other the cards-only material
- both get the same component images and the questions, never the answer key
- told to read only the files given, and not to search the repo or the web
- for each question: the answer, the passage it comes from (quote or card),
  and one of `stated`, `inferred` or `not covered`
- at the end: anything confusing, contradictory or missing, in their own words

### Report

For a targeted rerun with just one reader, record which material was tested.
For a full comparison, the session folder holds `answers-full.md` and `answers-cards.md`, each
reader's answers as given, and `report.md`. Compare each reader's answers
with the answer key. For each question, record per reader: correct, wrong, or
not covered, and the reader's source. Then list:

- **Gaps**: answers that neither the rules nor the cards give.
- **Misreadings**: wrong answers, with the passage that led to them.
- **Cards vs rules**: questions one material answers and the other does not,
  or answers differently.
- **Proposed fixes**: for the designer to accept or reject. The blind read
  does not change `rules.md` itself.

## Manual referee

For a game with `games/<game>/setup.py`, use one agent per AI seat.
The coordinating session referees.

### The table

A table is the game state with no rules: zones of cards and tokens, generic
moves and a log. It lives in `work/table/<game>/<name>/` (not committed):
`table.json` (seats, seed, commit) and `log.jsonl`. The state is rebuilt from
the log on every command, so a game always replays.

```bash
uv run cardkit table new imperion --players 3      # runs games/imperion/setup.py
uv run cardkit table view <t> --seat P1            # what P1 sees; no --seat: everything
uv run cardkit table move <t> --by P1 --tag play_card population_card:6 hand:P1 played:P1
uv run cardkit table move <t> --by P1 top deck influence:P1     # top/bottom of a pile
uv run cardkit table tokens <t> --by P1 --tag pay_armies army 3 bid:P1 supply
uv run cardkit table commit <t> --by P1 --tag bid bid --from reserve:P1 --tokens army=3
uv run cardkit table reveal <t> --by referee bid   # refuses until every seat has committed
uv run cardkit table note <t> --by referee --kind ruling "Paid armies go to the supply."
uv run cardkit table log <t> --seat P1             # the moves as P1 saw them; --notes, --last N
uv run cardkit table replay <t>                    # read-only HTML page stepping through the log
uv run cardkit table rules imperion [--cards]      # player-facing rules, or the rule cards
```

Zones and their names come from the game's `setup.py` (Imperion's is
documented at the top of the file). Visibility is per zone: `public`,
`top_public` (face-up pile, only the top card shows), `private` (owner only)
and `hidden`. Card ids are the ones views print, such as `population_card:6`.

The text view should let a seat read the table as a player sees the physical
one. A zone holding several kinds of card gets a count per kind, and keeps
pile order (top first). A game's `setup.py` can also describe each card in
words (`card_text`), add a line of counts under a zone (`zone_summary`), and
list zones with no order grouped by kind (`GROUPED_ZONES`). Both
only describe what the seat can see; neither applies rules or computes a
score. Imperion's count lands, symbols, empires and icons in each influence
and hand. In the first Imperion game a seat miscounted its lands in an
unsorted list of 13 cards; at a real table the square land cards sit apart.

The referee checks the game rules. The table checks physical constraints and
visibility. A seat can name only a visible card. Each secret commitment
creates one log entry and hides the remaining contents of its source zone
from other seats until reveal. Tags (`--tag`) describe moves for readers
of the log. The table does not validate them.

### Roles

- **Referee**: the coordinating session. Sets up the table, runs the rounds,
  checks every move against the full rules (`cardkit table rules <game>`,
  plus the rule cards), has mistakes corrected, and records rulings,
  mistakes and questions with `table note`. Never pastes a seat's hand or
  any hidden zone into a message to another seat.
- **Seats**: one long-lived subagent per seat for the whole game, so it keeps
  its plan and reads the rules once. Simultaneous steps (bids) run the seats
  in parallel.

Mode, recorded with `table new --mode`:

- `players` (default): each seat makes its own moves, as at a real table:
  plays, bids, pays, takes cards, claims bonuses, counts its score. The
  referee checks them. A player's mistake is feedback on the rules.
- `bookkeeping`: seats only make decisions and tell the referee; the referee
  makes the mechanical moves. Use it when the physical experience is not
  what is being tested.

### Seat prompt

Fill in the seat, table and game. In bookkeeping mode, replace the move
instructions with a request to send decisions privately to the referee.

> You are seat P1 in a playtest of the card game `<title>`, against other
> players and with a referee. Read the rules with `uv run cardkit table rules
> <game>` (or `--cards` in a cards-only playtest). You reach the game only
> through these commands, always as P1: `uv run cardkit table view <t> --seat
> P1`, `uv run cardkit table log <t> --seat P1`, and moves with `--by P1`
> (`move`, `tokens`, `commit`). Never read files in the repository, never run
> a view without `--seat P1`, and never act for another seat: the table holds
> hidden information. Play to win. When the referee asks you to act, make
> your moves and reply with what you did and, in one or two sentences, why.
> If the rules leave you unsure, say so and ask the referee rather than guess.

### Running a round

The referee drives the game step by step: it tells the seat whose turn it is
what step of the round they are in, waits for the moves, checks them with
`view` and `log`, and only then moves on. For simultaneous steps it asks
every seat at once and runs `reveal` when all have committed. Anything the
seats would see at a real table (a revealed bid, a played card) they can
read from their own view; the referee does not need to repeat it.

To reduce round trips, combine only steps that cannot affect each other.
Record any change to the order of play with a `note`.

### After the game

Calculate the scores and record them with
`uv run cardkit table note <t> --by referee --kind score "<results>"`.
An engine referee records scores automatically.

Run the [debrief](#playtest-debrief) with each agent in the same subagent
that played the seat. Send the following two messages separately so the
ratings do not influence first impressions.

**Message 1, first impressions:**

> Answer from your own seat in this game. No table commands. Give a round,
> card or move where you can. Distinguish what you knew when you acted from
> what you learned afterwards. Say when you can't judge. Leave predictions
> about human reactions out of your answers.
>
> What stands out about this game? What were your most and least engaging
> decisions? What was your plan, and how did it work out? Anything else you
> want the designer to know?

**Message 2, after the answer to message 1:**

> Same instructions as before. Rate C1–C8 from 1 to 7 and C9 from 1 to 5
> to one decimal. Give a sentence naming a round, card or move for each. "Can't judge"
> and "not applicable" are allowed.
>
> [Insert the **Everyone** section of the [questionnaire](playtest-ratings.md), including C9.]
>
> What would you be disappointed to lose in a future version? What one
> problem, if any, should the designer look into?
>
> When was the last time you could change your result? What options did you
> have, and what was left to do afterwards?
>
> Where did you have to guess or ask about a rule? What did you expect would
> happen? What information was hard to find?
>
> Which move, if any, did you keep making regardless of opponents' moves? If
> a strategy looked too strong, what counterplay was available? What evidence
> would weaken your claim? How did the deal, turn order or a random event
> affect a specific choice? What would you vary next game to test your
> explanation?
>
> [Insert any game-specific questions prepared before play.]
>
> Keep the whole answer under about 700 words.

## Human seat

A person plays one seat in the browser; agents take the others, and the
coordinating session referees as in an agent playtest.

```bash
uv run cardkit build imperion                         # the card images the page shows
uv run cardkit table serve <t> --seat P1              # the person's page, at 127.0.0.1:8100
uv run cardkit table serve <t> --port 8101            # spectator: everything, read-only (referee only)
uv run cardkit table wait <t> --by P1 --after <seq> --timeout 900   # block until P1 moves; prints the new moves
```

The page shows what the seat sees, with the card images, the count lines from
`setup.py` and the seat's log. Click a card, then the zone it goes to (a
face-down pile gives its top card). Click a token chip, give a count, then the
target zone. The bid panel makes a secret bid, always a commit named `bid`, so
the referee tells the agent seats to name theirs `bid` too and reveals `bid`.
While a bid is hidden, the zone it came from shows what it held before the bid
(it was public then); what is left stays hidden until the reveal. "Ask the
referee" adds a `question` note to the log, which every seat can read. The
optional tag field labels the move, like `--tag` in the CLI.

The referee does not wake up when the person clicks. When it is the person's
turn, the referee notes the current seq (the last line of `table log`), tells
the person in the conversation what step they are in, then runs
`table wait --by P1 --after <seq>` in the background and carries on when it
returns. `--after` matters: without it the wait starts from the seq at the
moment it runs, and a move the person made before that is missed.

For a simultaneous step the referee asks the agent seats at the same time,
then waits with `--op commit` for the person's bid before `reveal`. Their other
moves don't end that wait, but a note by them does: it is usually a question.
Answer it, and wait again with `--after` the seq the wait printed. The person says "done" in the conversation, or as a
note, when a step has several moves (rewards).

Follow the [debrief](#playtest-debrief) for people, including the human-only
questions.

## Engine referee

When the game has an `engine.py` with `run_table`, the engine can referee the
table, so nobody does the bookkeeping by hand:

```bash
uv run cardkit build imperion  # for the browser
uv run cardkit table new imperion --players 3 --mode bookkeeping
uv run cardkit table run <table> --bot P2=greedy --bot P3=cheap   # in the background
uv run cardkit table serve <table> --seat P1                       # the person's page
```

`table run` plays the game to its end. Bots decide for their seats. A seat
without a bot needs a person or agent. People see a prompt in the status bar
for each decision: play a card, bid, take a land or a pool card, spend a
diplomat (or send the note `keep`), pick a noble bonus. Each answer is one
move on the table. The page outlines in blue what answers the prompt: the
cards that can move, then the zone a selected card can go to, the bid panel
for a bid, and a button for a note such as `keep`. The prompt note carries
these as its `legal` field, from the engine. The engine makes every other move as the referee, tagged
`bookkeeping`: it reveals and settles bids, pays, applies icons and pair
bonuses, and moves the played cards to the pool. A move that wasn't the one
asked for is put back. A note that isn't an answer, such as a question,
brings the prompt back; nothing answers the question, so the person asks in
the conversation. Imperion posts a running score after each round, including
the sets scored on each land. A final note gives the endgame scores.

**Agent seats** play the same way: start `table run` with no `--bot` for
them, then one subagent per seat, in parallel, each looping on its own:

```bash
uv run cardkit table wait <t> --prompt P2 --timeout 100   # until P2 is prompted, or the game ends
```

It prints the moves since the seat last acted, as that seat sees them, then
`YOUR TURN: <the prompt>` or `THE GAME IS OVER.` (After `--timeout` it says
to wait again: keep it under the agent's shell timeout.) The seat reads its
own view, makes the one move, and waits again. When the seats report back, run the
[two-message debrief](#after-the-game). Seat prompt
used in Imperion's engine-refereed agent games:

> You are seat P2 in a playtest of the card game `<title>`, against two other
> players. A referee program runs the game and does all the bookkeeping; you
> only make decisions when it prompts you. Play to win. Read the rules once
> with `uv run cardkit table rules <game>`. Then loop until the game is over:
> `uv run cardkit table wait <t> --prompt P2 --timeout 100`; look at the
> table with `table view <t> --seat P2` (and `table log <t> --seat P2`); make
> exactly the one move asked, with `--by P2` (`move`, `commit`, `tokens`, or
> the note `keep`). Reach the game only through these commands, always as
> P2: never read files in the repository, never view without `--seat P2`,
> never act for another seat. Keep a short record per round, and when the
> game is over reply with the scores, the record, your plan and any rule you
> were unsure about.

Include move examples for the seat. For Imperion, replace the card id,
empire and bid with the actual choice. Send only the requested move.

```bash
uv run cardkit table move <t> --by P2 population_card:6 hand:P2 played:P2
uv run cardkit table commit <t> --by P2 bid --from reserve:P2 --tokens army=3
uv run cardkit table move <t> --by P2 top land:Egypt influence:P2
uv run cardkit table move <t> --by P2 population_card:10 pool influence:P2
uv run cardkit table note <t> --by P2 keep
uv run cardkit table tokens <t> --by P2 diplomat 1 supply reserve:P2
```

The runner plays the rules of `rules.md` as they are in `engine.py`. A table
it played replays through `engine.replay`, which is also how it resumes one
between rounds after it stops.

## Simulation

With a `games/<game>/engine.py`, `cardkit simulate` plays many games with bots,
headless:

```bash
uv run cardkit simulate imperion -n 2000                        # greedy bots, the rulebook
uv run cardkit simulate imperion -n 2000 --bots greedy,greedy,cheap
```

By default games use seeds 1 through N. With `--seed S`, game k uses S + k.
Recreate the deal with `cardkit table new <game> --players <n> --seed <seed>`.
Record the command, seed range, bots, commit and results in `report.md`. The report gives win rates by seat
and by bot, the winning margin, and for each per-seat feature (Imperion: hand
power, rounds won, diplomat lands) how it relates to the score and how often
the seat highest or lowest in it wins. Per card of each kind the engine names
(Imperion: lands taken, population at the end, the starting hand) it gives how
often a seat had it, how often that seat won, and for lands the mean points
scored; the report shows the cards whose holder won most and least, `--json`
all of them. These say what a card is worth to these bots, not to good
players.

Bots are simple and play by fixed habits, so a simulation answers "how much
does the deal or the seat decide, given these habits?", not "what do good
players do?". Compare variants with the same bots and the same seeds, and
check a surprising number by setting up that seed on a table.

`engine.py` holds one rule set, the rulebook's. To weigh a rule change, add
it to the engine as a variant for as long as it is tested (`VARIANTS`, and
`--variant` here; `cardkit/simulate.py` says how), run both with the same bots
and seeds, then keep the rule that wins and remove the variant, changing
`rules.md` in the same PR. Use the matching commit for engine replay of old games.

## Playtest debrief

Use this for people, agents or a mix. For agent seats use the
[two messages above](#after-the-game). Collect individual answers before
group discussion, showing other seats' feedback or explaining design intent.
For people, aim for about five minutes for first impressions and the
ratings sheet. Invite further discussion afterwards.

### 1. First impressions

Ask before showing any ratings. For agents, replace "best and worst
moments" with "most and least engaging decisions".

> What stands out about this game? What were your best and worst moments?
> What was your plan, and how did it work out? Anything else you want the
> designer to know?

### 2. Ratings

Give people the [ratings sheet](playtest-ratings.md). For agents, paste the
instructions and **Everyone** section only. Ask them too what to preserve
and what problem, if any, to investigate. Keep the question IDs and
endpoints fixed across runs. Record skipped items separately from "can't
judge" and "not applicable".

### 3. Follow up on decisions

Choose a few prompts to fill gaps in the answers. Always ask every seat
about their last meaningful decision and where they had to guess or ask
about a rule, if they haven't already described them: in the first Imperion
game, the rule questions gave the most actionable findings.

- When was the last time you could change your result? What options did
  you have? What was left to do afterwards?
- Which two options were hardest to choose between? What did each offer?
- When was only one move legal? When were several legal but one obviously
  best? What made it best?
- What did another player do that changed your plan? If you fell behind,
  what chances did you see to catch up?
- Where did you have to guess or ask about a rule? What did you expect
  would happen? What information was hard to find?
- What would you try differently next time, and why?

**For people**, follow their lead. When did they first see what made a
good move? When did tension peak or attention wander? What were they
doing during other players' turns? Which components helped or got in the
way? How would they describe the game to a friend, and who would they
play it with? Ask separately about learning the
rules and making good decisions.

**For agents**, ask for a short analysis of the following, allowing
"none observed". Reuse earlier examples.

> Which move, if any, did you keep making regardless of opponents' moves?
> If a strategy looked too strong, what counterplay was available? What
> evidence would weaken your claim? How did the deal, turn order or a
> random event affect a specific choice? What would you vary next game
> to test your explanation?

Finally, ask the game-specific questions prepared before play. Keep
prompted responses distinct from issues players raised on their own.

### Output

In `games/<game>/playtests/YYYY-MM-DD-<name>/`, save:

- `table.json` and `log.jsonl` for games on the cardkit table. Copy them
  from the table folder. `cardkit table replay <that folder>` rebuilds the
  replay page, so the HTML is not committed.
- `ratings.md` with one row per question ID and one column per seat, then
  individual answers in full, including the follow-up questions asked.
  Identify people by seat. Leave human-only rows out of all-agent games.
- `report.md` with the research questions, setup, results, rules report
  and findings. Record the commit, player count, mode and seed if used,
  how rules were taught or read, and each seat's result, first or repeat
  play, and model (agents) or familiarity with similar games (people).
  Link ambiguities, contradictions, mistakes and rulings to log moves or
  notes from the table.

### Reading the answers

Look for agreements, disagreements, individual incidents and strengths
worth preserving. Check claims against moves and the reasons given during
play. Distinguish mechanics, rules or teaching, physical components,
agent tooling and test procedure. For example, a land miscount from a
mixed list in the text view tells us little about physical card layout.

For each important finding, separate the observation and player accounts
from the explanation. Give a plausible alternative, how confident you are
and what to test next. For example, from the first Imperion game:

- **Observation.** Everyone had one card left (log 167). P1 and P3 tied
  on armies and P1 won the tie on card power (175). P1 named round 6 as
  the most engaging moment. P2 and P3 named it the least engaging.
- **Possible explanations.** The forced card play may leave meaningful
  bidding and selection choices for only some seats. Winning or losing
  the contested land may also colour how players remember the round.
- **Confidence and next test.** Low after one game. Vary the deal and
  record each seat's last meaningful choice and alternatives before
  comparing their accounts with the result.

Read scores alongside examples. A high luck or effort score needn't be
good or bad. Treat balance claims as hypotheses, especially when a seat
names what beat it. Seats share a game and often a model. Count repeated
games separately from agreement within one table. Compare like questions
across versions with similar player counts, experience, models and setup.
Keep human and agent responses separate, even on shared questions.
