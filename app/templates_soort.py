"""Welk soort template is het? Dat volgt uit de modellen die de beheerder koppelde."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .tabellen import Model, Template, TemplateModel

SOORTEN = {
    frozenset({"text-to-audio"}): "audio",
    frozenset({"text-to-audio", "image-text-to-video"}): "video",
}


def modellen_van(db: Session, template_id: int) -> dict[str, Model]:
    """De modellen van een template, per taak."""
    gekoppeld = db.scalars(
        select(Model).join(TemplateModel).where(TemplateModel.template_id == template_id)
    ).all()
    per_taak = {m.taaktype.code: m for m in gekoppeld}
    # Twee modellen voor dezelfde taak kunnen we niet gebruiken.
    return per_taak if len(per_taak) == len(gekoppeld) else {}


def soort(db: Session, template: Template) -> str | None:
    return SOORTEN.get(frozenset(modellen_van(db, template.id)))
