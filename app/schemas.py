"""Wat er de API in en uit gaat. Pydantic controleert de invoer."""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .config import MAX_VRAM_GB


def tekst(maximaal: int):
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=maximaal)
    ]


class ModelInvoer(BaseModel):
    naam: tekst(100)
    versie: tekst(30)
    taaktype_id: int
    map_pad: tekst(255)
    loader: tekst(50)
    vram_gb: int = Field(ge=1, le=MAX_VRAM_GB)
    licentie: tekst(100)
    bron_url: str | None = Field(default=None, pattern=r"^https?://\S+$")
    actief: bool = True


class TestInvoer(BaseModel):
    tekst: tekst(500)


class SpraakInvoer(TestInvoer):
    stem: str


class ModelUitvoer(ModelInvoer):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    gebruikt_in: list[str]
    toegevoegd_op: datetime
