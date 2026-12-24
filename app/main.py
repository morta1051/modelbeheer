"""Start van de applicatie: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from . import modellen, paginas, templates_gebruiker, verwerking, videos
from .database import Basis, Sessie, engine
from .tabellen import Gebruiker, Taaktype


def database_klaarzetten():
    """Maakt de tabellen en de vaste gegevens aan, als die er nog niet zijn."""
    Basis.metadata.create_all(engine)
    with Sessie() as db:
        if db.scalar(select(Taaktype.id)) is None:
            db.add_all(
                [
                    Taaktype(code="text-to-image", naam="Tekst naar afbeelding"),
                    Taaktype(code="text-to-audio", naam="Tekst naar audio"),
                    Taaktype(code="image-text-to-video", naam="Afbeelding en tekst naar video"),
                ]
            )
        if db.scalar(select(Gebruiker.id)) is None:
            # "geen-login" is geen geldige hash, dus hiermee kan niemand inloggen.
            db.add(
                Gebruiker(
                    naam="Beheerder",
                    email="beheerder@example.com",
                    wachtwoord_hash="geen-login",
                    rol="beheerder",
                )
            )
        db.commit()


@asynccontextmanager
async def bij_start(app: FastAPI):
    database_klaarzetten()
    verwerking.herstel_na_herstart()
    yield


app = FastAPI(title="Modelbeheer", lifespan=bij_start)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(modellen.router)
app.include_router(paginas.router)
app.include_router(templates_gebruiker.router)
app.include_router(videos.router)


@app.get("/", include_in_schema=False)
def start():
    return RedirectResponse("/beheer/modellen")
