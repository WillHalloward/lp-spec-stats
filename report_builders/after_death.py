"""Casts the log credits to a player who is dead.

The builders read a battle rez as "the player cast something again". A demon
hunter's Shattered Souls drops a soul as they die and is logged as their own
cast, up to two and a half seconds after the death, so it can't count as one.
"""
from __future__ import annotations

SHATTERED_SOULS = {209693, 228537}


def shows_alive(cast: dict) -> bool:
    return cast.get("abilityGameID") not in SHATTERED_SOULS
