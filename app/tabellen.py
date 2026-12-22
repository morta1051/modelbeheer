"""De vijf tabellen uit de ERD."""
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import MODELLEN_MAP, mappen_op_server
from .database import Basis
from .loaders import ontbrekende_bestanden


class Gebruiker(Basis):
    __tablename__ = "gebruiker"

    id: Mapped[int] = mapped_column(primary_key=True)
    naam: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    wachtwoord_hash: Mapped[str] = mapped_column(String(255))
    rol: Mapped[str] = mapped_column(String(20))


class Taaktype(Basis):
    __tablename__ = "taaktype"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    naam: Mapped[str] = mapped_column(String(100))


class TemplateModel(Basis):
    """Koppeltabel: welke modellen gebruikt een template, en in welke volgorde."""

    __tablename__ = "template_model"

    template_id: Mapped[int] = mapped_column(
        ForeignKey("template.id", ondelete="CASCADE"), primary_key=True
    )
    model_id: Mapped[int] = mapped_column(
        ForeignKey("model.id", ondelete="RESTRICT"), primary_key=True
    )
    volgorde: Mapped[int]


class Template(Basis):
    __tablename__ = "template"

    id: Mapped[int] = mapped_column(primary_key=True)
    aangemaakt_door: Mapped[int] = mapped_column(ForeignKey("gebruiker.id"))
    naam: Mapped[str] = mapped_column(String(100), unique=True)
    beschrijving: Mapped[str | None] = mapped_column(Text)
    actief: Mapped[bool] = mapped_column(default=True)
    aangemaakt_op: Mapped[datetime] = mapped_column(default=datetime.now)


class Model(Basis):
    __tablename__ = "model"
    __table_args__ = (UniqueConstraint("naam", "versie"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    taaktype_id: Mapped[int] = mapped_column(ForeignKey("taaktype.id"))
    toegevoegd_door: Mapped[int] = mapped_column(ForeignKey("gebruiker.id"))
    naam: Mapped[str] = mapped_column(String(100))
    versie: Mapped[str] = mapped_column(String(30))
    map_pad: Mapped[str] = mapped_column(String(255), unique=True)
    loader: Mapped[str] = mapped_column(String(50))
    vram_gb: Mapped[int]
    licentie: Mapped[str] = mapped_column(String(100))
    bron_url: Mapped[str | None] = mapped_column(Text)
    actief: Mapped[bool] = mapped_column(default=True)
    toegevoegd_op: Mapped[datetime] = mapped_column(default=datetime.now)

    taaktype: Mapped[Taaktype] = relationship()
    toevoeger: Mapped[Gebruiker] = relationship()
    # viewonly: SQLAlchemy mag koppelingen nooit zelf weghalen bij het verwijderen.
    templates: Mapped[list[Template]] = relationship(
        secondary="template_model", viewonly=True, order_by="Template.naam"
    )

    @property
    def status(self) -> str:
        """Wordt berekend en staat dus niet in de database."""
        if self.map_pad not in mappen_op_server():
            return "Map niet gevonden"
        if self.ontbreekt:
            return "Bestanden ontbreken"
        return "Beschikbaar" if self.actief else "Uitgeschakeld"

    @property
    def ontbreekt(self) -> list[str]:
        """Bestanden die de loader nodig heeft, maar die niet in de map staan."""
        return ontbrekende_bestanden(self.loader, MODELLEN_MAP / self.map_pad)

    @property
    def gebruikt_in(self) -> list[str]:
        return [t.naam for t in self.templates]
