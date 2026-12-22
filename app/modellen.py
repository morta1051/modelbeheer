"""API-endpoints voor het beheren van modellen."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import MODELLEN_MAP, mappen_op_server
from .database import get_db
from .loaders import LOADERS, LoaderFout, maak_spraak
from .schemas import ModelInvoer, ModelUitvoer, TestInvoer
from .tabellen import Gebruiker, Model, Taaktype

router = APIRouter(prefix="/modellen", tags=["modellen"])


def huidige_beheerder(db: Session = Depends(get_db)) -> Gebruiker:
    """Tijdelijk: pakt de eerste beheerder. Vervang dit straks door een echte login."""
    return db.scalars(select(Gebruiker).where(Gebruiker.rol == "beheerder")).first()


def fout(code: int, veld: str | None, melding: str) -> HTTPException:
    return HTTPException(code, {"veld": veld, "melding": melding})


def haal_model(model_id: int, db: Session = Depends(get_db)) -> Model:
    model = db.get(Model, model_id)
    if model is None:
        raise fout(404, None, "Dit model bestaat niet.")
    return model


def zoek_modellen(db: Session, zoek="", taaktype_id=None, status="") -> list[Model]:
    vraag = select(Model).order_by(Model.naam, Model.versie)
    if zoek:
        vraag = vraag.where(Model.naam.icontains(zoek, autoescape=True))
    if taaktype_id:
        vraag = vraag.where(Model.taaktype_id == taaktype_id)
    modellen = db.scalars(vraag).all()
    # Status hangt af van de mappen op de server, dus die filteren we in Python.
    return [m for m in modellen if not status or m.status == status]


def controleer(db: Session, invoer: ModelInvoer, huidig: Model | None = None):
    """Regels die Pydantic niet kan controleren, omdat je er de database voor nodig hebt."""
    eigen_id = huidig.id if huidig else None

    if db.get(Taaktype, invoer.taaktype_id) is None:
        raise fout(422, "taaktype_id", "Kies een bestaande taak.")
    if invoer.loader not in LOADERS:
        raise fout(422, "loader", "Kies een bestaande loader.")
    # Een ontbrekende map mag blijven staan bij bewerken, maar je kunt hem niet nieuw kiezen.
    map_gewijzigd = huidig is None or huidig.map_pad != invoer.map_pad
    if map_gewijzigd and invoer.map_pad not in mappen_op_server():
        raise fout(422, "map_pad", "Deze map staat niet op de server.")
    if huidig and huidig.templates and huidig.taaktype_id != invoer.taaktype_id:
        raise fout(409, "taaktype_id", "De taak ligt vast, omdat een template dit model gebruikt.")

    zelfde_naam = select(Model.id).where(
        Model.naam == invoer.naam, Model.versie == invoer.versie, Model.id != eigen_id
    )
    if db.scalar(zelfde_naam):
        raise fout(409, "versie", "Deze naam en versie bestaan al.")
    zelfde_map = select(Model.id).where(Model.map_pad == invoer.map_pad, Model.id != eigen_id)
    if db.scalar(zelfde_map):
        raise fout(409, "map_pad", "Deze map hoort al bij een ander model.")


def opslaan(db: Session):
    """Vangnet: de database weigert het als iemand anders net iets heeft gewijzigd."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise fout(409, None, "Opslaan lukt niet door een andere wijziging. Vernieuw de pagina.")


@router.get("", response_model=list[ModelUitvoer])
def lijst(
    zoek: str = "",
    taaktype_id: int | None = None,
    status: str = "",
    db: Session = Depends(get_db),
):
    return zoek_modellen(db, zoek, taaktype_id, status)


@router.get("/{model_id}", response_model=ModelUitvoer)
def bekijken(model: Model = Depends(haal_model)):
    return model


@router.post("", response_model=ModelUitvoer, status_code=201)
def toevoegen(
    invoer: ModelInvoer,
    db: Session = Depends(get_db),
    beheerder: Gebruiker = Depends(huidige_beheerder),
):
    controleer(db, invoer)
    model = Model(**invoer.model_dump(), toegevoegd_door=beheerder.id)
    db.add(model)
    opslaan(db)
    return model


@router.put("/{model_id}", response_model=ModelUitvoer)
def wijzigen(
    invoer: ModelInvoer, model: Model = Depends(haal_model), db: Session = Depends(get_db)
):
    controleer(db, invoer, model)
    for veld, waarde in invoer.model_dump().items():
        setattr(model, veld, waarde)
    opslaan(db)
    return model


@router.delete("/{model_id}", status_code=204)
def verwijderen(model: Model = Depends(haal_model), db: Session = Depends(get_db)):
    """Haalt alleen de registratie weg. De bestanden blijven op de server staan."""
    if model.templates:
        raise fout(409, None, "Dit model is nog in gebruik bij: " + ", ".join(model.gebruikt_in))
    db.delete(model)
    opslaan(db)


@router.post("/{model_id}/testen", response_class=Response)
def testen(invoer: TestInvoer, model: Model = Depends(haal_model)):
    """Maakt spraak met dit model en geeft een wav-bestand terug."""
    try:
        wav = maak_spraak(model.loader, MODELLEN_MAP / model.map_pad, invoer.tekst)
    except LoaderFout as e:
        raise fout(503, None, str(e))
    return Response(wav, media_type="audio/wav")
