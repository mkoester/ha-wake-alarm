"""Forms with sections store flat data. Pure."""

from __future__ import annotations


def flatten(nested: dict, sections: dict[str, tuple[str, ...]]) -> dict:
    """A submitted form with sections → flat data, as stored."""
    out = {k: v for k, v in nested.items() if k not in sections}
    for name in sections:
        out.update(nested.get(name, {}))
    return out
