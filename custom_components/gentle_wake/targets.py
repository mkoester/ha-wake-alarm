"""Which entities of an area can serve as an alarm clock's player, light and presence gate. Pure."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# Values of homeassistant.components.media_player.MediaPlayerEntityFeature, repeated so
# this module stays importable without Home Assistant.
VOLUME_SET = 4
PLAY_MEDIA = 512

# A light needs a dimmable colour mode; these two cannot dim.
_NOT_DIMMABLE = frozenset({"onoff", "unknown"})

# Binary sensors suggested as a presence gate. Any binary_sensor, person or device_tracker can be
# picked when showing every area.
PRESENCE_CLASSES = frozenset({"occupancy", "presence", "motion"})
PRESENCE_DOMAINS = ("binary_sensor", "person", "device_tracker")
# States that mean someone is there.
PRESENT_STATES = frozenset({"on", "home"})


@dataclass(frozen=True)
class Candidate:
    entity_id: str
    area_id: str | None  # the entity's own area, else its device's
    supported_features: int = 0
    color_modes: frozenset[str] = frozenset()
    device_class: str | None = None


def is_player(c: Candidate) -> bool:
    needed = PLAY_MEDIA | VOLUME_SET
    return c.entity_id.startswith("media_player.") and c.supported_features & needed == needed


def is_dimmable_light(c: Candidate) -> bool:
    return c.entity_id.startswith("light.") and bool(c.color_modes - _NOT_DIMMABLE)


def is_presence_sensor(c: Candidate) -> bool:
    return c.entity_id.startswith("binary_sensor.") and c.device_class in PRESENCE_CLASSES


@dataclass(frozen=True)
class Suggestions:
    players: list[str]
    lights: list[str]
    presence: list[str]


def suggest(candidates: Iterable[Candidate], area_id: str) -> Suggestions:
    """Players, dimmable lights and presence sensors in `area_id`, each sorted by entity id."""
    here = [c for c in candidates if c.area_id == area_id]
    return Suggestions(
        players=sorted(c.entity_id for c in here if is_player(c)),
        lights=sorted(c.entity_id for c in here if is_dimmable_light(c)),
        presence=sorted(c.entity_id for c in here if is_presence_sensor(c)),
    )


def is_present(state: str | None) -> bool:
    """Whether a presence gate lets an alarm ring. Missing, unavailable or unknown: yes.

    A missed alarm is worse than an unneeded one, so only a clear "nobody there" stops it.
    """
    if state is None or state in ("unavailable", "unknown"):
        return True
    return state in PRESENT_STATES

