"""`cardkit simulate <game>`: play many games headless with a game's engine and bots.

A game takes part by having `games/<game>/engine.py` with:

    BOTS                     {name: bot class}
    simulate(game, players, seed, bots) -> {
        "scores":   {seat: points},
        "features": {seat: {name: number}},   e.g. the power of the starting hand
        "events":   {name: number},           per game, e.g. share of rounds tied
        "cards":    {kind: {seat: {card: points, None, or a list of points}}},
                    optional, e.g. the lands each seat took at the end and what each
                    scored; a card is a design, a list its copies in that seat
    }

and, only while a rule change is being compared, VARIANTS (rule variants, the
first the rulebook), with simulate taking a fifth argument, the variant.

This module only aggregates: who wins by seat and by bot, how each feature
relates to the result, the mean of each event, and per card of each kind how often
a seat held it, how often that seat won, and the mean points it scored. Seeds are 1..n (offset by
--seed), so a run is repeatable, and game k is the deal of
`cardkit table new <game> --seed k`.
"""

from __future__ import annotations

import importlib.util
import statistics
import sys
import time
from collections import defaultdict


def load_engine(game):
    path = game.root / "engine.py"
    if not path.exists():
        raise SystemExit(f"{game.id} has no engine.py, so it cannot be simulated")
    name = f"cardkit_engine_{game.id}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up while it loads
    spec.loader.exec_module(module)
    return module


def _wins(scores: dict) -> dict:
    """A share of the win per seat: 1 for the sole winner, split on a tie."""
    top = max(scores.values())
    winners = [s for s, v in scores.items() if v == top]
    return {s: (1 / len(winners) if s in winners else 0.0) for s in scores}


def _corr(xs: list, ys: list) -> float | None:
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return statistics.correlation(xs, ys)


def run(game, n: int, players: int, bots: list, variant: str | None = None, seed: int = 0) -> dict:
    engine = load_engine(game)
    variants = getattr(engine, "VARIANTS", None)
    if variant is not None and variant not in (variants or ()):
        raise SystemExit(f"variant must be one of {', '.join(variants)}" if variants
                         else f"{game.id}'s engine.py has one rule set, no variants")
    if variants and variant is None:
        variant = variants[0]
    unknown = [b for b in bots if b not in engine.BOTS]
    if unknown:
        raise SystemExit(f"unknown bot {unknown[0]!r}; bots are {', '.join(engine.BOTS)}")
    if len(bots) == 1:
        bots = bots * players
    if len(bots) != players:
        raise SystemExit(f"give one bot, or one per seat ({players})")
    if n < 1:
        raise SystemExit("-n must be at least 1")

    start = time.monotonic()
    by_seat = defaultdict(lambda: {"win": 0.0, "score": []})
    by_bot = defaultdict(lambda: {"win": 0.0, "games": 0})
    feats = defaultdict(lambda: {"x": [], "score": [], "win": [], "top_win": 0.0, "bottom_win": 0.0})
    events = defaultdict(list)
    cards = defaultdict(lambda: defaultdict(lambda: {"held": 0, "win": 0.0, "points": []}))
    margins = []
    for k in range(seed + 1, seed + n + 1):
        r = engine.simulate(game, players, k, bots, *([variant] if variants else []))
        wins = _wins(r["scores"])
        ordered = sorted(r["scores"].values(), reverse=True)
        margins.append(ordered[0] - ordered[1])
        for i, (s, v) in enumerate(r["scores"].items()):
            by_seat[s]["win"] += wins[s]
            by_seat[s]["score"].append(v)
            by_bot[bots[i]]["win"] += wins[s]
            by_bot[bots[i]]["games"] += 1
        names = next(iter(r["features"].values())).keys() if r["features"] else []
        for name in names:
            vals = {s: f[name] for s, f in r["features"].items()}
            f = feats[name]
            for s, x in vals.items():
                f["x"].append(x)
                f["score"].append(r["scores"][s])
                f["win"].append(wins[s])
            # a group tied on the feature shares its wins; when every seat ties, each group
            # is everyone, so the game counts at the fair share for both
            hi, lo = max(vals.values()), min(vals.values())
            his = [s for s, x in vals.items() if x == hi]
            los = [s for s, x in vals.items() if x == lo]
            f["top_win"] += sum(wins[s] for s in his) / len(his)
            f["bottom_win"] += sum(wins[s] for s in los) / len(los)
        for name, v in r["events"].items():
            events[name].append(v)
        for kind, by_seat_cards in r.get("cards", {}).items():
            holders = defaultdict(set)  # a game counts once per card, however many seats or copies
            for s, held in by_seat_cards.items():
                for card, points in held.items():
                    holders[card].add(s)
                    cards[kind][card]["points"] += [p for p in (points if isinstance(points, list) else [points])
                                                    if p is not None]
            for card, seats in holders.items():
                cards[kind][card]["held"] += 1
                cards[kind][card]["win"] += sum(wins[s] for s in seats)

    return {
        "game": game.id, "games": n, "players": players, "bots": bots, "variant": variant,
        "seconds": round(time.monotonic() - start, 1),
        "seats": {s: {"win rate": d["win"] / n, "mean score": statistics.mean(d["score"]),
                      "sd": statistics.pstdev(d["score"])} for s, d in by_seat.items()},
        "bot win rates": {b: d["win"] / d["games"] for b, d in by_bot.items()},
        "margin": {"mean": statistics.mean(margins), "ties": sum(m == 0 for m in margins) / n,
                   "within 1": sum(m <= 1 for m in margins) / n},
        "features": {name: {"corr with score": _corr(f["x"], f["score"]),
                            "win rate, highest": f["top_win"] / n,
                            "win rate, lowest": f["bottom_win"] / n}
                     for name, f in feats.items()},
        "events": {name: statistics.mean(v) for name, v in events.items()},
        "cards": {kind: {card: {"held": c["held"] / n, "win rate": c["win"] / c["held"],
                                "mean points": statistics.mean(c["points"]) if c["points"] else None}
                         for card, c in sorted(by_card.items())}
                  for kind, by_card in cards.items()},
    }


def report(r: dict, top: int = 5) -> str:
    fair = 1 / r["players"]
    out = [f"{r['game']}: {r['games']} games, {r['players']} players, bots {', '.join(r['bots'])}, "
           f"variant {r['variant']} ({r['seconds']} s)", "",
           f"Seats (a fair share is {fair:.0%}):"]
    for s, d in r["seats"].items():
        out.append(f"  {s}: wins {d['win rate']:.1%}, mean score {d['mean score']:.2f} (sd {d['sd']:.2f})")
    if len(r["bot win rates"]) > 1:
        out.append("Bots, win rate per seat played:")
        out += [f"  {b}: {w:.1%}" for b, w in r["bot win rates"].items()]
    m = r["margin"]
    out.append(f"Winning margin: mean {m['mean']:.2f} points; tied for first {m['ties']:.1%}; "
               f"within 1 point {m['within 1']:.1%}")
    out.append("Features (per seat):")
    for name, f in r["features"].items():
        c = "n/a" if f["corr with score"] is None else f"{f['corr with score']:+.2f}"
        out.append(f"  {name}: correlation with score {c}; the seat with the highest wins "
                   f"{f['win rate, highest']:.1%}, the lowest {f['win rate, lowest']:.1%}")
    out.append("Events (mean per game):")
    out += [f"  {name}: {v:.1%}" if v <= 1 else f"  {name}: {v:.2f}" for name, v in r["events"].items()]
    for kind, by_card in r.get("cards", {}).items():
        out += ["", *_card_lines(kind, by_card, fair, top)]
    return "\n".join(out)


def _card_lines(kind: str, by_card: dict, fair: float, top: int) -> list:
    """The cards whose holder won most and least often, leaving out rare ones (held in
    under 5% of games), whose rates are mostly noise. All of them are in --json."""
    common = {c: d for c, d in by_card.items() if d["held"] >= 0.05}
    ranked = sorted(common, key=lambda c: -common[c]["win rate"])
    shown = ranked if len(ranked) <= 2 * top else ranked[:top] + [None] + ranked[-top:]
    out = [f"{kind}: how often a seat had it, and how often that seat won (a fair share is {fair:.0%}):"]
    for c in shown:
        if c is None:
            out.append("  ...")
            continue
        d = common[c]
        pts = "" if d["mean points"] is None else f", {d['mean points']:.2f} points"
        out.append(f"  {c}: in {d['held']:.0%} of games, wins {d['win rate']:.1%}{pts}")
    if len(common) < len(by_card):
        out.append(f"  ({len(by_card) - len(common)} rarer cards left out)")
    return out
