"""cardkit command line.

    cardkit build   [game] [-c component] [--id ID] [--force] [--scale N]
    cardkit check   [game] [--json] [--no-browser]
    cardkit preview [game] [--port 8000]
    cardkit export  {pdf,tts,tgc,printenbind,mbprint,mpc,rulebook,all} [game]
    cardkit compare [game] [-c component] [--id ID]
    cardkit diff    <git-ref> [game]
    cardkit info    [game]
    cardkit art     {prompt,generate,sheet,pick} ...
    cardkit table   {new,view,move,tokens,commit,reveal,note,log,replay,rules,...} ...

[game] is a name under games/, a path to a folder with game.yaml, or omitted
when run inside a game folder or when only one game exists.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from cardkit.project import GameError, load_game


def _print_issues(issues, as_json=False) -> None:
    if as_json:
        print(json.dumps([i.to_dict() for i in issues], indent=2))
        return
    # The same problem on many cards (e.g. a layout element near the edge) is
    # one line listing the cards, so a new problem does not get buried.
    order = {"error": 0, "warning": 1, "info": 2}
    groups: dict[tuple, list] = {}
    for issue in issues:
        groups.setdefault((issue.level, issue.component or "", issue.message), []).append(issue.card)
    for (level, comp, message), cards in sorted(groups.items(), key=lambda g: (order.get(g[0][0], 3), g[0][1], g[0][2])):
        cards = sorted({c for c in cards if c is not None}, key=_num)
        if len(cards) > 1:
            shown = ", ".join(cards[:8]) + (", ..." if len(cards) > 8 else "")
            where = f"{comp} ({len(cards)} cards: {shown})"
        else:
            where = "/".join(x for x in (comp, cards[0] if cards else None) if x)
        print(f"{level.upper():7} {where + ': ' if where else ''}{message}")


def _num(card_id):
    try:
        return (0, int(card_id))
    except (TypeError, ValueError):
        return (1, str(card_id))


def cmd_build(args) -> int:
    from cardkit.backends import render
    from cardkit.browser import RenderOptions

    game = load_game(args.game)
    t0 = time.time()
    scale = args.scale or 1.0
    out_dir = game.build_dir / ("png" if scale == 1.0 else f"png@{scale:g}x")
    result = render(game, args.component, RenderOptions(scale=scale, out_dir=out_dir), args.id, args.force)
    _print_issues(result.issues)
    print(
        f"{len(result.rendered)} rendered, {len(result.cached)} unchanged "
        f"in {time.time() - t0:.1f}s -> {out_dir}"
    )
    if args.id:
        for path in result.rendered + result.cached:
            print(path)
    return 1 if any(i.level == "error" for i in result.issues) else 0


def cmd_check(args) -> int:
    from cardkit.check import check_game

    try:
        game = load_game(args.game)
    except GameError as e:
        issues = [{"level": "error", "message": str(e)}]
        print(json.dumps(issues) if args.json else f"ERROR   {e}")
        return 1
    issues = check_game(game, browser=not args.no_browser)
    _print_issues(issues, args.json)
    errors = sum(i.level == "error" for i in issues)
    warnings = sum(i.level == "warning" for i in issues)
    if not args.json:
        print(f"{errors} errors, {warnings} warnings")
    return 1 if errors else 0


def cmd_preview(args) -> int:
    from cardkit.preview import serve

    serve(args.game, port=args.port, open_browser=not args.no_open)
    return 0


def cmd_export(args) -> int:
    from cardkit import export

    if args.target != "tgc" and args.component:
        print("ERROR   -c works with the tgc target only")
        return 2
    if (args.replace or args.secrets) and not (args.upload or args.dry_run):
        print("ERROR   --replace and --secrets need --upload or --dry-run")
        return 2
    game = load_game(args.game)
    targets = ["pdf", "tts", "tgc", *export.PRINTERS, "rulebook"] if args.target == "all" else [args.target]
    if any(t != "rulebook" for t in targets):
        rc = cmd_build(argparse.Namespace(game=args.game, component=None, id=None, force=False, scale=None))
        if rc:
            print("export stopped: build has errors")
            return rc
        game = load_game(args.game)
    errors = 0
    for target in targets:
        if target == "pdf":
            paths, issues = export.export_pdf(game, backs=args.backs)
        elif target == "tts":
            paths, issues = export.export_tts(game)
        elif target == "tgc":
            paths, issues = export.export_tgc(
                game, upload=args.upload, secrets=args.secrets, replace=args.replace, dry_run=args.dry_run,
                only=args.component,
            )
        elif target in export.PRINTERS:
            paths, issues = export.export_printer(game, target)
        elif target == "rulebook":
            paths, issues = export.export_rulebook(game)
        _print_issues(issues)
        errors += sum(i.level == "error" for i in issues)
        if not paths:
            print(f"{target}: nothing to export")
        elif len(paths) == 1:
            print(f"{target}: {paths[0]}")
        else:
            common = Path(os.path.commonpath([str(p) for p in paths]))
            print(f"{target}: {len(paths)} files in {common}")
    return 1 if errors else 0


def _report_comparisons(results, game) -> int:
    for c in sorted(results, key=lambda c: (c.component, _num(c.card_id))):
        print(f"{c.component}/{c.card_id:6} {c.score:6.2f}")
    if results:
        mean = sum(c.score for c in results) / len(results)
        out = results[0].sheet.parent.parent
        print(f"{len(results)} cards, mean difference {mean:.2f}, worst {results[0].component}/"
              f"{results[0].card_id} {results[0].score:.2f}")
        print(f"side by side: {out}/<component>/<id>.png, worst ten: {out}/worst.png")
    else:
        print("nothing to compare")
    return 0


def cmd_compare(args) -> int:
    from cardkit.compare import compare_dirs, reference_pairs

    rc = cmd_build(argparse.Namespace(game=args.game, component=args.component, id=args.id, force=False, scale=None))
    game = load_game(args.game)
    return _report_comparisons(compare_dirs(game, reference_pairs(game, args.component, args.id)), game) or rc


def cmd_diff(args) -> int:
    from cardkit.compare import build_at_ref, compare_dirs, ref_pairs_from_dir

    cmd_build(argparse.Namespace(game=args.game, component=args.component, id=None, force=False, scale=None))
    game = load_game(args.game)
    base = build_at_ref(game, args.ref)
    pairs = ref_pairs_from_dir(game, base, args.component)
    results = [c for c in compare_dirs(game, pairs, "diff") if c.score > 0.01]
    print(f"{len(results)} of {len(pairs)} cards changed since {args.ref}")
    return _report_comparisons(results, game)


def cmd_simulate(args) -> int:
    from cardkit.simulate import load_engine, report, run

    game = load_game(args.game)
    engine = load_engine(game)
    bots = (args.bots or next(iter(engine.BOTS))).split(",")
    r = run(game, args.n, args.players, bots, args.variant, args.seed)
    print(json.dumps(r, indent=2) if args.json else report(r))
    return 0


def cmd_info(args) -> int:
    game = load_game(args.game)
    print(f"{game.title}  ({game.root})")
    for comp in game.components.values():
        if comp.rendered:
            f = comp.face
            print(
                f"  {comp.name:18} {len(comp.rows):3} designs, {comp.total:3} cards, "
                f"face {f['px'][0]}x{f['px'][1]} px, data {comp.config.get('data')}"
            )
        else:
            print(f"  {comp.name:18} {comp.total:3} x {comp.kind}: {comp.config.get('description', '')}")
    ids = game.assets.ids()
    placeholders = [a for a in ids if game.assets.is_placeholder(a)]
    print(f"  assets: {len(ids) - len(placeholders)} with a file, {len(placeholders)} placeholders"
          + (f" ({', '.join(placeholders)})" if placeholders else ""))
    from cardkit.art.work import stale_assets

    stale = stale_assets(game)
    if stale:
        print(f"  stale generated assets: {len(stale)}")
        for asset_id, why in stale:
            print(f"    {asset_id}: {why}")
    return 0


# ---------------------------------------------------------------- art


def _art_setup(args, final=False):
    from cardkit.art.models import get_model
    from cardkit.art.prompt import assemble
    from cardkit.art.slot import resolve_slot
    from cardkit.art.style import load_style

    game = load_game(args.game)
    guide = load_style(game)
    prompt = assemble(game, args.asset, guide, note=getattr(args, "note", None),
                      extra_refs=[Path(r) for r in getattr(args, "ref", None) or []])
    slot = resolve_slot(game, args.asset, guide)
    model = get_model(getattr(args, "model", None) or (prompt.style.model if prompt.style else None))
    plan = model.plan(slot, final=final)
    return game, prompt, slot, model, plan


def _print_art(game, prompt, slot, model, plan) -> None:
    from cardkit.art.work import candidates_dir

    print(f"asset:   {prompt.asset_id} (kind {prompt.kind})")
    print(f"slot:    {slot.describe()}")
    print(f"model:   {model.name} -> {plan.describe()}")
    if prompt.style and prompt.style.background:
        print(f"background: {prompt.style.background}")
    refs = ", ".join(str(Path(os.path.relpath(r))) for r in prompt.references) or "none"
    print(f"refs:    {refs}")
    print(f"hash:    {prompt.hash}")
    print(f"folder:  {candidates_dir(game, prompt.asset_id)}")
    print()
    print(prompt.text)


def cmd_art_prompt(args) -> int:
    game, prompt, slot, model, plan = _art_setup(args, final=args.final)
    issues = prompt.issues + slot.issues
    if args.json:
        from cardkit.art.work import candidates_dir

        print(json.dumps({
            "asset": prompt.asset_id, "kind": prompt.kind, "prompt": prompt.text, "prompt_hash": prompt.hash,
            "references": [str(r) for r in prompt.references], "slot": slot.to_dict(),
            "model": model.name, "request": plan.to_dict(),
            "folder": str(candidates_dir(game, prompt.asset_id)),
            "issues": [i.to_dict() for i in issues],
        }, indent=2))
    else:
        _print_issues(issues)
        _print_art(game, prompt, slot, model, plan)
    return 1 if any(i.level == "error" for i in issues) else 0


def cmd_art_generate(args) -> int:
    from cardkit.art.work import generate_candidates

    game, prompt, slot, model, plan = _art_setup(args, final=args.final)
    issues = prompt.issues + slot.issues
    _print_issues(issues)
    if any(i.level == "error" for i in issues):
        print("generate stopped: fix the errors first")
        return 1
    if args.dry_run:
        _print_art(game, prompt, slot, model, plan)
        return 0
    print(f"{args.n} x {model.name} {plan.describe()} ...")
    t0 = time.time()
    paths = generate_candidates(game, prompt, slot, model, plan, args.n, quality=args.quality, note=args.note)
    for p in paths:
        print(p)
    print(f"{len(paths)} candidates in {time.time() - t0:.0f}s; look at them with: cardkit art sheet {game.id} {args.asset}")
    _print_cost(game, paths)
    return 0


def _print_cost(game, paths) -> None:
    from cardkit.art.work import spent

    costs = [json.loads(p.with_suffix(".json").read_text()).get("cost_usd") for p in paths]
    known = [c for c in costs if c is not None]
    run = f"${sum(known):.2f}" + (f" (+{len(costs) - len(known)} without a price)" if len(known) < len(costs) else "")
    total, count, unknown = spent(game)
    print(f"cost: {run} this run; ${total:.2f} for {count} candidates of {game.id} in work/art"
          + (f" ({unknown} without a price)" if unknown else ""))


def cmd_art_sheet(args) -> int:
    import webbrowser

    from cardkit.art.sheet import build_sheet

    game = load_game(args.game)
    path = build_sheet(game, args.assets)
    print(path)
    if not args.no_open:
        webbrowser.open(path.resolve().as_uri())
    return 0


def cmd_art_pick(args) -> int:
    from cardkit.art.slot import resolve_slot
    from cardkit.art.style import load_style
    from cardkit.art.work import pick

    game = load_game(args.game)
    guide = load_style(game)
    slot = resolve_slot(game, args.asset, guide)
    _print_issues(slot.issues)
    if any(i.level == "error" for i in slot.issues):
        return 1
    path = pick(game, args.asset, args.candidate, slot, guide)
    print(f"{args.asset}: candidate {args.candidate} -> {path}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cardkit", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("build", help="render cards to PNG (only what changed)")
    p.add_argument("game", nargs="?")
    p.add_argument("-c", "--component", action="append", help="only this component (repeatable)")
    p.add_argument("--id", action="append", help="only this card id (repeatable)")
    p.add_argument("--force", action="store_true", help="ignore the render cache")
    p.add_argument("--scale", type=float, help="resolution multiplier, e.g. 2 for 600 DPI (to build/png@2x)")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("check", help="validate data, assets, templates and text layout")
    p.add_argument("game", nargs="?")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--no-browser", action="store_true", help="skip the layout checks")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("preview", help="live-reloading preview of every card in the browser")
    p.add_argument("game", nargs="?")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("export", help="print-and-play PDF, Tabletop Simulator, The Game Crafter, card printers (docs/printers.md), rulebook")
    p.add_argument("target", choices=["pdf", "tts", "tgc", "printenbind", "mbprint", "mpc", "rulebook", "all"])
    p.add_argument("game", nargs="?")
    p.add_argument("--backs", action="store_true", help="pdf: add back pages for duplex printing")
    p.add_argument("--upload", action="store_true", help="tgc: upload to each component's deck_id (docs/tgc.md)")
    p.add_argument("--dry-run", action="store_true", help="tgc: log in and check the decks, change nothing")
    p.add_argument("--replace", action="store_true", help="tgc: delete the decks' cards before uploading")
    p.add_argument("--secrets", help="tgc: JSON with api_key_id, username, password (default tgc_secrets.json)")
    p.add_argument("-c", "--component", action="append", help="tgc: only this component; repeat for more")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("compare", help="compare cards with reference images in <game>/reference/")
    p.add_argument("game", nargs="?")
    p.add_argument("-c", "--component", action="append")
    p.add_argument("--id", action="append")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("diff", help="compare cards with the same game at another git commit")
    p.add_argument("ref", help="git commit, branch or tag")
    p.add_argument("game", nargs="?")
    p.add_argument("-c", "--component", action="append")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("info", help="summary of a game's components and assets")
    p.add_argument("game", nargs="?")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("simulate", help="play many games with the game's engine.py and bots; win rates and features")
    p.add_argument("game", nargs="?")
    p.add_argument("-n", type=int, default=1000, help="games to play (default 1000)")
    p.add_argument("--players", type=int, default=3)
    p.add_argument("--bots", default=None, help="one bot for every seat, or one per seat: greedy,greedy,cheap")
    p.add_argument("--variant", default=None, help="a rule variant from engine.py (default: the rulebook)")
    p.add_argument("--seed", type=int, default=0, help="game k uses seed k + this (default 0)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_simulate)

    art = sub.add_parser("art", help="generate assets with image models: prompt, generate, sheet, pick")
    art_sub = art.add_subparsers(dest="art_command", required=True)

    def art_common(p):
        p.add_argument("game")
        p.add_argument("asset")
        p.add_argument("--model", help="a model in cardkit/art/models.yaml (default: the kind's model in style.md)")
        p.add_argument("--final", action="store_true", help="one resolution tier higher, for a final")
        p.add_argument("--note", help='extra direction for this attempt, e.g. "less fog"')
        p.add_argument("--ref", action="append", help="another reference image (repeatable)")

    p = art_sub.add_parser("prompt", help="show the assembled prompt, slot and request")
    art_common(p)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_art_prompt)

    p = art_sub.add_parser("generate", help="generate candidates into work/art/<game>/<asset>/")
    art_common(p)
    p.add_argument("-n", type=int, default=4, help="number of candidates (default 4)")
    p.add_argument("--quality", help="openai: low | medium | high | xhigh | max (default in models.yaml)")
    p.add_argument("--dry-run", action="store_true", help="show what would be sent, send nothing")
    p.set_defaults(func=cmd_art_generate)

    p = art_sub.add_parser("sheet", help="contact sheet: candidates inside the real cards")
    p.add_argument("game")
    p.add_argument("assets", nargs="*", help="default: every asset with candidates")
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(func=cmd_art_sheet)

    p = art_sub.add_parser("pick", help="post-process a candidate into assets/ and record provenance")
    p.add_argument("game")
    p.add_argument("asset")
    p.add_argument("candidate", help="candidate name, e.g. 3")
    p.set_defaults(func=cmd_art_pick)

    from cardkit.table.cli import register as register_table
    from cardkit.table.core import TableError

    register_table(sub)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except TableError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except GameError as e:
        print(f"ERROR   {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
