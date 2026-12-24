"""Een tekst verdelen over scenes. De lengte van de gemaakte audio bepaalt de lengte van een scene."""
import io
import re
import wave
from dataclasses import dataclass
from typing import Callable

MAX_SECONDEN = 15.0
PAUZE_SECONDEN = 0.25  # stilte tussen twee zinnen in dezelfde scene

# Na deze afkortingen is een punt geen einde van de zin.
AFKORTINGEN = ("bijv.", "bv.", "dr.", "mr.", "mevr.", "dhr.", "nr.", "ca.", "o.a.", "d.w.z.", "t.a.v.")


@dataclass
class Scene:
    tekst: str
    audio: bytes  # wav
    seconden: float


def zinnen(tekst: str) -> list[str]:
    """Splitst na . ! ? als er geen kleine letter op volgt, en bij een nieuwe regel."""
    uit = []
    for regel in tekst.splitlines():
        stukken = re.split(r"(?<=[.!?…])\s+(?![a-zà-ÿ])", regel.strip())
        deel = ""
        for stuk in stukken:
            deel = f"{deel} {stuk}".strip()
            if deel and not deel.lower().endswith(AFKORTINGEN):
                uit.append(deel)
                deel = ""
        if deel:
            uit.append(deel)
    return uit


def lees_wav(audio: bytes):
    with wave.open(io.BytesIO(audio)) as w:
        return w.getparams(), w.readframes(w.getnframes())


def duur(audio: bytes) -> float:
    params, _ = lees_wav(audio)
    return params.nframes / params.framerate


def plak(delen: list[bytes]) -> bytes:
    """Zet wav-bestanden achter elkaar, met een korte pauze ertussen."""
    params, _ = lees_wav(delen[0])
    pauze = bytes(round(PAUZE_SECONDEN * params.framerate) * params.sampwidth * params.nchannels)
    bestand = io.BytesIO()
    with wave.open(bestand, "wb") as w:
        w.setparams(params)
        w.writeframes(pauze.join(lees_wav(d)[1] for d in delen))
    return bestand.getvalue()


def _passende_stukken(zin: str, spreek: Callable[[str], bytes]) -> list[tuple[str, bytes]]:
    """Een zin die te lang is, knippen we bij een komma of dubbele punt, anders tussen woorden."""
    audio = spreek(zin)
    if duur(audio) <= MAX_SECONDEN:
        return [(zin, audio)]
    delen = re.split(r"(?<=[,;:])\s+", zin)
    if len(delen) == 1:
        woorden = zin.split()
        if len(woorden) < 2:
            raise ValueError(f"Dit woord is te lang om voor te lezen: {zin[:40]}")
        midden = len(woorden) // 2
        delen = [" ".join(woorden[:midden]), " ".join(woorden[midden:])]
    return [stuk for deel in delen for stuk in _passende_stukken(deel, spreek)]


def verdeel(tekst: str, spreek: Callable[[str], bytes]) -> list[Scene]:
    """Bundelt hele zinnen tot scenes van hoogstens MAX_SECONDEN."""
    groepen: list[list[tuple[str, bytes]]] = []
    lengte = 0.0
    for zin in zinnen(tekst):
        for stuk in _passende_stukken(zin, spreek):
            seconden = duur(stuk[1])
            if groepen and lengte + PAUZE_SECONDEN + seconden <= MAX_SECONDEN:
                groepen[-1].append(stuk)
                lengte += PAUZE_SECONDEN + seconden
            else:
                groepen.append([stuk])
                lengte = seconden
    uit = []
    for groep in groepen:
        audio = plak([a for _, a in groep])
        uit.append(Scene(" ".join(t for t, _ in groep), audio, duur(audio)))
    return uit
