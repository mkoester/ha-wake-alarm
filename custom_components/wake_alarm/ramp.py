"""The fade curves of the wake-up phase. Pure: numbers in, numbers out."""

from __future__ import annotations

from datetime import datetime

KELVIN_START = 2200
KELVIN_END = 4000
KELVIN_ALARM = 5000  # the real alarm: full and cold
# Brightness follows p ** GAMMA: a linear ramp looks too bright too early.
GAMMA = 2.2


def progress(now: datetime, start: datetime, end: datetime) -> float:
    """How far `now` is from `start` to `end`, clamped to 0..1.

    A zero or negative span (lead time 0, or a start in the past) counts as
    one second, so the phase jumps to full instead of dividing by zero.
    """
    span = max((end - start).total_seconds(), 1.0)
    return min(max((now - start).total_seconds() / span, 0.0), 1.0)


def brightness_pct(p: float) -> int:
    """Light level for progress `p`; never below 1, so the light is on."""
    return max(1, round(100 * p**GAMMA))


def color_temp_kelvin(p: float) -> int:
    """Warm at the start, neutral at the alarm time."""
    return int(KELVIN_START + (KELVIN_END - KELVIN_START) * p)


def volume(p: float, start: float, end: float) -> float:
    """Media player volume for progress `p`, from `start` to `end`."""
    return round(start + (end - start) * p, 2)
