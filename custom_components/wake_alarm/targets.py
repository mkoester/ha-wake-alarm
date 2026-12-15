"""Which entities of an area can serve as an alarm clock's player and light. Pure."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# Values of homeassistant.components.media_player.MediaPlayerEntityFeature, repeated so
# this module stays importable without Home Assistant.
VOLUME_SET = 4
PLAY_MEDIA = 512

# A light needs a dimmable colour mode; these two cannot dim.
_NOT_DIMMABLE = frozenset({"onoff", "unknown"})


@dataclass(frozen=True)
class Candidate:
    entity_id: str
    area_id: str | None  # the entity's own area, else its device's
    supported_features: int = 0
    color_modes: frozenset[str] = frozenset()


def is_player(c: Candidate) -> bool:
    needed = PLAY_MEDIA | VOLUME_SET
    return c.entity_id.startswith("media_player.") and c.supported_features & needed == needed


def is_dimmable_light(c: Candidate) -> bool:
    return c.entity_id.startswith("light.") and bool(c.color_modes - _NOT_DIMMABLE)


def suggest(candidates: Iterable[Candidate], area_id: str) -> tuple[list[str], list[str]]:
    """Players and dimmable lights in `area_id`, sorted by entity id."""
    here = [c for c in candidates if c.area_id == area_id]
    players = sorted(c.entity_id for c in here if is_player(c))
    lights = sorted(c.entity_id for c in here if is_dimmable_light(c))
    return players, lights

