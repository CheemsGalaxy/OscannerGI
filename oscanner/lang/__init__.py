"""Language layer: every piece of game UI text the parser relies on lives here."""
from importlib import import_module


def load(code: str):
    return import_module(f"{__name__}.{code}")
