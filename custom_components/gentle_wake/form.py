"""Forms with sections store flat data. Pure."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import CONF_LIGHT_END, CONF_LIGHT_START, CONF_VOLUME_END, CONF_VOLUME_START

# (start, end, error): a fade's start may not be above its end.
_ORDER = ((CONF_LIGHT_START, CONF_LIGHT_END, "light_order"), (CONF_VOLUME_START, CONF_VOLUME_END, "volume_order"))


def flatten(nested: dict, sections: dict[str, tuple[str, ...]]) -> dict:
    """A submitted form with sections → flat data, as stored."""
    out = {k: v for k, v in nested.items() if k not in sections}
    for name in sections:
        out.update(nested.get(name, {}))
    return out


def order_errors(data: Mapping[str, Any]) -> dict[str, str]:
    """A form error if a fade would start above its end; the first one found."""
    for start, end, error in _ORDER:
        if start in data and end in data and data[start] > data[end]:
            return {"base": error}
    return {}
