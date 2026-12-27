"""Name lists from AnimeGameData, with an offline cache and a bundled fallback."""
from __future__ import annotations

import gzip
import json
import logging
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import lang as lang_layer
from .config import app_dir

log = logging.getLogger(__name__)

FORMAT = 2  # bump when the names.json layout changes
COMMITS = "https://gitlab.com/api/v4/projects/83871005/repository/commits?ref_name=main&per_page=1"
RAW = "https://gitlab.com/Dimbreath/animegamedata2/-/raw/{commit}/{path}"
GO_CONSTS = ("https://raw.githubusercontent.com/frzyc/genshin-optimizer/master/"
             "libs/gi/consts/src/{name}.ts")
TABLES = ("Avatar", "Weapon", "Reliquary", "ReliquarySet", "ReliquaryAffix", "EquipAffix",
          "AvatarSkillDepot", "AvatarSkill", "AvatarTalent")

BUNDLED = Path(__file__).parent / "data" / "names.json"

WEAPON_TYPES = {
    "WEAPON_SWORD_ONE_HAND": "sword",
    "WEAPON_CLAYMORE": "claymore",
    "WEAPON_POLE": "polearm",
    "WEAPON_BOW": "bow",
    "WEAPON_CATALYST": "catalyst",
}
ELEMENTS = {"Ice": "cryo", "Electric": "electro", "Wind": "anemo", "Fire": "pyro",
            "Water": "hydro", "Rock": "geo", "Grass": "dendro"}
EQUIP_SLOTS = {
    "EQUIP_BRACER": "flower",
    "EQUIP_NECKLACE": "plume",
    "EQUIP_SHOES": "sands",
    "EQUIP_RING": "goblet",
    "EQUIP_DRESS": "circlet",
}
AFFIX_STATS = {
    "FIGHT_PROP_HP": "hp",
    "FIGHT_PROP_HP_PERCENT": "hp_",
    "FIGHT_PROP_ATTACK": "atk",
    "FIGHT_PROP_ATTACK_PERCENT": "atk_",
    "FIGHT_PROP_DEFENSE": "def",
    "FIGHT_PROP_DEFENSE_PERCENT": "def_",
    "FIGHT_PROP_ELEMENT_MASTERY": "eleMas",
    "FIGHT_PROP_CHARGE_EFFICIENCY": "enerRech_",
    "FIGHT_PROP_CRITICAL": "critRate_",
    "FIGHT_PROP_CRITICAL_HURT": "critDMG_",
}


def good_key(name: str) -> str:
    """'Emblem of Severed Fate' -> 'EmblemOfSeveredFate'."""
    words = re.sub(r"['’]", "", name)
    words = re.sub(r"[^\W_]+", lambda m: m[0][0].upper() + m[0][1:], words)
    return re.sub(r"[\W_]", "", words)


def fetch(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "Oscanner", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return gzip.decompress(body) if response.headers.get("Content-Encoding") == "gzip" else body


def go_keys(source: str, arrays: set[str]) -> set[str]:
    """String literals of the named `export const x = [...]` arrays."""
    found: set[str] = set()
    for match in re.finditer(r"export const (\w+)\s*=\s*\[(.*?)\]", source, re.S):
        if match[1] in arrays:
            found |= set(re.findall(r"'(\w+)'", match[2]))
    return found


def kits(tables: dict[str, list], text: dict[str, str]):
    """Function giving an avatar's {element: {talents, boosts}}.

    talents: names of auto, skill and burst. boosts: which of them constellations 3 and 5 raise.
    """
    depots = {row["id"]: row for row in tables["AvatarSkillDepot"]}
    skills = {row["id"]: row for row in tables["AvatarSkill"]}
    stars = {row["talentId"]: row for row in tables["AvatarTalent"]}

    def describe(avatar: dict) -> dict:
        found = {}
        for depot_id in avatar.get("candSkillDepotIds") or [avatar.get("skillDepotId")]:
            depot = depots.get(depot_id, {})
            burst = skills.get(depot.get("energySkill"), {})
            element = ELEMENTS.get(burst.get("costElemType"))
            if not element:
                continue
            ids = dict(zip(("auto", "skill"), depot["skills"]), burst=depot["energySkill"])
            names = {k: text.get(str(skills.get(i, {}).get("nameTextMapHash")), "")
                     for k, i in ids.items()}
            boosts = []
            for star in [*depot.get("talents", []), 0, 0, 0, 0, 0][2:5:2]:
                about = re.sub(r"<[^>]+>", "", text.get(str(stars.get(star, {}).get("descTextMapHash")), ""))
                # The description names the raised talent; the longest name wins if one holds another
                hits = [k for k, name in names.items() if name and name.split(": ", 1)[-1] in about]
                boosts.append(max(hits, key=lambda k: len(names[k]), default=""))
            found[element] = {"talents": names, "boosts": boosts}
        return found
    return describe


def build(tables: dict[str, list], text: dict[str, str]) -> dict:
    """Turn raw game tables into the compact lists the parser needs."""
    def name_of(row: dict) -> str:
        return text.get(str(row.get("nameTextMapHash")), "")

    characters, weapons, pieces, rolls = {}, {}, {}, {}
    describe = kits(tables, text)
    for row in tables["Avatar"]:
        name = name_of(row)
        if (row.get("useType") == "AVATAR_FORMAL" and name and "(" not in name
                and row.get("weaponType") in WEAPON_TYPES):
            characters.setdefault(
                name, {"key": good_key(name), "weaponType": WEAPON_TYPES[row["weaponType"]],
                       "kits": describe(row)})
    for row in tables["Weapon"]:
        name = name_of(row)
        if name and row.get("weaponType") in WEAPON_TYPES:
            weapons[name] = {"key": good_key(name), "rarity": row["rankLevel"],
                             "weaponType": WEAPON_TYPES[row["weaponType"]]}

    affix_names = {row["id"]: name_of(row) for row in tables["EquipAffix"]}
    sets = {}
    for row in tables["ReliquarySet"]:
        name = affix_names.get(row.get("equipAffixId"))
        if name:
            sets[row["setId"]] = name
    for row in tables["Reliquary"]:
        name, slot = name_of(row), EQUIP_SLOTS.get(row.get("equipType"))
        if name and slot and row.get("setId") in sets:
            pieces[name] = {"set": good_key(sets[row["setId"]]), "slot": slot}

    # Depots 301/401/501 hold the possible substat rolls of 3/4/5-star artifacts.
    for row in tables["ReliquaryAffix"]:
        stat, depot = AFFIX_STATS.get(row.get("propType")), row.get("depotId")
        if stat and depot in (301, 401, 501):
            value = row["propValue"]
            is_percent = stat.endswith("_")
            rolls.setdefault(str(depot // 100), {}).setdefault(stat, []).append(
                round(value * 100 if is_percent else value, 4))
    return {"characters": characters, "weapons": weapons, "pieces": pieces,
            "sets": {name: good_key(name) for name in sets.values()}, "rolls": rolls}


def go_lists() -> dict[str, list[str]]:
    """Keys Genshin Optimizer accepts. It often adds a character later than the game data does."""
    with ThreadPoolExecutor(3) as pool:
        files = ("artifact", "weapon", "character")
        artifact, weapon, character = (body.decode("utf-8") for body in pool.map(
            lambda name: fetch(GO_CONSTS.format(name=name), 8), files))
    lists = {
        "sets": go_keys(artifact, {"allArtifactSetKeys"}),
        "weapons": go_keys(weapon, {
            f"allWeapon{t}Keys" for t in ("Sword", "Claymore", "Polearm", "Bow", "Catalyst")}),
        "characters": go_keys(character, {"nonTravelerCharacterKeys"}),
    }
    if not all(lists.values()):
        raise ValueError("Genshin Optimizer key lists changed layout")
    lists["characters"].add("Traveler")
    return {name: sorted(keys) for name, keys in lists.items()}


def download(commit: str, title: str, language: str) -> dict:
    """The game's names. The caller adds the lists of Genshin Optimizer."""
    maps = lang_layer.load(language).TEXT_MAPS
    paths = {f"ExcelBinOutput/{t}ExcelConfigData.json" for t in TABLES}
    paths |= {f"TextMap/{m}" for m in maps}
    with ThreadPoolExecutor(6) as pool:
        raw = {p: pool.submit(fetch, RAW.format(commit=commit, path=p), 60) for p in paths}
        text: dict[str, str] = {}
        for name in maps:
            text.update(json.loads(raw[f"TextMap/{name}"].result()))
        tables = {t: json.loads(raw[f"ExcelBinOutput/{t}ExcelConfigData.json"].result())
                  for t in TABLES}
        data = build(tables, text)
        if not all(data[k] for k in ("characters", "weapons", "pieces", "sets", "rolls")):
            raise ValueError("game data layout changed: a list came out empty")
    return {"format": FORMAT, "language": language, "commit": commit, "version": title, **data}


def _read(path: Path, language: str) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("format") == FORMAT and data.get("language") == language else None


def load(language: str = "en", update: bool = True, cache: Path | None = None) -> dict:
    """Newest available names: online if changed, else cache, else bundled copy.

    The game data and Genshin Optimizer are checked apart: either can be new, or fail, alone."""
    cache = cache or app_dir() / "cache" / f"names_{language}.json"
    local = _read(cache, language) or _read(BUNDLED, language) or {}
    if update:
        newest = dict(local)
        with ThreadPoolExecutor(1) as pool:
            lists = pool.submit(go_lists)
            try:
                head = json.loads(fetch(COMMITS, 8))[0]
                if local.get("commit") != head["id"]:
                    log.info("Updating name lists to %s", head["title"])
                    newest.update(download(head["id"], head["title"], language))
            except Exception as error:  # offline or upstream change: keep working from cache
                log.warning("Name list update failed (%s); using the saved copy", error)
            try:
                newest["go"] = lists.result()
            except Exception as error:
                log.warning("Genshin Optimizer list update failed (%s); using the saved copy", error)
        if newest != local and "characters" in newest and "go" in newest:
            _log_new_keys(local.get("go", {}), newest["go"])
            local = newest
            _save(cache, local)
    if not local:
        raise RuntimeError(f"No name lists for language '{language}' and the download failed")
    return local


def _log_new_keys(old: dict, new: dict) -> None:
    added = [key for kind in new for key in sorted(set(new[kind]) - set(old.get(kind, ())))]
    if old and added:
        log.info("Genshin Optimizer now supports: %s", ", ".join(added))


def _save(cache: Path, names: dict) -> None:
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        temp = cache.with_suffix(".tmp")
        temp.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, cache)
    except OSError as error:
        log.warning("The name lists could not be saved: %s", error)
