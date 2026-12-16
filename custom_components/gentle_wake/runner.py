"""Runs a pure step function (`sequence.py`) against a media player and a light."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import datetime
import logging
import random
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .sequence import Command, Event, LightOff, LightOn, Play, SetLight, SetVolume, StopMedia, seek_position

_LOGGER = logging.getLogger(__name__)

# A player that is starting counts as playing, or a slow start would be restarted each tick.
_PLAYING = frozenset({"playing", "buffering"})
# Lights in these modes cannot take a colour temperature.
_NO_COLOR_TEMP = frozenset({"onoff", "brightness", "unknown"})
SUPPORT_SEEK = 2  # MediaPlayerEntityFeature.SEEK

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
        player: str | None,  # None: a light-only clock, every media command is a no-op
        light: str | None,
        media: Mapping[str, Mapping[str, Any] | None],
        step: StepFn,
        seek_needed: Mapping[str, float] | None = None,
        restore_light: bool = False,
    ) -> None:
        self.hass = hass
        self.player = player
        self.light = light
        self._media = media
        self._step = step
        # Kind → seconds the sound must last. Those sounds start at a random point on a
        # player that can seek; the file plays from the start until the player reports
        # its duration, so the seek happens one step after playback starts.
        self._seek_needed = seek_needed or {}
        # A reminder puts the light back as it was: a scene snapshot before, applied after.
        self._restore_scene = f"{DOMAIN}_{uuid4().hex[:12]}" if restore_light and light else None
        self._to_seek: str | None = None
        self._seeked: set[str] = set()
        self._event: Event | None = None
        self._wake = asyncio.Event()

    def send(self, event: Event) -> None:
        self._event = event
        self._wake.set()

    async def run(self) -> None:
        volume_before = self._attr(self.player, "volume_level")
        if self._restore_scene:
            await self._service("scene", "create", {"scene_id": self._restore_scene, "snapshot_entities": [self.light]})
        try:
            while True:
                event, self._event = self._event, None
                self._wake.clear()
                now = dt_util.now()
                cmds, next_at = self._step(now, event, self._playing(), self._light_ok())
                for cmd in cmds:
                    await self._execute(cmd)
                await self._maybe_seek()
                if next_at is None:
                    return
                if self._event is None:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self._wake.wait(), max(0.0, (next_at - dt_util.now()).total_seconds()))
        finally:
            await self._call("media_player", "media_stop", {})
            if volume_before is not None:
                await self._call("media_player", "volume_set", {"volume_level": volume_before})
            if self._restore_scene:
                await self._call("scene", "turn_on", {}, f"scene.{self._restore_scene}")
                await self._call("scene", "delete", {}, f"scene.{self._restore_scene}")

    # --- devices ---------------------------------------------------------------------

    def _attr(self, entity_id: str | None, name: str) -> Any:
        state = self.hass.states.get(entity_id) if entity_id else None
        return state.attributes.get(name) if state else None

    def _playing(self) -> bool:
        state = self.hass.states.get(self.player) if self.player else None
        return state is not None and state.state in _PLAYING

    def _light_ok(self) -> bool:
        if not self.light:
            return False
        state = self.hass.states.get(self.light)
        return state is not None and state.state not in ("unavailable", "unknown")

    async def _maybe_seek(self) -> None:
        kind = self._to_seek
        if kind is None or not self._playing():
            return
        if not (self._attr(self.player, "supported_features") or 0) & SUPPORT_SEEK:
            self._to_seek = None
            return
        if not (duration := self._attr(self.player, "media_duration")):
            return  # not known yet: try at the next step
        self._to_seek = None
        position = seek_position(float(duration), self._seek_needed[kind], random.random())
        if position > 0:
            await self._call("media_player", "media_seek", {"seek_position": position})

    async def _execute(self, cmd: Command) -> None:
        match cmd:
            case SetLight(brightness=level, kelvin=kelvin, transition=transition):
                data: dict[str, Any] = {"brightness": level, "transition": transition}
                if set(self._attr(self.light, "supported_color_modes") or ()) - _NO_COLOR_TEMP:
                    data["color_temp_kelvin"] = kelvin
                await self._call("light", "turn_on", data, self.light)
            case LightOn():
                await self._call("light", "turn_on", {}, self.light)
            case LightOff():
                await self._call("light", "turn_off", {}, self.light)
            case SetVolume(level=level):
                await self._call("media_player", "volume_set", {"volume_level": level})
            case Play(kind=kind):
                if (media := self._media.get(kind)) is None:
                    _LOGGER.debug("No %s sound configured: skipping playback", kind)
                    return
                if kind in self._seek_needed and kind not in self._seeked:
                    self._seeked.add(kind)  # only the first start; a restart after the end plays from 0
                    self._to_seek = kind
                await self._call(
                    "media_player",
                    "play_media",
                    {
                        "media_content_id": media["media_content_id"],
                        "media_content_type": media.get("media_content_type") or "music",
                    },
                )
            case StopMedia():
                self._to_seek = None
                await self._call("media_player", "media_stop", {})

    async def _call(self, domain: str, service: str, data: dict[str, Any], entity_id: str | None = None) -> None:
        """A failing device must not end the alarm: log and carry on. No target: nothing to do."""
        if (target := entity_id or self.player) is None:
            return
        await self._service(domain, service, {"entity_id": target, **data})

    async def _service(self, domain: str, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning("%s.%s with %s failed: %s", domain, service, data, err)
