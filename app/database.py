"""Verbinding met de database."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)
Sessie = sessionmaker(bind=engine)


class Basis(DeclarativeBase):
    pass


if IS_SQLITE:

    @event.listens_for(engine, "connect")
    def sqlite_instellen(verbinding, _):
        # SQLite controleert foreign keys alleen als je dit per verbinding aanzet.
        verbinding.execute("PRAGMA foreign_keys = ON")
        # Met WAL kan de ene gebruiker lezen terwijl de andere schrijft.
        verbinding.execute("PRAGMA journal_mode = WAL")


def get_db():
    with Sessie() as db:
        yield db
