"""Uitvoeren met: python -m pytest

De tests gebruiken een eigen tijdelijke database en modellenmap.
"""
import io
import os
import sys
import tempfile
import types
import wave
from pathlib import Path

import pytest

TIJDELIJK = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = f"sqlite:///{TIJDELIJK / 'test.db'}"
os.environ["MODELLEN_MAP"] = str(TIJDELIJK / "modellen")
os.environ["STEMMEN_MAP"] = str(TIJDELIJK / "stemmen")
os.environ["UITVOER_MAP"] = str(TIJDELIJK / "uitvoer")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app import loaders, stemmen_maken  # noqa: E402
from app.database import Basis, Sessie, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.tabellen import Model, Template  # noqa: E402
from app.voorbeelddata import vullen  # noqa: E402

NIEUW = {
    "naam": "Nieuw model", "versie": "1.0", "taaktype_id": 3, "map_pad": "nieuw-videomodel",
    "loader": "ltx", "vram_gb": 24, "licentie": "MIT",
}


@pytest.fixture
def client():
    Basis.metadata.drop_all(engine)
    vullen()
    with TestClient(app) as c:
        yield c


def zoek(client, naam, versie):
    return next(m for m in client.get("/modellen").json() if (m["naam"], m["versie"]) == (naam, versie))


def test_lijst_en_filters(client):
    assert len(client.get("/modellen").json()) == 5
    assert len(client.get("/modellen?zoek=ltx").json()) == 2
    assert len(client.get("/modellen?taaktype_id=2").json()) == 1
    weg = client.get("/modellen", params={"status": "Map niet gevonden"}).json()
    assert [m["map_pad"] for m in weg] == ["ltx-2.3"]


def test_toevoegen(client):
    antwoord = client.post("/modellen", json=NIEUW)
    assert antwoord.status_code == 201
    assert antwoord.json()["status"] == "Beschikbaar"


@pytest.mark.parametrize("wijziging, code, veld", [
    ({"map_pad": "../geheim"}, 422, "map_pad"),
    ({"map_pad": "voxcpm2"}, 409, "map_pad"),
    ({"naam": "LTX", "versie": "2.5"}, 409, "versie"),
    ({"loader": "onbekend"}, 422, "loader"),
    ({"taaktype_id": 99}, 422, "taaktype_id"),
])
def test_toevoegen_geweigerd(client, wijziging, code, veld):
    antwoord = client.post("/modellen", json=NIEUW | wijziging)
    assert antwoord.status_code == code
    assert antwoord.json()["detail"]["veld"] == veld


@pytest.mark.parametrize("wijziging", [
    {"naam": "   "}, {"vram_gb": 0}, {"vram_gb": 97}, {"bron_url": "javascript:alert(1)"},
])
def test_ongeldige_invoer(client, wijziging):
    assert client.post("/modellen", json=NIEUW | wijziging).status_code == 422


def test_wijzigen(client):
    model = zoek(client, "Stable Diffusion", "1.5")
    antwoord = client.put(f"/modellen/{model['id']}", json=model | {"vram_gb": 6, "actief": True})
    assert antwoord.status_code == 200
    assert (antwoord.json()["vram_gb"], antwoord.json()["status"]) == (6, "Beschikbaar")


def test_taak_ligt_vast_bij_gebruik(client):
    model = zoek(client, "VoxCPM2", "2.0")
    assert client.put(f"/modellen/{model['id']}", json=model | {"taaktype_id": 1}).status_code == 409


def test_verwijderen(client):
    model = zoek(client, "Stable Diffusion", "1.5")
    assert client.delete(f"/modellen/{model['id']}").status_code == 204
    assert client.get(f"/modellen/{model['id']}").status_code == 404
    assert (TIJDELIJK / "modellen" / "sd-1.5").is_dir()  # bestanden blijven staan


def test_verwijderen_geblokkeerd_bij_gebruik(client):
    model = zoek(client, "VoxCPM2", "2.0")
    antwoord = client.delete(f"/modellen/{model['id']}")
    assert antwoord.status_code == 409
    assert "Instructievideo" in antwoord.json()["detail"]["melding"]


def test_database_blokkeert_zelf_ook(client):
    """Bewijst dat ON DELETE RESTRICT werkt in SQLite."""
    model = zoek(client, "VoxCPM2", "2.0")
    with Sessie() as db, pytest.raises(IntegrityError):
        db.execute(delete(Model).where(Model.id == model["id"]))


def test_schermen(client):
    model = zoek(client, "VoxCPM2", "2.0")
    assert "Modellenmagazijn" in client.get("/").text
    assert "VoxCPM2" not in client.get("/beheer/modellen?zoek=ltx&taak=&status=").text
    assert "Model toevoegen" in client.get("/beheer/modellen/nieuw").text
    assert "Gebruikt in: Instructievideo" in client.get(f"/beheer/modellen/{model['id']}").text


def test_spraak_zonder_bestanden(client):
    model = zoek(client, "VoxCPM2", "2.0")
    assert model["status"] == "Bestanden ontbreken"
    antwoord = client.post(f"/modellen/{model['id']}/testen", json={"tekst": "Hallo"})
    assert antwoord.status_code == 503
    assert "model.safetensors" in antwoord.json()["detail"]["melding"]


def test_spraak_met_nagemaakt_model(client, monkeypatch):
    """Test de route zonder het echte model: voxcpm is hier vervangen door een nepversie."""
    np = pytest.importorskip("numpy")

    class NepVoxCPM:
        tts_model = types.SimpleNamespace(sample_rate=48000)

        @classmethod
        def from_pretrained(cls, pad, load_denoiser, optimize):
            assert Path(pad).is_dir()
            return cls()

        def generate(self, text):
            return np.zeros(4800, dtype="float32")

    monkeypatch.setitem(sys.modules, "voxcpm", types.SimpleNamespace(VoxCPM=NepVoxCPM))
    map_ = TIJDELIJK / "modellen" / "voxcpm2"
    namen = ["config.json", "model.safetensors", "audiovae.pth", "tokenizer.json", "tokenizer_config.json"]
    for naam in namen:
        (map_ / naam).touch()
    try:
        model = zoek(client, "VoxCPM2", "2.0")
        assert model["status"] == "Beschikbaar"
        antwoord = client.post(f"/modellen/{model['id']}/testen", json={"tekst": "Hallo"})
        assert antwoord.status_code == 200
        with wave.open(io.BytesIO(antwoord.content)) as wav:
            assert (wav.getframerate(), wav.getnframes()) == (48000, 4800)
    finally:
        for naam in namen:
            (map_ / naam).unlink()


@pytest.fixture
def nepstemmen(client, monkeypatch):
    """Nagemaakt VoxCPM plus lege modelbestanden. Geeft de lijst met aanroepen terug."""
    np = pytest.importorskip("numpy")
    aanroepen = []

    class NepVoxCPM:
        tts_model = types.SimpleNamespace(sample_rate=48000)

        @classmethod
        def from_pretrained(cls, pad, load_denoiser, optimize):
            return cls()

        def generate(self, text, reference_wav_path=None):
            aanroepen.append((text, reference_wav_path))
            return np.zeros(4800, dtype="float32")

    monkeypatch.setitem(sys.modules, "voxcpm", types.SimpleNamespace(VoxCPM=NepVoxCPM))
    monkeypatch.setattr(loaders, "_geladen", {"map": None, "loader": None})
    bestanden = [
        TIJDELIJK / "modellen" / "voxcpm2" / naam
        for naam in ["config.json", "model.safetensors", "audiovae.pth", "tokenizer.json", "tokenizer_config.json"]
    ]
    for bestand in bestanden:
        bestand.touch()
    yield aanroepen
    for bestand in bestanden + list((TIJDELIJK / "stemmen").glob("*.wav")):
        bestand.unlink(missing_ok=True)


def template_id(naam):
    with Sessie() as db:
        return db.query(Template).filter_by(naam=naam).one().id


def test_stemmen_maken(nepstemmen):
    stemmen_maken.maken()
    stemmen_maken.maken()  # de tweede keer blijft alles staan
    assert sorted(b.name for b in (TIJDELIJK / "stemmen").glob("*.wav")) == ["man.wav", "vrouw.wav"]
    assert len(nepstemmen) == 2
    assert all(tekst.startswith("(") and referentie is None for tekst, referentie in nepstemmen)


def test_stemmen_maken_maakt_ontbrekende_template(client, nepstemmen):
    with Sessie() as db:
        db.delete(db.get(Template, template_id("Tekst voorlezen")))
        db.commit()
    stemmen_maken.maken()
    assert "Tekst voorlezen" in client.get("/templates").text


def test_alleen_audiotemplates(client, nepstemmen):
    pagina = client.get("/templates").text
    assert "Tekst voorlezen" in pagina
    assert "Instructievideo" in pagina and "Afbeelding maken" not in pagina
    assert client.get(f"/templates/{template_id('Afbeelding maken')}").status_code == 404


@pytest.mark.parametrize("stem", ["man", "vrouw"])
def test_gekozen_stem_gaat_naar_het_model(client, nepstemmen, stem):
    stemmen_maken.maken()
    nummer = template_id("Tekst voorlezen")
    assert f'value="{stem}"' in client.get(f"/templates/{nummer}").text
    assert client.get(f"/stemmen/{stem}").headers["content-type"] == "audio/wav"

    antwoord = client.post(f"/templates/{nummer}/spraak", json={"tekst": "Hallo", "stem": stem})
    assert antwoord.status_code == 200
    assert antwoord.headers["content-type"] == "audio/wav"
    assert nepstemmen[-1] == ("Hallo", str(TIJDELIJK / "stemmen" / f"{stem}.wav"))


@pytest.mark.parametrize("invoer", [
    {"tekst": "Hallo", "stem": "onbekend"},
    {"tekst": "Hallo", "stem": "../geheim"},
    {"tekst": "   ", "stem": "man"},
    {"tekst": "a" * 501, "stem": "man"},
    {"tekst": "Hallo"},
])
def test_spraak_geweigerd(client, nepstemmen, invoer):
    stemmen_maken.maken()
    nummer = template_id("Tekst voorlezen")
    assert client.post(f"/templates/{nummer}/spraak", json=invoer).status_code == 422


def test_uitgeschakeld_model(client, nepstemmen):
    stemmen_maken.maken()
    model = zoek(client, "VoxCPM2", "2.0")
    assert client.put(f"/modellen/{model['id']}", json=model | {"actief": False}).status_code == 200
    antwoord = client.post(
        f"/templates/{template_id('Tekst voorlezen')}/spraak", json={"tekst": "Hallo", "stem": "man"}
    )
    assert antwoord.status_code == 503
    assert "Uitgeschakeld" in antwoord.json()["detail"]["melding"]
