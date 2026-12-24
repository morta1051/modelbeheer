"""De videostroom, met een nagemaakt audiomodel en ffmpeg."""
import io
import subprocess
import wave

import pytest

from app import media, scenes, stemmen_maken, verwerking
from app.database import Sessie
from app.tabellen import Scene, Video
from test_modellen import TIJDELIJK, client, nepstemmen, template_id  # noqa: F401


def wav(seconden: float, snelheid: int = 8000) -> bytes:
    bestand = io.BytesIO()
    with wave.open(bestand, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(snelheid)
        w.writeframes(bytes(round(seconden * snelheid) * 2))
    return bestand.getvalue()


def per_woord(seconden):
    return lambda tekst: wav(seconden * len(tekst.split()))


def test_zinnen():
    assert scenes.zinnen("Dit is er een. En twee!\nDrie?") == ["Dit is er een.", "En twee!", "Drie?"]
    assert scenes.zinnen("Neem bijv. een foto. Vraag dr. Jansen.") == ["Neem bijv. een foto.", "Vraag dr. Jansen."]


def test_hele_zinnen_per_scene():
    uit = scenes.verdeel("Een twee drie. Vier vijf zes. Zeven acht negen.", per_woord(2))
    assert [s.tekst for s in uit] == ["Een twee drie. Vier vijf zes.", "Zeven acht negen."]
    assert all(s.seconden <= scenes.MAX_SECONDEN for s in uit)


@pytest.mark.parametrize("tekst", [
    "Een twee drie vier, vijf zes zeven acht, negen tien elf twaalf.",
    "Een twee drie vier vijf zes zeven acht negen tien elf twaalf.",
])
def test_te_lange_zin_wordt_geknipt(tekst):
    uit = scenes.verdeel(tekst, per_woord(2))
    assert len(uit) > 1 and all(s.seconden <= scenes.MAX_SECONDEN for s in uit)
    assert " ".join(s.tekst for s in uit).split() == tekst.split()  # geen woord kwijt


@pytest.fixture
def studio(client, nepstemmen, monkeypatch):
    """Stemmen, een afbeelding en een audiomodel dat 2 seconden per woord spreekt."""
    stemmen_maken.maken()
    echte = verwerking.maak_spraak

    def spraak(loader, map_, tekst, stem=None, wacht=False):
        echte(loader, map_, tekst, stem, wacht)  # loopt door de echte loader heen
        return wav(2 * len(tekst.split()))

    monkeypatch.setattr(verwerking, "maak_spraak", spraak)
    foto = TIJDELIJK / "foto.png"
    subprocess.run(
        [media.ffmpeg_pad(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=64x48",
         "-frames:v", "1", str(foto)], check=True,
    )
    return foto.read_bytes()


def maak(client, foto, tekst, stem="man"):
    antwoord = client.post(
        f"/templates/{template_id('Instructievideo')}/videos",
        files={"afbeelding": ("foto.png", foto)}, data={"stem": stem, "tekst": tekst},
    )
    verwerking.wacht_tot_klaar()
    return antwoord


def scenes_van(video_id):
    with Sessie() as db:
        return db.query(Scene).filter_by(video_id=video_id).order_by(Scene.volgorde).all()


def video_van(video_id):
    with Sessie() as db:
        return db.get(Video, video_id)


def seconden(pad):
    uit = subprocess.run([media.ffmpeg_pad(), "-i", str(pad)], capture_output=True, text=True).stderr
    uren, minuten, sec = uit.split("Duration: ")[1].split(",")[0].split(":")
    return int(uren) * 3600 + int(minuten) * 60 + float(sec)


TEKST = "Een twee drie vier. Vijf zes zeven acht. Negen tien elf twaalf."


def test_van_tekst_tot_eindvideo(client, studio):
    nummer = maak(client, studio, TEKST).json()["id"]
    alle = scenes_van(nummer)
    assert [s.status for s in alle] == ["klaar"] * 3
    assert "Proefmodus" in client.get(f"/videos/{nummer}").text
    assert client.get(f"/videos/{nummer}/eindvideo").status_code == 404

    for scene in alle:
        assert client.post(f"/scenes/{scene.id}/goedkeuren").status_code == 204
    verwerking.wacht_tot_klaar()

    assert video_van(nummer).status == "klaar"
    antwoord = client.get(f"/videos/{nummer}/eindvideo")
    assert antwoord.headers["content-type"] == "video/mp4"
    eind = TIJDELIJK / "uitvoer" / str(nummer) / "eindvideo.mp4"
    assert seconden(eind) == pytest.approx(sum(s.duur for s in alle), abs=0.3)


def test_alleen_de_afgekeurde_scene_verandert(client, studio):
    nummer = maak(client, studio, TEKST).json()["id"]
    een, twee, drie = scenes_van(nummer)
    client.post(f"/scenes/{een.id}/goedkeuren")
    client.post(f"/scenes/{twee.id}/afkeuren")
    voor = (TIJDELIJK / "uitvoer" / str(nummer) / een.video_bestand).read_bytes()

    antwoord = client.post(
        f"/scenes/{twee.id}/opnieuw", data={"tekst": "Nieuwe tekst."},
        files={"afbeelding": ("anders.png", studio)},
    )
    assert antwoord.status_code == 204
    verwerking.wacht_tot_klaar()

    na = scenes_van(nummer)
    assert [(s.tekst, s.status) for s in na][1] == ("Nieuwe tekst.", "klaar")
    assert na[1].afbeelding != twee.afbeelding and na[1].video_bestand != twee.video_bestand
    assert (na[0].status, na[0].video_bestand) == ("goedgekeurd", een.video_bestand)
    assert (na[2].status, na[2].video_bestand) == ("klaar", drie.video_bestand)
    assert (TIJDELIJK / "uitvoer" / str(nummer) / een.video_bestand).read_bytes() == voor


def test_langere_tekst_wordt_twee_scenes(client, studio):
    nummer = maak(client, studio, TEKST).json()["id"]
    een, twee, drie = scenes_van(nummer)
    client.post(f"/scenes/{twee.id}/afkeuren")
    client.post(f"/scenes/{twee.id}/opnieuw", data={"tekst": "A b c d e. F g h i j."})
    verwerking.wacht_tot_klaar()
    na = scenes_van(nummer)
    assert [s.tekst for s in na] == [een.tekst, "A b c d e.", "F g h i j.", drie.tekst]
    assert [s.volgorde for s in na] == [1, 2, 3, 4]
    assert all(s.status == "klaar" for s in na)


def test_geweigerde_invoer(client, studio):
    assert maak(client, b"geen afbeelding", TEKST).status_code == 422
    assert maak(client, studio, "   ").status_code == 422
    assert maak(client, studio, "a" * 2001).status_code == 422
    assert maak(client, studio, TEKST, stem="onbekend").status_code == 422
    nummer = maak(client, studio, TEKST).json()["id"]
    scene = scenes_van(nummer)[0]
    # Zonder afkeuren niet opnieuw, en na goedkeuren niet meer afkeuren.
    assert client.post(f"/scenes/{scene.id}/opnieuw", data={"tekst": "Nee."}).status_code == 409
    client.post(f"/scenes/{scene.id}/goedkeuren")
    assert client.post(f"/scenes/{scene.id}/afkeuren").status_code == 409


def test_fout_in_audiomodel_wordt_getoond(client, studio, monkeypatch):
    def stuk(*a, **k):
        raise verwerking.LoaderFout("Het model gaf een fout: stuk")

    monkeypatch.setattr(verwerking, "maak_spraak", stuk)
    nummer = maak(client, studio, TEKST).json()["id"]
    assert video_van(nummer).status == "mislukt"
    assert "Het model gaf een fout: stuk" in client.get(f"/videos/{nummer}").text
