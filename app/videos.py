"""Video maken: uploaden, scenes beoordelen en de eindvideo ophalen."""
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import media, verwerking
from .config import MAX_AFBEELDING_MB, MAX_VIDEO_TEKST, stemmen
from .database import get_db
from .modellen import fout, huidige_beheerder
from .tabellen import Gebruiker, Scene, Template, Video
from .templates_gebruiker import haal_template
from .templates_soort import modellen_van, soort

router = APIRouter(tags=["video"])
html = Jinja2Templates(directory=Path(__file__).parent / "templates")

# De eerste bytes van het bestand zeggen wat het echt is.
BEELDSOORTEN = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"RIFF": ".webp"}


def bewaar_afbeelding(upload: UploadFile, map_: Path) -> str:
    inhoud = upload.file.read(MAX_AFBEELDING_MB * 1024 * 1024 + 1)
    if len(inhoud) > MAX_AFBEELDING_MB * 1024 * 1024:
        raise fout(422, "afbeelding", f"De afbeelding is groter dan {MAX_AFBEELDING_MB} MB.")
    extensie = next((e for begin, e in BEELDSOORTEN.items() if inhoud.startswith(begin)), None)
    if extensie is None:
        raise fout(422, "afbeelding", "Kies een png-, jpg- of webp-afbeelding.")
    # Een eigen naam: de naam van de gebruiker komt nooit op de schijf.
    naam = f"afbeelding-{uuid4().hex[:8]}{extensie}"
    (map_ / naam).write_bytes(inhoud)
    return naam


def lees_afbeelding(pad: Path) -> tuple[int, int]:
    try:
        return media.formaat(pad)
    except media.MediaFout as e:
        pad.unlink(missing_ok=True)
        raise fout(422, "afbeelding", str(e))


def controleer_tekst(tekst: str) -> str:
    tekst = tekst.strip()
    if not tekst:
        raise fout(422, "tekst", "Vul een tekst in.")
    if len(tekst) > MAX_VIDEO_TEKST:
        raise fout(422, "tekst", f"Gebruik hoogstens {MAX_VIDEO_TEKST} tekens.")
    return tekst


def controleer_audiomodel(db: Session, template_id: int):
    status = modellen_van(db, template_id)["text-to-audio"].status
    if status != "Beschikbaar":
        raise fout(503, None, f"Het audiomodel van deze template is niet te gebruiken: {status}.")


def haal_video(video_id: int, db: Session = Depends(get_db)) -> Video:
    video = db.get(Video, video_id)
    if video is None:
        raise fout(404, None, "Deze video bestaat niet.")
    return video


def haal_scene(scene_id: int, db: Session = Depends(get_db)) -> Scene:
    scene = db.get(Scene, scene_id)
    if scene is None:
        raise fout(404, None, "Deze scène bestaat niet.")
    return scene


@router.post("/templates/{template_id}/videos", status_code=201)
def nieuwe_video(
    afbeelding: UploadFile = File(),
    stem: str = Form(),
    tekst: str = Form(),
    template: Template = Depends(haal_template),
    db: Session = Depends(get_db),
    gebruiker: Gebruiker = Depends(huidige_beheerder),
):
    if soort(db, template) != "video":
        raise fout(404, None, "Met deze template maak je geen video.")
    tekst = controleer_tekst(tekst)
    if stem not in stemmen():
        raise fout(422, "stem", "Kies een bestaande stem.")
    controleer_audiomodel(db, template.id)
    videomodel = modellen_van(db, template.id)["image-text-to-video"]
    if not verwerking.is_proef(videomodel) and videomodel.status != "Beschikbaar":
        raise fout(503, None, f"Het videomodel is niet te gebruiken: {videomodel.status}.")

    video = Video(
        template_id=template.id, gemaakt_door=gebruiker.id, stem=stem, tekst=tekst,
        afbeelding="", breedte=0, hoogte=0,
    )
    db.add(video)
    db.flush()  # geeft de video een id voor de map
    map_ = verwerking.map_van(video.id)
    video.afbeelding = bewaar_afbeelding(afbeelding, map_)
    video.breedte, video.hoogte = lees_afbeelding(map_ / video.afbeelding)
    db.commit()
    verwerking.start_video(video.id)
    return {"id": video.id}


@router.get("/videos/{video_id}", include_in_schema=False)
def bekijken(request: Request, video: Video = Depends(haal_video), db: Session = Depends(get_db)):
    scenes = list(db.scalars(
        select(Scene).where(Scene.video_id == video.id).order_by(Scene.volgorde)
    ))
    videomodel = modellen_van(db, video.template_id).get("image-text-to-video")
    bezig = video.status in ["splitsen", "samenvoegen"] or any(
        s.status in ["wacht", "bezig"] for s in scenes
    )
    return html.TemplateResponse(request, "video.html", {
        "video": video,
        "scenes": scenes,
        "bezig": bezig,
        "proef": videomodel is not None and verwerking.is_proef(videomodel),
        "max_tekst": MAX_VIDEO_TEKST,
    })


@router.post("/scenes/{scene_id}/goedkeuren", status_code=204)
def goedkeuren(scene: Scene = Depends(haal_scene), db: Session = Depends(get_db)):
    if scene.status != "klaar":
        raise fout(409, None, "Deze scène kun je nu niet goedkeuren. Vernieuw de pagina.")
    scene.status = "goedgekeurd"
    db.commit()
    open_ = db.scalar(select(Scene.id).where(
        Scene.video_id == scene.video_id, Scene.status != "goedgekeurd"
    ))
    if open_ is None:
        video = db.get(Video, scene.video_id)
        video.status = "samenvoegen"
        db.commit()
        verwerking.start_samenvoegen(video.id)
    return Response(status_code=204)


@router.post("/scenes/{scene_id}/afkeuren", status_code=204)
def afkeuren(scene: Scene = Depends(haal_scene), db: Session = Depends(get_db)):
    if scene.status != "klaar":
        raise fout(409, None, "Deze scène kun je nu niet afkeuren. Vernieuw de pagina.")
    scene.status = "afgekeurd"
    db.commit()
    return Response(status_code=204)


@router.post("/scenes/{scene_id}/opnieuw", status_code=204)
def opnieuw(
    tekst: str = Form(),
    afbeelding: UploadFile | None = File(None),
    scene: Scene = Depends(haal_scene),
    db: Session = Depends(get_db),
):
    if scene.status not in ["afgekeurd", "mislukt"]:
        raise fout(409, None, "Alleen een afgekeurde scène kun je opnieuw maken.")
    tekst = controleer_tekst(tekst)
    video = db.get(Video, scene.video_id)
    controleer_audiomodel(db, video.template_id)
    if afbeelding is not None and afbeelding.filename:
        map_ = verwerking.map_van(video.id)
        naam = bewaar_afbeelding(afbeelding, map_)
        lees_afbeelding(map_ / naam)  # alleen controleren: het formaat van de video blijft gelijk
        scene.afbeelding = naam
    scene.tekst, scene.status, scene.fout = tekst, "wacht", None
    scene.versie += 1
    db.commit()
    verwerking.start_scene(scene.id)
    return Response(status_code=204)


@router.post("/videos/{video_id}/samenvoegen", status_code=204)
def samenvoegen(video: Video = Depends(haal_video), db: Session = Depends(get_db)):
    """Nog een keer proberen als samenvoegen is mislukt."""
    statussen = list(db.scalars(select(Scene.status).where(Scene.video_id == video.id)))
    if video.status != "mislukt" or not statussen or set(statussen) != {"goedgekeurd"}:
        raise fout(409, None, "Er valt nu niets samen te voegen.")
    video.status, video.fout = "samenvoegen", None
    db.commit()
    verwerking.start_samenvoegen(video.id)
    return Response(status_code=204)


@router.get("/scenes/{scene_id}/video")
def scene_video(scene: Scene = Depends(haal_scene)):
    if not scene.video_bestand:
        raise fout(404, None, "Deze scène heeft nog geen video.")
    return FileResponse(verwerking.map_van(scene.video_id) / scene.video_bestand, media_type="video/mp4")


@router.get("/videos/{video_id}/eindvideo")
def eindvideo(video: Video = Depends(haal_video)):
    if not video.eindbestand:
        raise fout(404, None, "De eindvideo is er nog niet.")
    return FileResponse(
        verwerking.map_van(video.id) / video.eindbestand,
        media_type="video/mp4",
        filename=f"video-{video.id}.mp4",
        content_disposition_type="inline",
    )
