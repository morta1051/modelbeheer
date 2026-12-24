# Modelbeheer

Prototype waarmee een beheerder AI-modellen registreert, bewerkt en verwijdert.
Gemaakt met FastAPI, SQLAlchemy en SQLite.

**Er zit nog geen login in.** Draai het alleen op je eigen computer.

## Starten

Je hebt Python 3.10 of nieuwer nodig. Voer dit uit in de map `modelbeheer` (Windows):

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.voorbeelddata
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Gebruik op Linux `.venv/bin/python` in plaats van `.venv\Scripts\python`.

- Schermen: http://127.0.0.1:8000
- API uitproberen: http://127.0.0.1:8000/docs

De derde regel vult de database met voorbeelden en is niet verplicht.
Opnieuw beginnen? Stop de server en verwijder `modelbeheer.db`.

## Tekst voorlezen met een vaste stem

Werkt VoxCPM2 (zie hieronder)? Maak dan eenmalig de stemmen:

```
.venv\Scripts\python -m app.stemmen_maken
```

Start de app, open **Templates** en kies **Tekst voorlezen**.

Elk wav-bestand in `stemmen/` is een stem in de lijst. Een stem toevoegen is een opname van
ongeveer 10 seconden in die map zetten. Gebruik alleen een stem waarvoor je toestemming hebt.
Commit de map `stemmen/`, dan klinken de stemmen op elke computer hetzelfde.

## Instructievideo

1. Installeer de nieuwe pakketten: `.venv\Scripts\python -m pip install -r requirements.txt`
2. Maak de templates en stemmen: `.venv\Scripts\python -m app.stemmen_maken`
3. Start de app, open **Templates** en kies **Instructievideo**.

Upload een afbeelding, kies een stem en typ de tekst. De tekst wordt per zin verdeeld over
scènes van hoogstens 15 seconden. Keur elke scène goed of af. Zijn alle scènes goedgekeurd,
dan maakt ffmpeg er een mp4 van. De bestanden staan in `uitvoer/`.

**Proefmodus:** de loader voor LTX is nog niet geschreven. Daarom toont elke scène de
stilstaande afbeelding met de echte stem, zonder mondbewegingen.

## Tests

```
.venv\Scripts\python -m pytest
```

## Bestanden

| Bestand | Inhoud |
|---|---|
| `app/tabellen.py` | De tabellen uit de ERD |
| `app/schemas.py` | Controle van de invoer |
| `app/modellen.py` | De API-endpoints en de regels |
| `app/paginas.py` | De schermen voor de beheerder |
| `app/templates_gebruiker.py` | De schermen voor de gebruiker |
| `app/stemmen_maken.py` | Maakt de templates en vaste stemmen |
| `app/videos.py` | Uploaden, goed- en afkeuren, eindvideo |
| `app/verwerking.py` | Wachtrij die de scènes maakt en samenvoegt |
| `app/scenes.py` | Tekst verdelen over scènes |
| `app/media.py` | Alles met ffmpeg |
| `app/templates_soort.py` | Is een template voor audio of video? |
| `app/config.py` | Instellingen |
| `app/loaders.py` | De code die een model laadt en gebruikt |
| `app/database.py` | Verbinding met SQLite |
| `app/voorbeelddata.py` | Voorbeelden |

## Een model toevoegen

1. Zet een map met de modelbestanden in `modellen/`.
2. Kies in het scherm **Model toevoegen** en selecteer die map.

Staan de modellen ergens anders? Zet dan de omgevingsvariabele `MODELLEN_MAP` op die map.

## VoxCPM2 gebruiken

Zet deze bestanden direct in `modellen/voxcpm2` (niet in een submap):

- `config.json`
- `model.safetensors`
- `audiovae.pth`
- `tokenizer.json`
- `tokenizer_config.json`

Kopieer ook de andere bestanden uit de download mee, zoals `special_tokens_map.json`.

Je hebt Python 3.10, 3.11 of 3.12 nodig en ongeveer 8 GB VRAM. Installeer in dezelfde omgeving:

```
.venv\Scripts\python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
.venv\Scripts\python -m pip install -r requirements-voxcpm.txt
```

Klik daarna in het overzicht bij het model op **Testen**.

De loaders voor `diffusers` en `ltx` zijn nog niet geschreven. Zie `app/loaders.py`.
