"""Runs a pure step function (`sequence.py`) against a media player and a light."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import datetime
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .sequence import Command, Event, Play, SetLight, SetVolume, StopMedia

_LOGGER = logging.getLogger(__name__)

# A player that is starting counts as playing, or a slow start would be restarted each tick.
_PLAYING = frozenset({"playing", "buffering"})
# Lights in these modes cannot take a colour temperature.
_NO_COLOR_TEMP = frozenset({"onoff", "brightness", "unknown"})

type StepFn = Callable[[datetime, Event | None, bool, bool], tuple[list[Command], datetime | None]]


class Runner:
    """One run of an alarm or of sleep sounds on one clock's devices.

    `run()` steps until the step function returns no next time or an event ends it, then
    stops the sound and puts the volume back. The light is left as it is: after an alarm
    it stays on.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        player: str,
        light: str | None,
        media: Mapping[str, Mapping[str, Any] | None],
        step: StepFn,
    ) -> None:
        self.hass = hass
        self.player = player
        self.light = light
        self._media = media
        self._step = step
        self._event: Event | None = None
        self._wake = asyncio.Event()

    def send(self, event: Event) -> None:
        self._event = event
        self._wake.set()

    async def run(self) -> None:
        volume_before = self._attr(self.player, "volume_level")
        try:
            while True:
                event, self._event = self._event, None
                self._wake.clear()
                now = dt_util.now()
                cmds, next_at = self._step(now, event, self._playing(), self._light_ok())
                for cmd in cmds:
                    await self._execute(cmd)
                if next_at is None:
                    return
                if self._event is None:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self._wake.wait(), max(0.0, (next_at - dt_util.now()).total_seconds()))
        finally:
            await self._call("media_player", "media_stop", {})
            if volume_before is not None:
                await self._call("media_player", "volume_set", {"volume_level": volume_before})

    # --- devices ---------------------------------------------------------------------

    def _attr(self, entity_id: str, name: str) -> Any:
        state = self.hass.states.get(entity_id)
        return state.attributes.get(name) if state else None

    def _playing(self) -> bool:
        state = self.hass.states.get(self.player)
        return state is not None and state.state in _PLAYING

    def _light_ok(self) -> bool:
        if not self.light:
            return False
        state = self.hass.states.get(self.light)
        return state is not None and state.state not in ("unavailable", "unknown")

    async def _execute(self, cmd: Command) -> None:
        match cmd:
            case SetLight(brightness_pct=pct, kelvin=kelvin, transition=transition):
                data: dict[str, Any] = {"brightness_pct": pct, "transition": transition}
                if set(self._attr(self.light, "supported_color_modes") or ()) - _NO_COLOR_TEMP:
                    data["color_temp_kelvin"] = kelvin
                await self._call("light", "turn_on", data, self.light)
            case SetVolume(level=level):
                await self._call("media_player", "volume_set", {"volume_level": level})
            case Play(kind=kind):
                if (media := self._media.get(kind)) is None:
                    _LOGGER.debug("No %s sound configured: skipping playback", kind)
                    return
                await self._call(
                    "media_player",
                    "play_media",
                    {
                        "media_content_id": media["media_content_id"],
                        "media_content_type": media.get("media_content_type") or "music",
                    },
                )
            case StopMedia():
                await self._call("media_player", "media_stop", {})

    async def _call(self, domain: str, service: str, data: dict[str, Any], entity_id: str | None = None) -> None:
        """A failing device must not end the alarm: log and carry on."""
        try:
            await self.hass.services.async_call(
                domain, service, {"entity_id": entity_id or self.player, **data}, blocking=True
            )
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("%s.%s on %s failed: %s", domain, service, entity_id or self.player, err)
