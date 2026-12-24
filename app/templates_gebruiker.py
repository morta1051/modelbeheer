"""De schermen voor de gebruiker: een template kiezen en gebruiken."""
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import MAX_VIDEO_TEKST, MODELLEN_MAP, STEMMEN_MAP, stemmen
from .database import get_db
from .loaders import LoaderFout, maak_spraak
from .modellen import fout
from .schemas import SpraakInvoer
from .tabellen import Model, Template, Video
from .templates_soort import modellen_van, soort

router = APIRouter(tags=["templates"])
html = Jinja2Templates(directory=Path(__file__).parent / "templates")


def audiomodel(db: Session, template: Template) -> Model:
    return modellen_van(db, template.id)["text-to-audio"]


def bruikbare_templates(db: Session, gezocht: str | None = None) -> list[Template]:
    actief = select(Template).where(Template.actief).order_by(Template.naam)
    return [t for t in db.scalars(actief) if soort(db, t) and gezocht in (None, soort(db, t))]


def haal_template(template_id: int, db: Session = Depends(get_db)) -> Template:
    template = db.get(Template, template_id)
    if template is None or not template.actief or soort(db, template) is None:
        raise fout(404, None, "Deze template bestaat niet of is nog niet te gebruiken.")
    return template


@router.get("/templates", include_in_schema=False)
def overzicht(request: Request, db: Session = Depends(get_db)):
    videos = db.scalars(select(Video).order_by(Video.id.desc()).limit(10)).all()
    return html.TemplateResponse(
        request, "templates.html", {"templates": bruikbare_templates(db), "videos": videos}
    )


@router.get("/templates/{template_id}", include_in_schema=False)
def gebruiken(
    request: Request,
    template: Template = Depends(haal_template),
    db: Session = Depends(get_db),
):
    is_video = soort(db, template) == "video"
    return html.TemplateResponse(
        request,
        "video_nieuw.html" if is_video else "voorlezen.html",
        {
            "template": template,
            "status": audiomodel(db, template).status,
            "stemmen": stemmen(),
            "max_tekst": MAX_VIDEO_TEKST,
        },
    )


@router.get("/stemmen/{naam}")
def beluisteren(naam: str):
    """Het voorbeeld van een stem."""
    # Alleen namen uit de lijst: zo kan niemand andere bestanden opvragen.
    if naam not in stemmen():
        raise fout(404, None, "Deze stem bestaat niet.")
    return FileResponse(STEMMEN_MAP / f"{naam}.wav", media_type="audio/wav")


@router.post("/templates/{template_id}/spraak", response_class=Response)
def spraak(
    invoer: SpraakInvoer,
    template: Template = Depends(haal_template),
    db: Session = Depends(get_db),
):
    """Leest de tekst voor met de gekozen stem en geeft een wav-bestand terug."""
    if soort(db, template) != "audio":
        raise fout(404, None, "Deze template maakt geen losse audio.")
    model = audiomodel(db, template)
    if model.status != "Beschikbaar":
        raise fout(503, None, f"Het model van deze template is niet te gebruiken: {model.status}.")
    if invoer.stem not in stemmen():
        raise fout(422, "stem", "Kies een bestaande stem.")
    try:
        wav = maak_spraak(
            model.loader,
            MODELLEN_MAP / model.map_pad,
            invoer.tekst,
            STEMMEN_MAP / f"{invoer.stem}.wav",
        )
    except LoaderFout as e:
        raise fout(503, None, str(e))
    return Response(wav, media_type="audio/wav")
