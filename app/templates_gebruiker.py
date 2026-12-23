"""De schermen voor de gebruiker: een template kiezen en gebruiken."""
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import MODELLEN_MAP, STEMMEN_MAP, stemmen
from .database import get_db
from .loaders import LoaderFout, maak_spraak
from .modellen import fout
from .schemas import SpraakInvoer
from .tabellen import Model, Template, TemplateModel

router = APIRouter(tags=["templates"])
html = Jinja2Templates(directory=Path(__file__).parent / "templates")


def audiomodel(db: Session, template: Template) -> Model | None:
    """Het model van een tekst-naar-audio template, of None als het een ander soort is."""
    modellen = db.scalars(
        select(Model).join(TemplateModel).where(TemplateModel.template_id == template.id)
    ).all()
    if len(modellen) == 1 and modellen[0].taaktype.code == "text-to-audio":
        return modellen[0]
    return None


def audiotemplates(db: Session) -> list[Template]:
    actief = select(Template).where(Template.actief).order_by(Template.naam)
    return [t for t in db.scalars(actief) if audiomodel(db, t)]


def haal_template(template_id: int, db: Session = Depends(get_db)) -> Template:
    template = db.get(Template, template_id)
    if template is None or not template.actief or audiomodel(db, template) is None:
        raise fout(404, None, "Deze template bestaat niet of is nog niet te gebruiken.")
    return template


@router.get("/templates", include_in_schema=False)
def overzicht(request: Request, db: Session = Depends(get_db)):
    return html.TemplateResponse(
        request, "templates.html", {"templates": audiotemplates(db)}
    )


@router.get("/templates/{template_id}", include_in_schema=False)
def voorlezen(
    request: Request,
    template: Template = Depends(haal_template),
    db: Session = Depends(get_db),
):
    return html.TemplateResponse(
        request,
        "voorlezen.html",
        {
            "template": template,
            "status": audiomodel(db, template).status,
            "stemmen": stemmen(),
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
