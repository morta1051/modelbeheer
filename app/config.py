"""Instellingen. Op de server pas je ze aan met omgevingsvariabelen."""
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{PROJECT / 'modelbeheer.db'}")
MODELLEN_MAP = Path(os.getenv("MODELLEN_MAP", PROJECT / "modellen"))
STEMMEN_MAP = Path(os.getenv("STEMMEN_MAP", PROJECT / "stemmen"))
UITVOER_MAP = Path(os.getenv("UITVOER_MAP", PROJECT / "uitvoer"))
MAX_VRAM_GB = 96
MAX_VIDEO_TEKST = 2000  # ongeveer twee minuten spraak
MAX_AFBEELDING_MB = 10


def mappen_op_server() -> list[str]:
    """Namen van alle mappen in de modellenmap."""
    if not MODELLEN_MAP.is_dir():
        return []
    return sorted(m.name for m in MODELLEN_MAP.iterdir() if m.is_dir())


def stemmen() -> list[str]:
    """Namen van de vaste stemmen: elk wav-bestand in de stemmenmap is een stem."""
    if not STEMMEN_MAP.is_dir():
        return []
    return sorted(b.stem for b in STEMMEN_MAP.glob("*.wav") if b.is_file())
