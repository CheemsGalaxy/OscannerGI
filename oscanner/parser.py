"""Turns OCR text and card colours into items. No screen or game access here."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from rapidfuzz import fuzz, process

from . import lang as lang_layer
from .config import Config
from .ocr import Line, Ocr
from .regions import Layout, detect

MAX_LEVEL = {3: 12, 4: 16, 5: 20}
# Name-bar colours by rarity, RGB (Inventory Kamera)
RARITY_COLORS = {5: (188, 105, 50), 4: (161, 86, 224), 3: (81, 127, 203),
                 2: (42, 143, 114), 1: (114, 119, 138)}
EQUIPPED_COLOR = (255, 231, 187)
LOCKED_COLOR = (70, 80, 100)
ELIXIR_COLOR = (220, 192, 255)
SET_NAME_COLOR = (92, 178, 86)
LEVEL_BOX_COLOR = (57, 68, 79)
ASCENSION_CAPS = (20, 40, 50, 60, 70, 80, 90)  # highest weapon level per ascension
TALENT_CAPS = (1, 1, 2, 4, 6, 8, 10)  # highest talent level per ascension, without bonuses
SLOT_MAIN = {
    "flower": {"hp"},
    "plume": {"atk"},
    "sands": {"hp_", "def_", "atk_", "eleMas", "enerRech_"},
    "goblet": {"hp_", "def_", "atk_", "eleMas", "physical_dmg_", "anemo_dmg_", "geo_dmg_",
               "electro_dmg_", "hydro_dmg_", "pyro_dmg_", "cryo_dmg_", "dendro_dmg_"},
    "circlet": {"hp_", "def_", "atk_", "eleMas", "critRate_", "critDMG_", "heal_"},
}


@dataclass
class Substat:
    key: str
    value: float
    active: bool = True


@dataclass
class Artifact:
    set_key: str = ""
    slot: str = ""
    rarity: int = 0
    level: int = -1
    main_stat: str = ""
    substats: list[Substat] = field(default_factory=list)
    location: str = ""
    lock: bool = False
    elixir: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """False if exporting it would make Genshin Optimizer fill in wrong defaults."""
        return bool(self.set_key and self.slot and self.main_stat
                    and self.level >= 0 and self.rarity in MAX_LEVEL)


@dataclass
class Weapon:
    key: str = ""
    name: str = ""  # as read, for messages
    rarity: int = 0
    weapon_type: str = ""
    level: int = -1
    ascension: int = -1
    refinement: int = 1
    location: str = ""
    owner_exact: bool = False  # the name matched letter by letter
    equipped: bool = False
    lock: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return bool(self.key and self.level >= 1 and self.ascension >= 0)

    @property
    def is_weapon(self) -> bool:
        """Enhancement ores share the bag: no weapon name and no 'Lv. x/y'."""
        return bool(self.key or self.level >= 0 or self.equipped)


@dataclass
class Character:
    key: str = ""  # as in Genshin Optimizer's character list, e.g. TravelerAnemo
    owner_key: str = ""  # as used for item owners, e.g. Traveler
    name: str = ""
    element: str = ""
    level: int = -1
    ascension: int = -1
    constellation: int = -1
    talents: dict[str, int] = field(default_factory=dict)  # auto, skill, burst without bonuses
    supported: bool = True
    warnings: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return bool(self.key and self.supported and self.level >= 1 and self.ascension >= 0
                    and self.constellation >= 0 and len(self.talents) == 3)


def normalize(text: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text)).casefold()


LOOKALIKES = str.maketrans({"i": "l", "1": "l", "0": "o"})  # 'Iansan' is read as 'lansan'


def _closeness(image: np.ndarray, rgb: tuple[int, int, int], limit: int) -> float:
    """Share of pixels within `limit` of a colour on every channel."""
    diff = np.abs(image.astype(int) - np.array(rgb[::-1]))
    return float((diff.max(axis=2) <= limit).mean())


def read_rarity(title: np.ndarray) -> int:
    background = np.median(title.reshape(-1, 3), axis=0)[::-1]  # median ignores the white text
    return min(RARITY_COLORS, key=lambda r: float(np.sum((background - RARITY_COLORS[r]) ** 2)))


@lru_cache(maxsize=None)
def _roll_sums(rolls: tuple[float, ...], count: int) -> frozenset[int]:
    """Every total (x10000) reachable with exactly `count` rolls."""
    if count == 0:
        return frozenset({0})
    return frozenset(total + round(r * 10000)
                     for total in _roll_sums(rolls, count - 1) for r in rolls)


class Parser:
    MIN_SCORE = 75
    MIN_MARGIN = 5  # best match must beat the runner-up by this much

    def __init__(self, names: dict, config: Config | None = None) -> None:
        self.names = names
        self.config = config or Config()
        self.lang = lang_layer.load(self.config.language)
        self.pieces = {normalize(n): p for n, p in names["pieces"].items()}
        self.sets = {normalize(n): k for n, k in names["sets"].items()}
        self.owners = {normalize(n): c["key"] for n, c in names["characters"].items()}
        self.kits = {c["key"]: c["kits"] for c in names["characters"].values()}
        self.weapons = {normalize(n): w for n, w in names["weapons"].items()}
        self.wields = {c["key"]: c["weaponType"] for c in names["characters"].values()}
        # Players can rename these two, so their real names come from the config.
        for default, custom in (("Traveler", self.config.traveler_name),
                                ("Wanderer", self.config.wanderer_name)):
            self.owners[normalize(default)] = default
            if normalize(custom):
                self.owners[normalize(custom)] = default
        # Known so that they are not mistaken for someone else; GO does not support them.
        self.owners.update({normalize(n): "Manekin" for n in self.config.manekin_names if normalize(n)})

    # ---- matching ----

    def match(self, text: str, choices: dict[str, object], min_score: float | None = None):
        """Value of the closest key, or None when unsure. Never returns the raw text."""
        text = normalize(text)
        if not text:
            return None
        if text in choices:
            return choices[text]
        folded = text.translate(LOOKALIKES)
        same = [key for key in choices if key.translate(LOOKALIKES) == folded]
        if len(same) == 1:
            return choices[same[0]]
        best = process.extract(text, choices.keys(), scorer=fuzz.ratio, limit=5)
        if not best or best[0][1] < (min_score or self.MIN_SCORE):
            return None
        value = choices[best[0][0]]
        rival = next((score for key, score, _ in best[1:] if choices[key] != value), 0)
        return value if best[0][1] - rival >= self.MIN_MARGIN else None

    def owner(self, text: str) -> tuple[str, str | None]:
        """(GOOD location, warning) from the 'Equipped: X' strip."""
        found = re.match(self.lang.EQUIPPED, text.strip(), re.I)
        if not found:
            return "", None
        name = found["name"].strip()
        key = self.match(name, self.owners)
        if key is None:
            return "", f"unknown owner '{name}' (check the Traveler, Wanderer and Manekin names in the config)"
        if key not in self.names["go"]["characters"]:
            return "", f"owner '{name}' is not supported by Genshin Optimizer"
        return key, None

    # ---- stats ----

    def valid_roll(self, rarity: int, key: str, value: float) -> bool:
        """Can this substat value exist? Allows for display rounding."""
        rolls = tuple(self.names["rolls"].get(str(rarity), {}).get(key, ()))
        if not rolls:
            return True
        unit = 0.1 if key.endswith("_") else 1
        slack = round((unit / 2 + 0.012) * 10000)
        target = round(value * 10000)
        return any(abs(total - target) <= slack
                   for count in range(1, 7) for total in _roll_sums(rolls, count))

    def substat(self, text: str, rarity: int) -> tuple[Substat, str | None] | None:
        """Parse 'CRIT Rate+3.9%'. None if the line is not a substat."""
        found = re.match(r"^[^A-Za-z]*([A-Za-z][A-Za-z .]*?)\s*[+＋]\s*(\d[\d.,\s]*)(%?)(.*)$",
                         unicodedata.normalize("NFKC", text))
        if not found:
            return None
        name, number, percent, rest = found.groups()
        key = self.match(name, self.lang.SUBSTATS)
        if not key:
            return None
        number = re.sub(r"\s", "", number).rstrip(".,")
        # Flat values are whole numbers, so 'ATK+5.8' has merely lost its percent sign.
        is_percent = bool(percent) or key.endswith("_") or bool(re.search(r"[.,]\d$", number))
        if is_percent:
            key = key if key.endswith("_") else key + "_"
            if key == "eleMas_":
                return None
            number = number.replace(",", ".")
            value = float(number) if number.count(".") <= 1 else float(number.replace(".", "")) / 10
        else:
            value = float(re.sub(r"[.,]", "", number))
        warning = None
        if not self.valid_roll(rarity, key, value):
            if is_percent and "." not in number and self.valid_roll(rarity, key, value / 10):
                value /= 10  # decimal point lost by OCR: '66%' -> 6.6
            else:
                warning = f"impossible {rarity}-star substat {key} {value:g}"
        active = fuzz.partial_ratio(self.lang.UNACTIVATED, normalize(rest)) < 80 if rest.strip() else True
        return Substat(key, value, active), warning

    # ---- artifact ----

    def artifact(self, title: str, body: list[Line], owner: str, rarity: int,
                 lock: bool = False, level_text: str = "", main_text: str = "") -> Artifact:
        item = Artifact(rarity=rarity, lock=lock)
        item.location, warning = self.owner(owner)
        if warning:
            item.warnings.append(warning)

        piece = self.match(title, self.pieces)
        rows = [(i, self.match(line.text, self.lang.SLOTS)) for i, line in enumerate(body)]
        slot_row, slot = next(((i, s) for i, s in rows if s), (-1, ""))
        if piece:
            item.set_key, item.slot = piece["set"], piece["slot"]
            if slot and slot != piece["slot"]:
                item.warnings.append(f"slot text says {slot}, name says {piece['slot']}")
        else:
            item.slot = slot

        level_row = len(body)
        for i, line in enumerate(body[slot_row + 1:], slot_row + 1):
            found = re.fullmatch(r"\D{0,2}[+＋]\s*(\d{1,2})\D{0,2}", line.text.strip())
            if found:
                level_row, item.level = i, int(found[1])
                break
        if item.level < 0 and (found := re.search(r"(\d{1,2})\s*$", re.sub("[Oo]", "0", level_text))):
            item.level = int(found[1])

        for line in body[slot_row + 1:]:
            if self.lang.ELIXIR in normalize(line.text):
                item.elixir = True
                continue
            parsed = self.substat(line.text, rarity) if len(item.substats) < 4 else None
            if parsed:
                item.substats.append(parsed[0])
                if parsed[1]:
                    item.warnings.append(parsed[1])
            elif item.substats and (set_key := self.match(line.text, self.sets)):
                item.set_key = item.set_key or set_key
                break  # below is the set description, which also mentions stats

        main_rows = [Line(main_text, 0, 0)] if main_text else body[slot_row + 1:level_row]
        item.main_stat = self._main_stat(item.slot, main_rows)
        self._check(item, title)
        return item

    # ---- character ----

    def character(self, title: str, level_text: str, constellation: int | None,
                  shown: dict[str, int]) -> Character:
        """title: 'Cryo / Kamisato Ayaka'. shown: talent levels as displayed, with bonuses."""
        element, _, name = title.partition("/")
        item = Character(name=re.sub(r"[^\w)\]]+$", "", (name or title).strip()), element=self.match(element, self.lang.ELEMENTS) or "")
        item.owner_key = self.match(item.name, self.owners) or ""
        if not item.owner_key:
            item.warnings.append(f"unknown character '{item.name}' (check the Traveler, Wanderer "
                                 "and Manekin names in the config)")
            return item
        kits = self.kits.get(item.owner_key, {})
        if len(kits) == 1:
            item.element = next(iter(kits))  # surer than the text
        item.key = item.owner_key
        item.supported = item.key in self.names["go"]["characters"]
        if not item.supported:
            item.warnings.append(f"'{item.name}' is not supported by Genshin Optimizer")
            return item
        if item.key == "Traveler":
            item.key = f"Traveler{item.element.capitalize()}" if item.element in kits else ""
            if not item.key:
                item.warnings.append("the Traveler's element could not be read")
        if found := re.search(r"(\d{1,3})\s*[/|]\s*(\d{2,3})(?!\d)", level_text):
            item.level, item.ascension = self.character_level(int(found[1]), int(found[2]))
        if item.ascension < 0:
            item.level = -1
            item.warnings.append(f"level not found in '{level_text}'")
        if constellation is None:
            item.warnings.append("constellation not found")
        else:
            item.constellation = constellation
            self._talents(item, shown, kits.get(item.element, {}).get("boosts", ["", ""]))
        return item

    @classmethod
    def character_level(cls, level: int, cap: int) -> tuple[int, int]:
        """(level, ascension). Levels above 90 come after the last ascension."""
        return (level, 6) if 90 <= level <= cap and cap in (95, 100) else cls._weapon_level(level, cap)

    @staticmethod
    def _talents(item: Character, shown: dict[str, int], boosts: list[str]) -> None:
        """Remove the +3 of constellations 3 and 5, which Genshin Optimizer adds itself."""
        raised = boosts[:(item.constellation >= 3) + (item.constellation >= 5)]
        for name in ("auto", "skill", "burst"):
            if name not in shown:
                item.warnings.append(f"{name} level not found")
                continue
            level = shown[name] - 3 * raised.count(name)
            # A passive of Tartaglia adds one to normal attacks and is included on screen
            if name == "auto" and item.key == "Tartaglia" and item.ascension >= 4:
                level -= 1
            cap = TALENT_CAPS[item.ascension] if item.ascension >= 0 else 10
            if 1 <= level <= cap:
                item.talents[name] = level
            else:
                item.warnings.append(f"{name} level {shown[name]} is impossible at ascension "
                                     f"{item.ascension}, constellation {item.constellation}")

    # ---- weapon ----

    def weapon(self, title: str, body: list[Line], owner: str, equipped: bool, rarity: int,
               lock: bool = False, level_text: str = "", refinement_text: str = "") -> Weapon:
        """`rarity` is the name bar's colour, only used when the name is unknown."""
        item = Weapon(name=title.strip(), rarity=rarity, equipped=equipped, lock=lock)
        if known := self.match(title, self.weapons):
            item.key, item.rarity = known["key"], known["rarity"]
            item.weapon_type = known["weaponType"]
        texts = [line.text for line in body]
        for text in [*texts, level_text]:
            if found := re.search(r"(\d{1,2})\s*[/|]\s*(\d{2})(?!\d)", text):
                item.level, item.ascension = self._weapon_level(int(found[1]), int(found[2]))
                break
        if not item.is_weapon:
            return item
        if not item.key:
            item.warnings.append(f"unknown weapon '{item.name}'")
        elif item.key not in self.names["go"]["weapons"]:
            item.warnings.append(f"weapon '{item.name}' is not supported by Genshin Optimizer")
            item.key = ""
        if item.ascension < 0:
            item.level = -1
            item.warnings.append("level not found")
        self._refinement(item, texts, refinement_text)
        self._weapon_owner(item, owner)
        return item

    @staticmethod
    def _weapon_level(level: int, cap: int) -> tuple[int, int]:
        """(level, ascension); ascension -1 if the two numbers cannot belong together."""
        if cap not in ASCENSION_CAPS:
            return level, -1
        ascension = ASCENSION_CAPS.index(cap)
        lowest = ASCENSION_CAPS[ascension - 1] if ascension else 1
        return level, ascension if lowest <= level <= cap else -1

    def _refinement(self, item: Weapon, texts: list[str], box_text: str) -> None:
        for text in texts:
            if found := re.search(self.lang.REFINEMENT, text, re.I):
                item.refinement = int(found[1])
                return
        if found := re.fullmatch(r"\D*([1-5])\D*", box_text):
            item.refinement = int(found[1])
        elif item.rarity >= 3:  # weaker weapons have no refinement
            item.warnings.append("refinement not found, exported as 1")

    def _weapon_owner(self, item: Weapon, owner: str) -> None:
        if not item.equipped:
            return
        item.location, warning = self.owner(owner)
        found = re.match(self.lang.EQUIPPED, owner.strip(), re.I)
        item.owner_exact = bool(found) and normalize(found["name"]) in self.owners
        if warning:
            item.warnings.append(warning)
        elif not item.location:
            item.warnings.append("equipped, but the owner could not be read")
        elif item.weapon_type and self.wields.get(item.location) != item.weapon_type:
            item.warnings.append(f"owner read as {item.location}, who cannot use a "
                                 f"{item.weapon_type}: owner left empty")
            item.location = ""

    def _main_stat(self, slot: str, rows: list[Line]) -> str:
        if slot in ("flower", "plume"):
            return "hp" if slot == "flower" else "atk"
        for line in rows:
            # The value may have been joined to the name: 'ATK 46.6%'
            key = self.match(re.sub(r"[\d.,%\s]+$", "", line.text), self.lang.MAIN_STATS)
            if key in ("hp", "atk", "def"):
                key += "_"
            if key and key in SLOT_MAIN.get(slot, ()):
                return key
        return ""

    def _check(self, item: Artifact, title: str) -> None:
        if not item.set_key:
            item.warnings.append(f"unknown artifact '{title}'")
        elif item.set_key not in self.names["go"]["sets"]:
            item.warnings.append(f"set {item.set_key} is not supported by Genshin Optimizer")
            item.set_key = ""
        if not item.slot:
            item.warnings.append("slot not found")
        if not item.main_stat:
            item.warnings.append("main stat not found")
        highest = MAX_LEVEL.get(item.rarity, 0)
        if not 0 <= item.level <= highest:
            item.warnings.append(f"bad level {item.level} for {item.rarity} stars"
                                 if item.level >= 0 else "level not found")
            item.level = -1
        keys = [s.key for s in item.substats]
        if len(set(keys)) != len(keys) or item.main_stat in keys:
            item.warnings.append("duplicate stat")
        if item.level >= 0:
            fewest = min(4, item.rarity - 2 + item.level // 4)
            if not fewest <= sum(s.active for s in item.substats) <= 4:
                item.warnings.append(f"read {len(keys)} substats, expected at least {fewest}")


def _description_start(card: np.ndarray, layout: Layout) -> tuple[int, int]:
    """(top of the green set name, end of it) in pixels. The long text below is not needed."""
    height = card.shape[0]
    bottom = round((layout.body.y + layout.body.h) * height)
    start = round((layout.level.y + layout.level.h) * height)  # skip green artwork above
    near = np.abs(card[start:bottom].astype(int) - np.array(SET_NAME_COLOR[::-1])).max(axis=2) <= 30
    rows = np.flatnonzero(near.sum(axis=1) >= 3)
    if not len(rows):
        return bottom, bottom
    # A set name can wrap, so allow a normal line gap before calling it finished.
    gaps = np.flatnonzero(np.diff(rows) > 0.025 * height)
    end = rows[gaps[0]] if len(gaps) else rows[-1]
    margin = round(0.012 * height)
    return start + rows[0] - margin // 2, min(bottom, start + end + margin)


def without_description(card: np.ndarray, layout: Layout) -> np.ndarray:
    """Blank the unread text so stored cards compress well."""
    card = card.copy()
    height = card.shape[0]
    card[_description_start(card, layout)[1]:round(layout.owner.y * height)] = 0
    return card


def level_box_darkness(card: np.ndarray, layout: Layout) -> float:
    """How solidly dark the '+N' box area is, 0-1. Plain text lines stay low."""
    height, width = card.shape[:2]
    top, bottom = round((layout.level.y - 0.01) * height), round((layout.level.y + 0.12) * height)
    area = card[top:bottom, round(0.062 * width):round(0.165 * width)]
    dark = (np.abs(area.astype(int) - np.array(LEVEL_BOX_COLOR[::-1])).max(axis=2) <= 40).mean(axis=1)
    rows = max(3, round(0.022 * height))
    return float(np.convolve(dark, np.ones(rows) / rows, "valid").max())


def is_artifact_card(card: np.ndarray, layout: Layout) -> bool:
    """Artifacts show a dark '+N' box; enhancement materials in the same bag do not."""
    return level_box_darkness(card, layout) > 0.45


def _elixir_shift(card: np.ndarray, layout: Layout) -> int:
    """Pixels by which the purple Sanctifying Elixir banner pushes the level and lock down."""
    height, width = card.shape[:2]
    area = card[round((layout.level.y - 0.05) * height):round((layout.level.y + 0.02) * height),
                round(0.8 * width):round(0.95 * width)]
    purple = (np.abs(area.astype(int) - np.array(ELIXIR_COLOR[::-1])).max(axis=2) <= 15).mean(axis=1) > 0.8
    return round(0.079 * width) if purple.sum() >= 0.04 * width else 0


def _level_number(card: np.ndarray, layout: Layout) -> np.ndarray:
    """Tight crop of the dark '+N' box. A lone '+0' is often lost in a looser crop."""
    height, width = card.shape[:2]
    top, bottom = layout.level.y - 0.01, layout.level.y + layout.level.h + 0.01
    area = card[round(top * height):round(bottom * height), round(0.03 * width):round(0.25 * width)]
    dark = np.abs(area.astype(int) - np.array(LEVEL_BOX_COLOR[::-1])).max(axis=2) <= 40
    rows, columns = np.flatnonzero(dark.mean(axis=1) > 0.25), np.flatnonzero(dark.mean(axis=0) > 0.3)
    if not len(rows) or not len(columns):
        return layout.level.crop(card)
    return area[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]


def read_artifact_card(card: np.ndarray, layout: Layout, ocr: Ocr, parser: Parser) -> Artifact:
    height = card.shape[0]
    title = layout.title.crop(card)
    strip = layout.owner.crop(card)
    title_text = ocr.single(title)
    set_top, set_bottom = _description_start(card, layout)
    known = parser.match(title_text, parser.pieces)
    main_text = ""
    if known:
        # The name already gives set and slot, so skip those lines.
        if known["slot"] not in ("flower", "plume"):
            main_text = ocr.single(layout.main.crop(card))
            if not parser._main_stat(known["slot"], [Line(main_text, 0, 0)]):
                known, main_text = None, ""
    if known:
        body_top, body_bottom = round((layout.level.y - 0.018) * height), set_top
    else:
        body_top, body_bottom = round(layout.body.y * height), set_bottom
    body = ocr.lines(card[body_top:body_bottom])

    # On elixir artifacts the level and lock are where they would be if the card started lower
    shift = _elixir_shift(card, layout)
    shifted = card[shift:]
    if shift:
        shifted = np.vstack([shifted, np.zeros_like(card[:shift])])
    level = next((line for line in body
                  if re.search(r"^\D{0,2}[+＋]\s*\d{1,2}\D{0,2}$", line.text.strip())), None)
    is_equipped = _closeness(strip, EQUIPPED_COLOR, 12) > 0.4
    item = parser.artifact(
        title=title_text,
        body=body,
        owner=ocr.single(strip) if is_equipped else "",
        rarity=read_rarity(title),
        lock=_closeness(layout.lock.crop(shifted), LOCKED_COLOR, 15) > 0.3,
        level_text="" if level else ocr.single(_level_number(shifted, layout)),
        main_text=main_text,
    )
    item.elixir = item.elixir or shift > 0
    if is_equipped and not item.location and not any("owner" in w for w in item.warnings):
        item.warnings.append("equipped, but the owner could not be read")
    return item


def trim_weapon(card: np.ndarray, layout: Layout) -> np.ndarray:
    """Blank the unread passive text so stored cards compress well."""
    card = card.copy()
    height = card.shape[0]
    end = layout.refinement.y + layout.refinement.h + 0.03
    card[round(end * height):round(layout.owner.y * height)] = 0
    return card


def read_weapon_card(card: np.ndarray, layout: Layout, ocr: Ocr, parser: Parser) -> Weapon:
    height = card.shape[0]
    title, strip = layout.title.crop(card), layout.owner.crop(card)
    top = layout.weapon_level.y - 0.018
    bottom = layout.refinement.y + layout.refinement.h + 0.018
    body = ocr.lines(card[round(top * height):round(bottom * height)])
    has_level = any(re.search(r"\d\s*/\s*\d", line.text) for line in body)
    has_rank = any(re.search(parser.lang.REFINEMENT, line.text, re.I) for line in body)
    equipped = _closeness(strip, EQUIPPED_COLOR, 12) > 0.4
    return parser.weapon(
        title=ocr.single(title),
        body=body,
        owner=ocr.single(strip) if equipped else "",
        equipped=equipped,
        rarity=read_rarity(title),
        lock=_closeness(layout.weapon_lock.crop(card), LOCKED_COLOR, 15) > 0.3,
        level_text="" if has_level else ocr.single(layout.weapon_level.crop(card)),
        refinement_text="" if has_rank else ocr.single(layout.refinement.crop(card)),
    )


def link_owners(weapons: list[tuple[str, Weapon]], artifact_owners: set[str]) -> list[str]:
    """Check owners across the whole bag. Fixes impossible ones, returns notes."""
    notes = []
    by_owner: dict[str, list[tuple[str, Weapon]]] = {}
    for place, item in weapons:
        if item.location:
            by_owner.setdefault(item.location, []).append((place, item))
    for owner, items in by_owner.items():
        if len(items) > 1:  # everyone holds one weapon, so at most one of these is right
            exact = [item for _, item in items if item.owner_exact]
            keep = exact[0] if len(exact) == 1 else None
            for _, item in items:
                if item is not keep:
                    item.location = ""
            kept = next((place for place, item in items if item is keep), None)
            notes.append(f"{owner} was read as the owner of {len(items)} weapons "
                         f"({', '.join(place for place, _ in items)}): "
                         + (f"kept {kept}, where the name matches exactly" if kept
                            else "owner left empty on all"))
    # A character always holds a weapon, so someone wearing artifacts must appear here too.
    linked = {item.location for _, item in weapons}
    notes += [f"{owner} wears artifacts, but no weapon was found for them"
              for owner in sorted(artifact_owners - linked - {""})]
    return notes


def check_roster(characters: list[Character], weapon_owners: set[str] | None,
                 artifact_owners: set[str] | None) -> list[str]:
    """Compare the character list with the item owners. None means that page was not scanned."""
    roster = {c.owner_key: c.name for c in characters if c.owner_key and c.supported}
    notes = []
    if weapon_owners is not None:
        notes += [f"{roster[key]} has no weapon in this scan: a weapon's owner was misread or missed"
                  for key in sorted(roster.keys() - weapon_owners)]
    if artifact_owners is not None and (bare := sorted(roster.keys() - artifact_owners)):
        notes.append("without artifacts: " + ", ".join(roster[key] for key in bare))
    known = (weapon_owners or set()) | (artifact_owners or set())
    notes += [f"{key} owns items but is missing from the character list"
              for key in sorted(known - roster.keys() - {""})]
    return notes


def read_artifact_window(window: np.ndarray, ocr: Ocr, parser: Parser) -> Artifact:
    layout = detect(window.shape[1], window.shape[0])
    return read_artifact_card(layout.card.crop(window), layout, ocr, parser)
