"""Vult een lege database met voorbeelden: python -m app.voorbeelddata

De VRAM-waarden en licenties zijn voorbeelden, geen gecontroleerde gegevens.
"""
from sqlalchemy import select

from .config import MODELLEN_MAP
from .database import Sessie
from .main import database_klaarzetten
from .tabellen import Gebruiker, Model, Taaktype, Template, TemplateModel


def vullen():
    database_klaarzetten()
    # ltx-2.3 maken we bewust niet aan: zo zie je de status "Map niet gevonden".
    for naam in ["voxcpm2", "ltx-2.5", "sdxl-1.0", "sd-1.5", "nieuw-videomodel"]:
        (MODELLEN_MAP / naam).mkdir(parents=True, exist_ok=True)

    with Sessie() as db:
        if db.scalar(select(Model.id)):
            print("Er staan al modellen in de database. Er is niets toegevoegd.")
            return
        taak = {t.code: t for t in db.scalars(select(Taaktype))}
        beheerder = db.scalars(select(Gebruiker)).first().id

        def model(naam, versie, code, map_pad, loader, vram, actief=True):
            return Model(
                naam=naam, versie=versie, taaktype_id=taak[code].id, map_pad=map_pad,
                loader=loader, vram_gb=vram, licentie="Voorbeeld", actief=actief,
                toegevoegd_door=beheerder,
            )

        audio = model("VoxCPM2", "2.0", "text-to-audio", "voxcpm2", "voxcpm", 8)
        video = model("LTX", "2.5", "image-text-to-video", "ltx-2.5", "ltx", 48)
        beeld = model("Stable Diffusion XL", "1.0", "text-to-image", "sdxl-1.0", "diffusers", 12)
        oud = model("Stable Diffusion", "1.5", "text-to-image", "sd-1.5", "diffusers", 4, False)
        weg = model("LTX", "2.3", "image-text-to-video", "ltx-2.3", "ltx", 40)
        instructie = Template(naam="Instructievideo", aangemaakt_door=beheerder)
        voorlezen = Template(naam="Tekst voorlezen", aangemaakt_door=beheerder)
        afbeelding = Template(naam="Afbeelding maken", aangemaakt_door=beheerder)
        db.add_all([audio, video, beeld, oud, weg, instructie, voorlezen, afbeelding])
        db.flush()  # geeft alles een id, zodat we kunnen koppelen
        for template, gekozen in [
            (instructie, [audio, video]),
            (voorlezen, [audio]),
            (afbeelding, [beeld]),
        ]:
            for volgorde, m in enumerate(gekozen, 1):
                db.add(TemplateModel(template_id=template.id, model_id=m.id, volgorde=volgorde))
        db.commit()
        print("5 modellen en 3 templates toegevoegd.")


if __name__ == "__main__":
    vullen()
