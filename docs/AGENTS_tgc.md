# Uploading cards to The Game Crafter

Use the [printing guide](tgc.md) for account setup and proofing. Run
commands from the repository root. Examples use Imperion.

## Configure the decks

1. Read `games/<game>/game.yaml`. For each component with an `exports.tgc`
   target, give the user its name, TGC product and total copies (sum of
   card counts). Check product names and aliases in [sizes.py](../cardkit/sizes.py).
2. Ask the user to create any missing decks and identify which URL goes
   with each component. Use a separate deck for each, even if products match.
3. Take the last path segment of each deck URL and set `deck_id` under the
   component's existing `exports.tgc`. Preserve its layout settings. Components
   without a deck ID get local images only.

## Check the upload

```bash
uv run cardkit export tgc imperion --dry-run
uv run cardkit export tgc imperion --dry-run --replace -c land_card
```

Use the same selection and replacement flags you intend to upload with.
Repeat `-c` for multiple components. For local images only, omit `--dry-run`
and `--replace`. Find the PNGs in `games/<game>/build/export/tgc/<component>/`.

Cardkit reads `tgc_secrets.json` from the current directory. In a worktree,
pass `--secrets /path/to/tgc_secrets.json` on both the dry run and upload.
If credentials are missing, point the user to [account setup](tgc.md#set-up-your-account-once).
Never ask for the password in chat.

Compare the planned deck names, deletions and card totals with the request.
Resolve unexpected skips or mismatches before uploading. A nonempty deck
needs explicit replacement authorization. The dry run does not check for
unrelated files in the [upload folder](tgc.md#upload-or-update-cards).

## Upload and hand off

```bash
uv run cardkit export tgc imperion --upload
uv run cardkit export tgc imperion --upload --replace -c land_card
```

The first command fills empty decks. The second deletes and rebuilds only
the land deck. Choose the command that matches the checked plan.

If a check fails, correct the reported problem and repeat the dry run.
An interrupted upload can leave a partial deck. Identify affected decks,
check them with `--dry-run --replace -c <component>` and retry only those
the user authorized replacing.

Report the uploaded counts, skipped components and warnings. Return the
printed deck links so the user can proof the cards and order.
