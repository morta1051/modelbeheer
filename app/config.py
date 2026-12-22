"""Instellingen. Op de server pas je ze aan met omgevingsvariabelen."""
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{PROJECT / 'modelbeheer.db'}")
MODELLEN_MAP = Path(os.getenv("MODELLEN_MAP", PROJECT / "modellen"))
MAX_VRAM_GB = 96


def mappen_op_server() -> list[str]:
    """Namen van alle mappen in de modellenmap."""
    if not MODELLEN_MAP.is_dir():
        return []
    return sorted(m.name for m in MODELLEN_MAP.iterdir() if m.is_dir())
