"""User options and file locations."""
from __future__ import annotations

import ctypes
import json
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


def _documents() -> Path:
    """The Documents folder, also when it was moved, for example to OneDrive."""
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, path) == 0:
        return Path(path.value)
    return Path.home() / "Documents"


def app_dir() -> Path:
    """Where options and results are kept: next to a portable .exe, in Documents when installed
    (Program Files is no place for them), else the project root."""
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        if (folder / "unins000.exe").exists():
            folder = _documents() / "Oscanner"
            folder.mkdir(parents=True, exist_ok=True)
        return folder
    return Path(__file__).resolve().parent.parent


@dataclass
class Config:
    language: str = "en"
    scan_artifacts: bool = True
    scan_weapons: bool = True
    scan_characters: bool = True
    min_artifact_rarity: int = 4  # 3-5: Genshin Optimizer has no 1-2 star artifacts
    min_weapon_rarity: int = 3  # unequipped weapons only; equipped are always kept
    traveler_name: str = "Traveler"  # your in-game nickname
    wanderer_name: str = "Wanderer"  # the name you gave the Wanderer
    manekin_names: list[str] = field(default_factory=list)  # names of your Manekin and Manekina
    auto_update: bool = True
    ui_language: str = ""  # of this program's window: en, vi, or empty for the Windows language
    theme: str = ""  # light, dark, or empty for the Windows setting

    def __post_init__(self) -> None:
        self.min_artifact_rarity = min(5, max(3, int(self.min_artifact_rarity)))
        self.min_weapon_rarity = min(5, max(1, int(self.min_weapon_rarity)))
        self.ui_language = self.ui_language if self.ui_language in ("en", "vi") else ""
        self.theme = self.theme if self.theme in ("light", "dark") else ""

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or app_dir() / "config.json"
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def save(self, path: Path | None = None) -> None:
        path = path or app_dir() / "config.json"
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
