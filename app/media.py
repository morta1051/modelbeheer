"""Alles wat met ffmpeg gebeurt."""
import math
import re
import shutil
import subprocess
from pathlib import Path

FPS = 24


class MediaFout(Exception):
    """Een fout met een melding die de gebruiker mag zien."""


def ffmpeg_pad() -> str:
    # Staat ffmpeg niet op de computer, dan gebruiken we die uit het pakket imageio-ffmpeg.
    gevonden = shutil.which("ffmpeg")
    if gevonden:
        return gevonden
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _ffmpeg(*opties) -> None:
    klaar = subprocess.run(
        [ffmpeg_pad(), "-y", "-loglevel", "error", *map(str, opties)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if klaar.returncode != 0:
        raise MediaFout("ffmpeg kon dit niet verwerken: " + klaar.stderr.strip()[-300:])


def formaat(afbeelding: Path) -> tuple[int, int]:
    """Controleert de afbeelding en kiest breedte en hoogte van de video."""
    klaar = subprocess.run(
        [ffmpeg_pad(), "-hide_banner", "-i", str(afbeelding)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    maat = re.search(r"Video:.*?\b(\d{2,5})x(\d{2,5})\b", klaar.stderr)
    if not maat:
        raise MediaFout("Deze afbeelding kan niet worden gelezen.")
    _ffmpeg("-i", afbeelding, "-frames:v", "1", "-f", "null", "-")
    breedte, hoogte = int(maat[1]), int(maat[2])
    if breedte > hoogte * 1.15:
        return 1280, 720
    if hoogte > breedte * 1.15:
        return 720, 1280
    return 960, 960


def stilstaand_beeld(afbeelding: Path, seconden: float, uitvoer: Path, breedte: int, hoogte: int):
    """Het nagemaakte videomodel: de afbeelding zonder beweging, even lang als de audio."""
    frames = math.ceil(seconden * FPS)
    _ffmpeg(
        "-loop", "1", "-framerate", FPS, "-i", afbeelding,
        "-vf", f"scale={breedte}:{hoogte}:force_original_aspect_ratio=decrease,"
               f"pad={breedte}:{hoogte}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
        "-frames:v", frames, "-c:v", "libx264", "-preset", "veryfast", uitvoer,
    )


def zet_audio_eronder(video: Path, wav: Path, seconden: float, uitvoer: Path):
    """Het geluid komt altijd uit onze wav. Geluid van het videomodel valt weg."""
    lengte = math.ceil(seconden * FPS) / FPS
    _ffmpeg(
        "-i", video, "-i", wav, "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-af", "apad", "-c:a", "aac", "-ar", "48000", "-t", f"{lengte:.3f}", uitvoer,
    )


def voeg_samen(delen: list[Path], uitvoer: Path):
    lijst = uitvoer.with_suffix(".txt")
    # Alleen bestandsnamen: de delen staan in dezelfde map als de lijst.
    lijst.write_text("".join(f"file '{d.name}'\n" for d in delen), encoding="utf-8")
    try:
        _ffmpeg(
            "-f", "concat", "-safe", "0", "-i", lijst,
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-movflags", "+faststart", uitvoer,
        )
    finally:
        lijst.unlink(missing_ok=True)
