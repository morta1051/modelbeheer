"""Het werk op de achtergrond: audio en video per scene maken en samenvoegen.

Er is een werker, dus alle taken gebeuren na elkaar. Zo staat er steeds maar een model
in het geheugen van de videokaart.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import select

from . import media
from .config import MODELLEN_MAP, STEMMEN_MAP, UITVOER_MAP
from .database import Sessie
from .loaders import LOADERS, LoaderFout, maak_spraak, maak_video
from .scenes import Scene as Stuk
from .scenes import verdeel
from .tabellen import Model, Scene, Video
from .templates_soort import modellen_van

log = logging.getLogger(__name__)
_werker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="verwerking")


def wacht_tot_klaar():
    """Voor de tests: wacht tot alle taken in de wachtrij zijn gedaan."""
    _werker.submit(lambda: None).result()


def start_video(video_id: int):
    _werker.submit(_veilig, _nieuwe_video, video_id)


def start_scene(scene_id: int):
    _werker.submit(_veilig, _opnieuw, scene_id)


def start_samenvoegen(video_id: int):
    _werker.submit(_veilig, _samenvoegen, video_id)


def _veilig(taak, nummer: int):
    try:
        taak(nummer)
    except Exception:  # een fout mag de werker niet stoppen
        log.exception("Taak %s %s is mislukt", taak.__name__, nummer)


def melding(fout: Exception) -> str:
    if isinstance(fout, (LoaderFout, media.MediaFout, ValueError)):
        return str(fout)
    log.exception("Onverwachte fout")
    return "Er ging iets mis op de server."


def is_proef(videomodel: Model) -> bool:
    """Zolang er geen code is die dit model kan draaien, maken we een nagemaakte video."""
    return not hasattr(LOADERS.get(videomodel.loader), "video")


def map_van(video_id: int) -> Path:
    pad = UITVOER_MAP / str(video_id)
    pad.mkdir(parents=True, exist_ok=True)
    return pad


def _spreker(audiomodel: Model, stem: str):
    loader, map_ = audiomodel.loader, MODELLEN_MAP / audiomodel.map_pad
    referentie = STEMMEN_MAP / f"{stem}.wav"
    if not referentie.is_file():
        raise LoaderFout(f"De stem {stem} bestaat niet meer.")
    return lambda tekst: maak_spraak(loader, map_, tekst, referentie, wacht=True)


def _bewaar_audio(video_id: int, scene: Scene, stuk: Stuk):
    scene.tekst, scene.duur = stuk.tekst, stuk.seconden
    scene.audio_bestand = f"scene{scene.id}-{scene.versie}.wav"
    (map_van(video_id) / scene.audio_bestand).write_bytes(stuk.audio)


def _maak_beeld(db, scene: Scene):
    """Maakt de video van een scene en zet de eigen audio eronder."""
    video = db.get(Video, scene.video_id)
    videomodel = modellen_van(db, video.template_id)["image-text-to-video"]
    scene.status = "bezig"
    db.commit()
    try:
        map_ = map_van(video.id)
        wav = map_ / scene.audio_bestand
        ruw = map_ / f"scene{scene.id}-{scene.versie}-beeld.mp4"
        klaar = map_ / f"scene{scene.id}-{scene.versie}.mp4"
        afbeelding = map_ / scene.afbeelding
        if is_proef(videomodel):
            media.stilstaand_beeld(afbeelding, scene.duur, ruw, video.breedte, video.hoogte)
        else:
            maak_video(
                videomodel.loader, MODELLEN_MAP / videomodel.map_pad,
                afbeelding=afbeelding, wav=wav, uitvoer=ruw,
                breedte=video.breedte, hoogte=video.hoogte, tekst=scene.tekst,
            )
        media.zet_audio_eronder(ruw, wav, scene.duur, klaar)
        ruw.unlink(missing_ok=True)
        scene.video_bestand, scene.status = klaar.name, "klaar"
    except Exception as e:
        scene.status, scene.fout = "mislukt", melding(e)
    db.commit()


def _nieuwe_video(video_id: int):
    with Sessie() as db:
        video = db.get(Video, video_id)
        try:
            audiomodel = modellen_van(db, video.template_id)["text-to-audio"]
            stukken = verdeel(video.tekst, _spreker(audiomodel, video.stem))
            if not stukken:
                raise ValueError("Er is geen tekst om voor te lezen.")
            scenes = [
                Scene(video_id=video.id, volgorde=n, tekst=s.tekst, afbeelding=video.afbeelding)
                for n, s in enumerate(stukken, 1)
            ]
            db.add_all(scenes)
            db.flush()  # geeft de scenes een id
            for scene, stuk in zip(scenes, stukken):
                _bewaar_audio(video.id, scene, stuk)
            video.status = "scenes"
            db.commit()
        except Exception as e:
            db.rollback()
            video.status, video.fout = "mislukt", melding(e)
            db.commit()
            return
        # Eerst alle audio (hierboven), dan alle video.
        for scene in scenes:
            _maak_beeld(db, scene)


def _opnieuw(scene_id: int):
    """Maakt een scene opnieuw. Past de nieuwe tekst niet in een scene, dan komen er meer."""
    with Sessie() as db:
        scene = db.get(Scene, scene_id)
        video = db.get(Video, scene.video_id)
        scene.status = "bezig"
        db.commit()
        try:
            audiomodel = modellen_van(db, video.template_id)["text-to-audio"]
            eerste, *rest = verdeel(scene.tekst, _spreker(audiomodel, video.stem))
            extra = [
                Scene(video_id=video.id, volgorde=0, tekst=s.tekst, afbeelding=scene.afbeelding)
                for s in rest
            ]
            alle = list(db.scalars(
                select(Scene).where(Scene.video_id == video.id).order_by(Scene.volgorde)
            ))
            plek = alle.index(scene) + 1
            alle[plek:plek] = extra
            for n, s in enumerate(alle, 1):
                s.volgorde = n
            db.add_all(extra)
            db.flush()
            nieuw = [scene, *extra]
            for s, stuk in zip(nieuw, [eerste, *rest]):
                _bewaar_audio(video.id, s, stuk)
            db.commit()
        except Exception as e:
            db.rollback()
            scene.status, scene.fout = "mislukt", melding(e)
            db.commit()
            return
        for s in nieuw:
            _maak_beeld(db, s)


def _samenvoegen(video_id: int):
    with Sessie() as db:
        video = db.get(Video, video_id)
        scenes = list(db.scalars(
            select(Scene).where(Scene.video_id == video_id).order_by(Scene.volgorde)
        ))
        if video.status != "samenvoegen" or any(s.status != "goedgekeurd" for s in scenes):
            return
        try:
            map_ = map_van(video_id)
            media.voeg_samen([map_ / s.video_bestand for s in scenes], map_ / "eindvideo.mp4")
            video.status, video.eindbestand, video.fout = "klaar", "eindvideo.mp4", None
        except Exception as e:
            video.status, video.fout = "mislukt", melding(e)
        db.commit()


def herstel_na_herstart():
    """Wat bezig was toen de server stopte, komt niet meer af."""
    with Sessie() as db:
        uitleg = "Onderbroken doordat de server is gestopt."
        for scene in db.scalars(select(Scene).where(Scene.status.in_(["wacht", "bezig"]))):
            scene.status, scene.fout = "mislukt", uitleg
        for video in db.scalars(select(Video).where(Video.status.in_(["splitsen", "samenvoegen"]))):
            video.status, video.fout = "mislukt", uitleg
        db.commit()
