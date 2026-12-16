from custom_components.gentle_wake.const import SECTIONS
from custom_components.gentle_wake.form import flatten, order_errors
from custom_components.gentle_wake.targets import PLAY_MEDIA, VOLUME_SET, Candidate, Suggestions, is_present, suggest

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
        Candidate("binary_sensor.bed", "bedroom", device_class="occupancy"),
        Candidate("binary_sensor.bedroom_motion", "bedroom", device_class="motion"),
        Candidate("binary_sensor.bedroom_window", "bedroom", device_class="window"),  # not presence
        Candidate("binary_sensor.hall_presence", "hall", device_class="presence"),
    ]
    found = suggest(candidates, "bedroom")
    assert found.players == ["media_player.bedroom_speaker"]
    assert found.lights == ["light.bedroom_strip", "light.bedroom_uplighter"]
    assert found.presence == ["binary_sensor.bed", "binary_sensor.bedroom_motion"]


def test_suggest_empty_area():
    assert suggest([Candidate("media_player.x", "kitchen", FULL)], "bedroom") == Suggestions([], [], [])


def test_presence_gate_fails_open():
    assert is_present("on") and is_present("home")
    assert not is_present("off") and not is_present("not_home")
    # No answer from the sensor: ring rather than miss the alarm.
    assert is_present(None) and is_present("unavailable") and is_present("unknown")


def test_flatten_lifts_sections():
    nested = {"label": "Work", "timing": {"snooze_min": 5}, "volume": {"volume_end": 0.4}, "sounds": {}}
    assert flatten(nested, SECTIONS) == {"label": "Work", "snooze_min": 5, "volume_end": 0.4}


def test_order_errors_start_above_end():
    assert order_errors({"light_start_pct": 0.4, "light_end_pct": 0.4, "volume_start": 0.1, "volume_end": 0.5}) == {}
    assert order_errors({"light_start_pct": 50, "light_end_pct": 40}) == {"base": "light_order"}
    assert order_errors({"volume_start": 0.6, "volume_end": 0.5}) == {"base": "volume_order"}
    assert order_errors({"volume_start": 0.6}) == {}  # half a pair: nothing to compare
