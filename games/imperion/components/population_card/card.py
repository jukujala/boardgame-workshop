"""Derived fields for population cards. Gameplay data stays in the CSV."""


def derive(card: dict, game: dict) -> dict:
    power = card["power"]
    # 6 and 9 read the same upside down; the dot tells them apart.
    label = f"{power}." if power in (6, 9) else str(power)
    return {"power_label": label}
