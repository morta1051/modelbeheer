"""De code die modellen echt laadt en gebruikt.

Een nieuwe soort model toevoegen? Maak een klasse zoals VoxCPMLoader en zet hem in LOADERS.
"""
import gc
import io
import threading
import wave
from pathlib import Path


class LoaderFout(Exception):
    """Een fout met een melding die de beheerder mag zien."""


class VoxCPMLoader:
    """Tekst naar spraak met VoxCPM2."""

    # Per regel is een van de genoemde bestanden genoeg.
    bestanden = [
        ("config.json",),
        ("model.safetensors", "pytorch_model.bin"),
        ("audiovae.safetensors", "audiovae.pth"),
        ("tokenizer.json",),
        ("tokenizer_config.json",),
    ]

    def __init__(self, map_: Path):
        # Pas hier importeren: dan start de app ook als voxcpm niet is geinstalleerd.
        try:
            from voxcpm import VoxCPM
        except ImportError as e:
            raise LoaderFout(f"Het pakket voxcpm werkt niet in deze Python-omgeving: {e}") from e
        # Een map op schijf wordt direct geladen, er wordt niets gedownload.
        # optimize=False slaat torch.compile over: eenvoudiger, maar iets langzamer.
        self.model = VoxCPM.from_pretrained(str(map_), load_denoiser=False, optimize=False)

    def spraak(self, tekst: str, stem: Path | None = None) -> bytes:
        """Geeft een wav-bestand terug. Met een stem (wav) doet het model die stem na."""
        opties = {"reference_wav_path": str(stem)} if stem else {}
        audio = self.model.generate(text=tekst, **opties)
        bestand = io.BytesIO()
        with wave.open(bestand, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)  # 16 bits
            wav.setframerate(self.model.tts_model.sample_rate)
            wav.writeframes((audio.clip(-1, 1) * 32767).astype("<i2").tobytes())
        return bestand.getvalue()


# None betekent: de naam is bekend, maar de code is nog niet geschreven.
LOADERS = {"diffusers": None, "ltx": None, "voxcpm": VoxCPMLoader}


def ontbrekende_bestanden(loader: str, map_: Path) -> list[str]:
    klasse = LOADERS.get(loader)
    if klasse is None:
        return []
    return [
        " of ".join(namen)
        for namen in klasse.bestanden
        if not any((map_ / naam).is_file() for naam in namen)
    ]


# Er staat steeds maar een model in het geheugen, en er loopt een taak tegelijk.
_slot = threading.Lock()
_geladen = {"map": None, "loader": None}


def maak_spraak(
    loader: str, map_: Path, tekst: str, stem: Path | None = None, wacht: bool = False
) -> bytes:
    return _gebruik(loader, map_, "spraak", wacht, lambda model: model.spraak(tekst, stem))


def maak_video(loader: str, map_: Path, **opties) -> None:
    """Voor een videoloader, zoals straks LTX. Die schrijft een mp4 naar opties["uitvoer"]."""
    _gebruik(loader, map_, "video", True, lambda model: model.video(**opties))


def _gebruik(loader: str, map_: Path, kunst: str, wacht: bool, actie):
    """Laadt het model als dat nodig is en voert er een taak mee uit."""
    klasse = LOADERS.get(loader)
    if not hasattr(klasse, kunst):
        raise LoaderFout(f"De loader {loader} kan nog geen {kunst} maken.")
    ontbreekt = ontbrekende_bestanden(loader, map_)
    if ontbreekt:
        raise LoaderFout("Deze bestanden ontbreken: " + ", ".join(ontbreekt))
    # De wachtrij wacht op haar beurt, een knop op het scherm krijgt meteen antwoord.
    if not _slot.acquire(blocking=wacht):
        raise LoaderFout("Het model is al bezig. Wacht even en probeer het opnieuw.")
    try:
        if _geladen["map"] != map_:
            _geladen.update(map=None, loader=None)
            _geheugen_vrijmaken()
            _geladen.update(loader=klasse(map_), map=map_)
        return actie(_geladen["loader"])
    except LoaderFout:
        raise
    except Exception as e:
        if "out of memory" in str(e).lower():
            _geladen.update(map=None, loader=None)
            raise LoaderFout("De videokaart heeft te weinig geheugen voor dit model.") from e
        raise LoaderFout(f"Het model gaf een fout: {e}") from e
    finally:
        _slot.release()


def _geheugen_vrijmaken():
    gc.collect()
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
