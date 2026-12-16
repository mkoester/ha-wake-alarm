import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sounds_catalogue", ROOT / "scripts" / "sounds_catalogue.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)

META = json.loads((ROOT / "sounds" / "metadata.json").read_text())


def test_catalogue_names_only_files_that_exist():
    files = {"wald.mp3": ("aa", 10), "alarm.mp3": ("bb", 5)}
    cat = sc.catalogue(META, files)
    assert [s["file"] for s in cat["sounds"]] == ["wald.mp3", "alarm.mp3"]
    assert cat["sounds"][1] == {"file": "alarm.mp3", "kind": "alarm", "sha256": "bb", "size": 5}


def test_sounds_md_attributes_every_shipped_file():
    md = sc.sounds_md(META, {"bach.mp3": ("aa", 1), "regen.mp3": ("bb", 1)})
    assert "Bojan Marušič" in md and "CC BY-SA 4.0" in md
    assert "Rastislav Gulasa" not in md  # wald.mp3 not shipped


def test_every_non_own_sound_has_author_licence_and_changes():
    for s in META["sounds"]:
        assert s["license"]["name"] and s["license"]["url"]
        if s["source"]["url"]:
            assert s["source"]["author"] and s["changes"]


def test_shipped_catalogue_parses():
    from custom_components.gentle_wake.sounds import parse_catalogue

    parse_catalogue((ROOT / "custom_components" / "gentle_wake" / "sounds.json").read_text())
