"""What the ring sequence and the sleep sounds do at a given moment. Pure.

A step takes the current state, the time, at most one user event and what the devices
report, and returns the new state, the commands to send and when to step next. The
driver (`runner.py`) owns the clock, the devices and the waiting.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from .const import (
    ALARM_DEFAULTS,
    CONF_AUTO_OFF,
    CONF_ESCALATION,
    CONF_LIGHT_LEAD,
    CONF_LIGHT_END,
    CONF_LIGHT_OFF_AT_END,
    CONF_LIGHT_START,
    CONF_MAX_SNOOZES,
    CONF_SNOOZE,
    CONF_SOUND_LEAD,
    CONF_VOLUME_ALARM,
    CONF_VOLUME_END,
    CONF_VOLUME_START,
)
from .ramp import KELVIN_ALARM, brightness, color_temp_kelvin, progress, volume

FADE_TICK = timedelta(seconds=20)  # one light/volume step
ALARM_TICK = timedelta(seconds=5)  # how soon a stopped alarm sound restarts


class Phase(StrEnum):
    FADE = "fade"  # light and sound rising, then held until the escalation
    ALARM = "alarm"
    SNOOZED = "snoozed"
    DONE = "done"


class Event(StrEnum):
    STOP = "stop"
    SNOOZE = "snooze"


# --- commands -------------------------------------------------------------------


@dataclass(frozen=True)
class SetLight:
    brightness: int  # 1..255
    kelvin: int
    transition: float


@dataclass(frozen=True)
class LightOff:
    pass


@dataclass(frozen=True)
class SetVolume:
    level: float


@dataclass(frozen=True)
class Play:
    kind: str  # "sound", "alarm" or "sleep": the driver maps it to a media item


@dataclass(frozen=True)
class StopMedia:
    pass


type Command = SetLight | LightOff | SetVolume | Play | StopMedia


# --- the alarm --------------------------------------------------------------------


@dataclass(frozen=True)
class AlarmPlan:
    ring: datetime
    light_lead: timedelta
    sound_lead: timedelta
    escalation: timedelta
    snooze: timedelta
    max_snoozes: int
    auto_off: timedelta
    volume_start: float
    volume_end: float
    volume_alarm: float
    light_start_pct: float
    light_end_pct: float
    light_off_at_end: bool

    @classmethod
    def from_settings(cls, ring: datetime, s: Mapping[str, Any]) -> AlarmPlan:
        def minutes(key: str) -> timedelta:
            return timedelta(minutes=s[key])

        return cls(
            ring=ring,
            light_lead=minutes(CONF_LIGHT_LEAD),
            sound_lead=minutes(CONF_SOUND_LEAD),
            escalation=minutes(CONF_ESCALATION),
            snooze=minutes(CONF_SNOOZE),
            max_snoozes=s[CONF_MAX_SNOOZES],
            auto_off=minutes(CONF_AUTO_OFF),
            volume_start=s[CONF_VOLUME_START],
            volume_end=s[CONF_VOLUME_END],
            volume_alarm=s[CONF_VOLUME_ALARM],
            light_start_pct=s.get(CONF_LIGHT_START, ALARM_DEFAULTS[CONF_LIGHT_START]),
            light_end_pct=s.get(CONF_LIGHT_END, ALARM_DEFAULTS[CONF_LIGHT_END]),
            light_off_at_end=s.get(CONF_LIGHT_OFF_AT_END, ALARM_DEFAULTS[CONF_LIGHT_OFF_AT_END]),
        )

    @property
    def light_from(self) -> datetime:
        return self.ring - self.light_lead

    @property
    def sound_from(self) -> datetime:
        return self.ring - self.sound_lead

    @property
    def escalate_at(self) -> datetime:
        return self.ring + self.escalation


def start_time(
    ring: datetime, light_lead_min: int, sound_lead_min: int, has_light: bool, has_player: bool = True
) -> datetime:
    """When the sequence starts: the longer lead, counting only what the clock has."""
    lead = max(sound_lead_min if has_player else 0, light_lead_min if has_light else 0)
    return ring - timedelta(minutes=lead)


@dataclass(frozen=True)
class AlarmState:
    phase: Phase = Phase.FADE
    snoozes: int = 0
    until: datetime | None = None  # ALARM: auto-off; SNOOZED: when it rings again


type Step = tuple[AlarmState, list[Command], datetime | None]


def alarm_step(
    plan: AlarmPlan, state: AlarmState, now: datetime, event: Event | None, playing: bool, light_ok: bool
) -> Step:
    """Advance the alarm. The returned time is None once it is done."""
    if state.phase is Phase.DONE:
        return state, [], None
    if event is Event.STOP:
        return _done(plan, state, light_ok)
    if event is Event.SNOOZE and state.phase is not Phase.SNOOZED:
        if state.snoozes < plan.max_snoozes:
            until = now + plan.snooze
            return AlarmState(Phase.SNOOZED, state.snoozes + 1, until), [StopMedia()], until
        # Snoozed out: the event changes nothing, the phase carries on below.
    match state.phase:
        case Phase.FADE:
            if now >= plan.escalate_at:
                return _ring(plan, state, now, light_ok)
            return state, _fade(plan, now, playing, light_ok), _next_fade_step(plan, now)
        case Phase.ALARM:
            assert state.until is not None
            if now >= state.until:
                return _done(plan, state, light_ok)
            return state, [] if playing else [Play("alarm")], min(now + ALARM_TICK, state.until)
        case Phase.SNOOZED:
            assert state.until is not None
            if now >= state.until:
                return _ring(plan, state, now, light_ok)
            return state, [], state.until
        case Phase.DONE:  # handled above; named so a new phase cannot fall through here
            return state, [], None


def _fade(plan: AlarmPlan, now: datetime, playing: bool, light_ok: bool) -> list[Command]:
    cmds: list[Command] = []
    if light_ok and now >= plan.light_from:
        p = progress(now, plan.light_from, plan.ring)
        cmds.append(SetLight(brightness(p, plan.light_start_pct, plan.light_end_pct), color_temp_kelvin(p), FADE_TICK.total_seconds()))
    if now >= plan.sound_from:
        q = progress(now, plan.sound_from, plan.ring)
        cmds.append(SetVolume(volume(q, plan.volume_start, plan.volume_end)))
        if not playing:
            cmds.append(Play("sound"))
    return cmds


def _next_fade_step(plan: AlarmPlan, now: datetime) -> datetime:
    """The next tick, or earlier if the light, the sound or the escalation starts before it."""
    marks = [t for t in (plan.light_from, plan.sound_from, plan.escalate_at) if t > now]
    return min([now + FADE_TICK, *marks])


def _done(plan: AlarmPlan, state: AlarmState, light_ok: bool) -> Step:
    """The end: by stop or auto-off. The light stays on unless the alarm says otherwise."""
    cmds: list[Command] = [StopMedia()]
    if plan.light_off_at_end and light_ok:
        cmds.append(LightOff())
    return AlarmState(Phase.DONE, state.snoozes), cmds, None


def _ring(plan: AlarmPlan, state: AlarmState, now: datetime, light_ok: bool) -> Step:
    cmds: list[Command] = [StopMedia()]
    if light_ok:
        cmds.append(SetLight(255, KELVIN_ALARM, 0))
    cmds += [SetVolume(plan.volume_alarm), Play("alarm")]
    return AlarmState(Phase.ALARM, state.snoozes, now + plan.auto_off), cmds, now + ALARM_TICK


# --- sleep sounds -----------------------------------------------------------------


@dataclass(frozen=True)
class SleepPlan:
    start: datetime
    duration: timedelta
    volume_start: float
    volume_end: float


def sleep_step(plan: SleepPlan, now: datetime, event: Event | None, playing: bool) -> tuple[list[Command], datetime | None]:
    """Fade the sound from start to end volume over the duration, then stop."""
    end = plan.start + plan.duration
    if event is Event.STOP or now >= end:
        return [StopMedia()], None
    cmds: list[Command] = [SetVolume(volume(progress(now, plan.start, end), plan.volume_start, plan.volume_end))]
    if not playing:
        cmds.append(Play("sleep"))
    return cmds, min(now + FADE_TICK, end)


# --- random start ------------------------------------------------------------------


def seek_position(duration_s: float, needed_s: float, fraction: float) -> float:
    """Where to start a sound so that it lasts `needed_s` without restarting.

    `fraction` in [0, 1) picks the point (the caller passes a random number). A file not
    longer than what is needed starts at the beginning.
    """
    return round(max(0.0, duration_s - needed_s) * fraction, 1)
