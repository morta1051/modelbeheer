"""De schermen voor de beheerder. Opslaan en verwijderen gaat via de API."""
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import MAX_VRAM_GB, MODELLEN_MAP, mappen_op_server
from .database import get_db
from .loaders import LOADERS
from .modellen import haal_model, zoek_modellen
from .tabellen import Model, Taaktype

router = APIRouter(prefix="/beheer/modellen", include_in_schema=False)
html = Jinja2Templates(directory=Path(__file__).parent / "templates")


@router.get("")
def overzicht(
    request: Request,
    zoek: str = "",
    taak: str = "",
    status: str = "",
    db: Session = Depends(get_db),
):
    taak_id = int(taak) if taak.isdecimal() else None
    return html.TemplateResponse(
        request,
        "overzicht.html",
        {
            "modellen": zoek_modellen(db, zoek, taak_id, status),
            "taaktypes": db.scalars(select(Taaktype)).all(),
            "statussen": ["Beschikbaar", "Uitgeschakeld", "Bestanden ontbreken", "Map niet gevonden"],
            "zoek": zoek,
            "taak_id": taak_id,
            "status": status,
        },
    )


def formulier(request: Request, db: Session, model: Model | None):
    bezet = set(db.scalars(select(Model.map_pad)))
    mappen = [m for m in mappen_op_server() if m not in bezet]
    if model:
        mappen.insert(0, model.map_pad)
    return html.TemplateResponse(
        request,
        "formulier.html",
        {
            "model": model,
            "taaktypes": db.scalars(select(Taaktype)).all(),
            "mappen": mappen,
            "loaders": LOADERS,
            "max_vram": MAX_VRAM_GB,
        },
    )


@router.get("/nieuw")
def nieuw(request: Request, db: Session = Depends(get_db)):
    return formulier(request, db, None)


@router.get("/{model_id}")
def bewerken(
    request: Request, model: Model = Depends(haal_model), db: Session = Depends(get_db)
):
    return formulier(request, db, model)


@router.get("/{model_id}/testen")
def testen(request: Request, model: Model = Depends(haal_model)):
    return html.TemplateResponse(
        request,
        "testen.html",
        {
            "model": model,
            "ontbreekt": model.ontbreekt,
            "map_volledig": MODELLEN_MAP / model.map_pad,
        },
    )
