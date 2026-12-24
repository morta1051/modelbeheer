"""Eenmalig klaarzetten van de templates en stemmen: python -m app.stemmen_maken

Maakt de vaste stemmen met het audiomodel van de template. Bestaande stemmen blijven staan,
zodat een stem altijd hetzelfde klinkt. Wil je een nieuwe, verwijder dan eerst het bestand.
"""
import sys

from sqlalchemy import select

from .config import MODELLEN_MAP, STEMMEN_MAP
from .database import Sessie
from .loaders import LoaderFout, maak_spraak
from .main import database_klaarzetten
from .tabellen import Gebruiker, Model, Taaktype, Template, TemplateModel
from .templates_gebruiker import audiomodel, bruikbare_templates

# VoxCPM2 verzint een stem bij de beschrijving tussen haakjes.
BESCHRIJVINGEN = {
    "vrouw": "(A middle-aged woman, calm and clear voice, relaxed pace)",
    "man": "(A middle-aged man, calm and warm voice, relaxed pace)",
}
VOORBEELDZIN = "Hallo, fijn dat je er bent. Ik leg je rustig uit hoe dit werkt."


def zoek_model(db) -> Model:
    """Het model van de eerste audiotemplate. Is er geen template, dan maken we die."""
    templates = bruikbare_templates(db, "audio")
    if templates:
        model = audiomodel(db, templates[0])
        if model.status != "Beschikbaar":
            sys.exit(f"Het model van {templates[0].naam} is niet te gebruiken: {model.status}.")
        return model

    modellen = db.scalars(select(Model).where(Model.loader == "voxcpm")).all()
    model = next((m for m in modellen if m.status == "Beschikbaar"), None)
    if model is None:
        sys.exit("Er is geen beschikbaar VoxCPM-model. Registreer het eerst bij Modellen.")
    if db.scalar(select(Template.id).where(Template.naam == "Tekst voorlezen")):
        sys.exit("De template Tekst voorlezen bestaat al, maar is niet als audiotemplate te gebruiken.")
    beheerder = db.scalars(select(Gebruiker).where(Gebruiker.rol == "beheerder")).first()
    template = Template(naam="Tekst voorlezen", aangemaakt_door=beheerder.id)
    db.add(template)
    db.flush()
    db.add(TemplateModel(template_id=template.id, model_id=model.id, volgorde=1))
    db.commit()
    print("Template Tekst voorlezen aangemaakt.")
    return model


def zorg_voor_videotemplate(db, spraakmodel: Model):
    """Koppelt het audiomodel en een videomodel aan Instructievideo, als er geen videotemplate is."""
    if bruikbare_templates(db, "video"):
        return
    video = db.scalars(
        select(Model).join(Taaktype).where(Taaktype.code == "image-text-to-video", Model.actief)
    ).first()
    if video is None:
        print("Nog geen videotemplate: registreer eerst een videomodel bij Modellen.")
        return
    if db.scalar(select(Template.id).where(Template.naam == "Instructievideo")):
        print("De template Instructievideo bestaat al, maar is uitgeschakeld of anders ingesteld.")
        return
    beheerder = db.scalars(select(Gebruiker).where(Gebruiker.rol == "beheerder")).first()
    template = Template(naam="Instructievideo", aangemaakt_door=beheerder.id)
    db.add(template)
    db.flush()
    for volgorde, model in enumerate([spraakmodel, video], 1):
        db.add(TemplateModel(template_id=template.id, model_id=model.id, volgorde=volgorde))
    db.commit()
    print("Template Instructievideo aangemaakt.")


def maken():
    database_klaarzetten()
    with Sessie() as db:
        model = zoek_model(db)
        loader, map_ = model.loader, MODELLEN_MAP / model.map_pad
        zorg_voor_videotemplate(db, model)

    STEMMEN_MAP.mkdir(parents=True, exist_ok=True)
    for naam, beschrijving in BESCHRIJVINGEN.items():
        bestand = STEMMEN_MAP / f"{naam}.wav"
        if bestand.exists():
            print(f"{bestand.name} bestaat al.")
            continue
        print(f"{bestand.name} maken...")
        try:
            bestand.write_bytes(maak_spraak(loader, map_, beschrijving + VOORBEELDZIN))
        except LoaderFout as e:
            sys.exit(str(e))
    print(f"Klaar. De stemmen staan in {STEMMEN_MAP}")


if __name__ == "__main__":
    maken()
