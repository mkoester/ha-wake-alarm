from datetime import datetime, timedelta

import pytest

from custom_components.gentle_wake.ramp import brightness, color_temp_kelvin, progress, volume

T0 = datetime(2026, 12, 15, 6, 30)
T1 = T0 + timedelta(minutes=30)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (T0 - timedelta(minutes=5), 0.0),
        (T0, 0.0),
        (T0 + timedelta(minutes=15), 0.5),
        (T1, 1.0),
        (T1 + timedelta(minutes=5), 1.0),
    ],
)
def test_progress(now, expected):
    assert progress(now, T0, T1) == expected


def test_progress_zero_span_is_full_at_once():
    assert progress(T0 + timedelta(seconds=1), T0, T0) == 1.0


def test_brightness_curve():
    assert brightness(0.0, 0.4) == 1  # the lowest step: on, not off
    assert brightness(1.0, 0.4) == 255
    assert brightness(0.5, 0.0) == 55  # 255 * 0.5 ** 2.2 = 55.5: dimmer than linear


def test_brightness_starts_at_the_setting():
    assert brightness(0.0, 0.0) == 1  # never off, even from 0 %
    assert brightness(0.0, 2.0) == 5  # 255 * 0.02 = 5.1
    assert brightness(0.5, 2.0) == 59  # the curve runs from the start level, not from 0
    assert brightness(1.0, 0.4, 60) == 153  # and ends at the end level: 255 * 0.6


def test_kelvin_and_volume_ends():
    assert (color_temp_kelvin(0.0), color_temp_kelvin(1.0)) == (2200, 4000)
    assert volume(0.0, 0.05, 0.5) == 0.05
    assert volume(1.0, 0.05, 0.5) == 0.5
    assert volume(0.5, 0.1, 0.5) == 0.3
