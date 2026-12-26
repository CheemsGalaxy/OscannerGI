"""GOOD v3 export for Genshin Optimizer, checked against its import schema."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .gamedata import ELEMENTS
from .parser import ASCENSION_CAPS, SLOT_MAIN, TALENT_CAPS, Artifact, Character, Substat, Weapon

SUBSTATS = {"hp", "hp_", "atk", "atk_", "def", "def_", "eleMas", "enerRech_", "critRate_", "critDMG_"}


def _substats(items: list[Substat]) -> list[dict]:
    return [{"key": s.key, "value": int(s.value) if s.value == int(s.value) else round(s.value, 1)}
            for s in items]


def artifact_to_good(item: Artifact) -> dict:
    good = {
        "setKey": item.set_key,
        "slotKey": item.slot,
        "level": item.level,
        "rarity": item.rarity,
        "mainStatKey": item.main_stat,
        "location": item.location,
        "lock": item.lock,
        "substats": _substats([s for s in item.substats if s.active]),
    }
    if hidden := [s for s in item.substats if not s.active]:
        good["unactivatedSubstats"] = _substats(hidden)
    if item.elixir:
        good["elixirCrafted"] = True
    return good


def weapon_to_good(item: Weapon) -> dict:
    return {"key": item.key, "level": item.level, "ascension": item.ascension,
            "refinement": item.refinement, "location": item.location, "lock": item.lock}


def character_to_good(item: Character) -> dict:
    return {"key": item.key, "level": item.level, "constellation": item.constellation,
            "ascension": item.ascension, "talent": {k: item.talents[k] for k in ("auto", "skill", "burst")}}


def build_good(artifacts: list[Artifact] | None = None, weapons: list[Weapon] | None = None,
               characters: list[Character] | None = None) -> dict:
    """None leaves a category out, so Genshin Optimizer keeps what it already has."""
    good: dict = {"format": "GOOD", "version": 3, "source": "Oscanner"}
    if artifacts is not None:
        good["artifacts"] = [artifact_to_good(a) for a in artifacts if a.complete]
    if weapons is not None:
        good["weapons"] = [weapon_to_good(w) for w in weapons if w.complete]
    if characters is not None:
        good["characters"] = [character_to_good(c) for c in characters if c.complete]
    return good


def validate(good: dict, go_keys: dict[str, list[str]]) -> list[str]:
    """Problems GO would reject or silently replace with a default. Empty means valid."""
    problems = []
    if good.get("format") != "GOOD" or good.get("version") not in (1, 2, 3) \
            or not isinstance(good.get("source"), str):
        problems.append("bad header")
    for i, art in enumerate(good.get("artifacts", [])):
        checks = {
            "setKey": art["setKey"] in go_keys["sets"],
            "slotKey": art["slotKey"] in SLOT_MAIN,
            "level": isinstance(art["level"], int) and 0 <= art["level"] <= 20,
            "rarity": art["rarity"] in (3, 4, 5),
            "mainStatKey": art["mainStatKey"] in SLOT_MAIN.get(art["slotKey"], ()),
            "location": art["location"] in ("", *go_keys["characters"]),
            "lock": isinstance(art["lock"], bool),
            "substats": all(s["key"] in SUBSTATS and s["value"] > 0
                            for s in art["substats"] + art.get("unactivatedSubstats", [])),
        }
        problems += [f"artifacts[{i}].{name}" for name, ok in checks.items() if not ok]
    for i, weapon in enumerate(good.get("weapons", [])):
        level, ascension = weapon["level"], weapon["ascension"]
        checks = {
            "key": weapon["key"] in go_keys["weapons"],
            "ascension": ascension in range(7),
            "level": ascension in range(7) and level <= ASCENSION_CAPS[ascension]
            and level >= (ASCENSION_CAPS[ascension - 1] if ascension else 1),
            "refinement": weapon["refinement"] in range(1, 6),
            "location": weapon["location"] in ("", *go_keys["characters"]),
            "lock": isinstance(weapon["lock"], bool),
        }
        problems += [f"weapons[{i}].{name}" for name, ok in checks.items() if not ok]
    travelers = {f"Traveler{e.capitalize()}" for e in ELEMENTS.values()}
    for i, character in enumerate(good.get("characters", [])):
        level, ascension = character["level"], character["ascension"]
        top = 100 if ascension == 6 else ASCENSION_CAPS[ascension]
        checks = {
            "key": character["key"] in travelers or
            character["key"] in go_keys["characters"] and character["key"] != "Traveler",
            "level": (ASCENSION_CAPS[ascension - 1] if ascension else 1) <= level <= top,
            "constellation": character["constellation"] in range(7),
            "talent": all(1 <= t <= TALENT_CAPS[ascension] for t in character["talent"].values()),
        }
        problems += [f"characters[{i}].{name}" for name, ok in checks.items() if not ok]
    return problems


def write(good: dict, path: Path | None, folder: Path, partial: bool = False) -> Path:
    path = path or folder / f"GOOD_{datetime.now():%Y-%m-%d_%H-%M-%S}.json"
    if partial:
        path = path.with_stem(path.stem + "_PARTIAL")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(good, indent=2), encoding="utf-8")
    return path
