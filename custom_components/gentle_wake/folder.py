"""A clock's sound folder: its files as choices, and what a stored sound value plays.

A stored sound is one of three things (docs/design.md § Sound folder): a media selector value (a dict,
kept as is), a media-source id (a str, from the folder list) or RANDOM. Only `async_folder_sounds`
touches Home Assistant; the rest is pure.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

RANDOM = "random"


def media_key(media_dirs: dict[str, str]) -> str | None:
    """Which media directory holds our folders: "local" (Home Assistant OS), else the first one."""
    return "local" if "local" in media_dirs else next(iter(media_dirs), None)


def folder_id(media_key: str, path: str) -> str:
    """A folder path in the media directory ("wecker/natur") → its media-source id."""
    return f"media-source://media_source/{media_key}/{path.strip().strip('/')}"


async def async_folder_sounds(hass: HomeAssistant, media_key: str, path: str) -> list[tuple[str, str]]:
    """The playable files in the folder as (media-source id, title), sorted by title.

    Raises if the folder cannot be browsed (missing, not a folder, media_source not loaded).
    """
    from homeassistant.components import media_source  # noqa: PLC0415

    node = await media_source.async_browse_media(hass, folder_id(media_key, path))
    files = [(c.media_content_id, c.title) for c in node.children or [] if c.can_play and not c.can_expand]
    return sorted(files, key=lambda f: f[1].casefold())


def pick_other(ids: list[str], last: str | None, fraction: float) -> str | None:
    """One of `ids`, chosen by `fraction` in [0, 1), never `last` if there is another."""
    fresh = [i for i in ids if i != last] or ids
    return fresh[int(fraction * len(fresh))] if fresh else None


def media_item(value: Any, folder: list[tuple[str, str]], last: str | None, fraction: float) -> dict[str, Any] | None:
    """What a stored sound plays: a media item for play_media, or None (nothing chosen, empty folder)."""
    if isinstance(value, dict):
        return value
    if value == RANDOM:
        value = pick_other([i for i, _ in folder], last, fraction)
    if not value:
        return None
    return {"media_content_id": value, "media_content_type": "music"}
