"""AI-generated assets: style, prompt, slot, generation, contact sheet, pick.

    games/<game>/style.md        how each kind of asset looks (```art-style blocks)
    assets/assets.yaml           what each asset shows (description), optional slot override
    work/art/<game>/<asset_id>/  candidates and their sidecar JSON (not committed)
    assets/provenance.yaml       prompt hash, model and date of each picked file

See docs/design.md ("Art generation") for the design, and AGENTS.md for use.
"""
