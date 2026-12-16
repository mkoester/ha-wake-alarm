from custom_components.gentle_wake.const import SECTIONS
from custom_components.gentle_wake.form import flatten, order_errors
from custom_components.gentle_wake.targets import PLAY_MEDIA, VOLUME_SET, Candidate, suggest

FULL = PLAY_MEDIA | VOLUME_SET


def test_suggest_filters_by_area_and_capability():
    candidates = [
        Candidate("media_player.bedroom_speaker", "bedroom", FULL),
        Candidate("media_player.bedroom_tv_remote", "bedroom", VOLUME_SET),  # cannot play media
        Candidate("media_player.kitchen", "kitchen", FULL),
        Candidate("light.bedroom_uplighter", "bedroom", color_modes=frozenset({"color_temp"})),
        Candidate("light.bedroom_strip", "bedroom", color_modes=frozenset({"brightness"})),
        Candidate("light.bedroom_plug", "bedroom", color_modes=frozenset({"onoff"})),  # not dimmable
        Candidate("light.unassigned", None, color_modes=frozenset({"brightness"})),
    ]
    players, lights = suggest(candidates, "bedroom")
    assert players == ["media_player.bedroom_speaker"]
    assert lights == ["light.bedroom_strip", "light.bedroom_uplighter"]


def test_suggest_empty_area():
    assert suggest([Candidate("media_player.x", "kitchen", FULL)], "bedroom") == ([], [])


def test_flatten_lifts_sections():
    nested = {"label": "Work", "timing": {"snooze_min": 5}, "volume": {"volume_end": 0.4}, "sounds": {}}
    assert flatten(nested, SECTIONS) == {"label": "Work", "snooze_min": 5, "volume_end": 0.4}


def test_order_errors_start_above_end():
    assert order_errors({"light_start_pct": 0.4, "light_end_pct": 0.4, "volume_start": 0.1, "volume_end": 0.5}) == {}
    assert order_errors({"light_start_pct": 50, "light_end_pct": 40}) == {"base": "light_order"}
    assert order_errors({"volume_start": 0.6, "volume_end": 0.5}) == {"base": "volume_order"}
    assert order_errors({"volume_start": 0.6}) == {}  # half a pair: nothing to compare
