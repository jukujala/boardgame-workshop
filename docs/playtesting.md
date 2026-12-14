# Playtesting methods and tools

## Choose a method

| Question | Test | What you learn |
|---|---|---|
| Can players learn the rules from the material in the box? | [Blind read](../games/imperion/playtests/2026-12-12-blind-read/report.md) ([how to run](AGENTS_playtesting.md#blind-read)) | Independent readers answer the same situations from the rulebook or the quick-reference cards. Their sources show where the two disagree or leave gaps. |
| Where do players make mistakes or change plans? | [Agent play](../games/imperion/playtests/2026-12-12-agent-game-1/report.md) | One AI agent per seat plays from its own view. A referee checks moves and records questions, missed steps and rulings. |
| How do choices change under a revised rule? | [Engine play](../games/imperion/playtests/2026-12-13-agent-game-8/report.md) | A program prompts each seat for decisions and handles payments, bonuses and scoring. That makes repeated games easier, though prompts can hide rules that are hard to learn. |
| How does the game feel to play? | [Human in the loop](../games/imperion/playtests/2026-12-13-human-game-1/report.md) | A person plays a seat in the browser and can describe pacing, enjoyment and frustration firsthand. |
| How often does a particular seat or starting hand win? | [Bot simulation](../games/imperion/playtests/2026-12-13-simulation-1/report.md) | Many automated games reveal patterns under the bots’ strategies. Repeating the same deals helps compare versions. |

The examples above come from Imperion. At a live table, **who plays** and
**who referees** are separate choices. A person and two agents can play
together with a referee following the written rules or with the engine.
An engine can also fill seats with bots that follow fixed strategies.
A blind read needs only the player materials. Simulation skips the live table.

## Run a playtest

Playtests can take place in person or using the tools in this
repository. Players can be people, agents or a mix of both.

An example flow for a live game:

1. **Before play**, decide what you want to learn.
2. **During play**, observe decisions, difficulties and questions.
3. **After play**, collect individual feedback. The
   [playtest questionnaire](playtest-ratings.md) can help.
4. **Review the findings** and decide what to investigate next.

## Record the results

[Session reports](../games/imperion/playtests/) in this repository
document the version tested, setup, findings and supporting evidence.

- Blind reads preserve the readers’ answers.
- Table games include a move log and player feedback.
- Simulations describe the bots and deals behind the results.

See the [agent instructions](AGENTS_playtesting.md) for running a session.
