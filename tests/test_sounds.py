import hashlib
import json

from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.core import HomeAssistant

from custom_components.gentle_wake.downloads import BundledSounds
from custom_components.gentle_wake.sounds import Catalogue, Sound, media_item, missing, parse_catalogue, pick

BASE = "https://example.invalid/sounds/"


def sound(file, kind="nature", data=b"x"):
    return Sound(file, kind, hashlib.sha256(data).hexdigest(), len(data))


def test_parse_and_missing():
    cat = parse_catalogue(json.dumps({"base_url": BASE, "sounds": [
        {"file": "rain.mp3", "kind": "nature", "sha256": "ab", "size": 3},
        {"file": "bell.mp3", "kind": "alarm", "sha256": "cd", "size": 5},
    ]}))
    assert cat.url(cat.sounds[0]) == BASE + "rain.mp3"
    # bell is missing, rain has the wrong size (an interrupted download)
    assert [s.file for s in missing(cat, {"rain.mp3": 2})] == ["rain.mp3", "bell.mp3"]
    assert missing(cat, {"rain.mp3": 3, "bell.mp3": 5}) == []


def test_pick_never_repeats_last_time():
    a, b, bell = sound("a.mp3"), sound("b.mp3"), sound("bell.mp3", "alarm")
    pool = [a, b, bell]
    for f in (0.0, 0.5, 0.99):
        assert pick(pool, "nature", "a.mp3", f) == b
    assert pick([a, bell], "nature", "a.mp3", 0.5) == a  # the only one, even if it was last
    assert pick(pool, "alarm", None, 0.3) == bell
    assert pick([bell], "nature", None, 0.3) is None


def test_media_item():
    assert media_item("local", "rain.mp3")["media_content_id"] == "media-source://media_source/local/gentle_wake/rain.mp3"


async def test_download_checks_the_hash_and_keeps_good_files(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, tmp_path):
    good, bad = b"good sound" * 1000, b"tampered"
    cat = Catalogue(BASE, (sound("rain.mp3", data=good), sound("bell.mp3", "alarm", data=b"expected")))
    aioclient_mock.get(BASE + "rain.mp3", content=good)
    aioclient_mock.get(BASE + "bell.mp3", content=bad)
    bundled = BundledSounds(hass, cat, "local", tmp_path / "gentle_wake")

    await bundled.async_ensure()
    assert [s.file for s in bundled.available] == ["rain.mp3"]
    assert (tmp_path / "gentle_wake" / "rain.mp3").read_bytes() == good
    assert sorted(p.name for p in (tmp_path / "gentle_wake").iterdir()) == ["rain.mp3"]  # no .part left
    assert bundled.choose("alarm", None, 0.0) == (None, None)
    item, file = bundled.choose("nature", None, 0.0)
    assert file == "rain.mp3" and item["media_content_id"].endswith("/local/gentle_wake/rain.mp3")

    # The next start downloads only what is still missing.
    calls = aioclient_mock.call_count
    await bundled.async_ensure()
    assert aioclient_mock.call_count == calls + 1


async def test_download_failure_is_not_fatal(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, tmp_path):
    cat = Catalogue(BASE, (sound("rain.mp3"),))
    aioclient_mock.get(BASE + "rain.mp3", status=404)
    bundled = BundledSounds(hass, cat, "local", tmp_path / "gentle_wake")
    await bundled.async_ensure()
    assert bundled.available == []
    assert list((tmp_path / "gentle_wake").iterdir()) == []
