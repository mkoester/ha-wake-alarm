from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.gentle_wake.const import ALARM_DEFAULTS
from custom_components.gentle_wake.sequence import (
    AlarmPlan,
    AlarmState,
    Event,
    Phase,
    Play,
    LightOff,
    LightOn,
    SetLight,
    SetVolume,
    SleepPlan,
    StopMedia,
    alarm_step,
    leads,
    sleep_step,
    start_time,
)

TZ = ZoneInfo("Europe/Berlin")
RING = datetime(2026, 12, 15, 7, 0, tzinfo=TZ)
PLAN = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "max_snoozes": 1})  # leads 30/10, escalation 10, snooze 9, auto-off 30


def at(h, m, s=0):
    return datetime(2026, 12, 15, h, m, s, tzinfo=TZ)


def kinds(cmds):
    return [type(c).__name__ for c in cmds]


def test_start_time_counts_the_light_only_if_there_is_one():
    assert start_time(RING, 30, 10, has_light=True) == at(6, 30)
    assert start_time(RING, 30, 10, has_light=False) == at(6, 50)
    # A light-only clock: the sound lead does not count.
    assert start_time(RING, 10, 30, has_light=True, has_player=False) == at(6, 50)


def test_light_start_setting_and_its_default_for_older_alarms():
    brighter = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "light_start_pct": 2.0})
    _, cmds, _ = alarm_step(brighter, AlarmState(), at(6, 30), None, playing=False, light_ok=True)
    assert cmds == [SetLight(5, 2200, 20.0)]
    older = AlarmPlan.from_settings(RING, {k: v for k, v in ALARM_DEFAULTS.items() if k not in ("light_start_pct", "light_end_pct", "light_off_at_end")})
    assert (older.light_start_pct, older.light_end_pct, older.light_off_at_end) == (0.4, 100, False)


def test_full_run_fade_alarm_snooze_auto_off():
    s = AlarmState()

    # 06:30: light only, warm and at its lowest step; the next step comes after one tick.
    s, cmds, nxt = alarm_step(PLAN, s, at(6, 30), None, playing=False, light_ok=True)
    assert cmds == [SetLight(1, 2200, 20.0)]
    assert nxt == at(6, 30, 20)

    # 06:49:50: the next step is pulled forward to the sound start.
    _, _, nxt = alarm_step(PLAN, s, at(6, 49, 50), None, playing=False, light_ok=True)
    assert nxt == at(6, 50)

    # 06:50: the sound joins at the start volume and is started.
    s, cmds, _ = alarm_step(PLAN, s, at(6, 50), None, playing=False, light_ok=True)
    assert kinds(cmds) == ["SetLight", "SetVolume", "Play"]
    assert cmds[1:] == [SetVolume(0.05), Play("sound")]

    # Already playing: no restart.
    _, cmds, _ = alarm_step(PLAN, s, at(6, 55), None, playing=True, light_ok=True)
    assert Play("sound") not in cmds

    # 07:05: held at full between the alarm time and the escalation.
    s, cmds, _ = alarm_step(PLAN, s, at(7, 5), None, playing=True, light_ok=True)
    assert cmds == [SetLight(255, 4000, 20.0), SetVolume(0.5)]

    # 07:10: escalation. The nature sound stops, the alarm rings loud with a cold light.
    s, cmds, _ = alarm_step(PLAN, s, at(7, 10), None, playing=True, light_ok=True)
    assert s.phase is Phase.ALARM
    assert cmds == [StopMedia(), SetLight(255, 5000, 0), SetVolume(0.7), Play("alarm")]

    # Snooze: silence for 9 minutes.
    s, cmds, nxt = alarm_step(PLAN, s, at(7, 11), Event.SNOOZE, playing=True, light_ok=True)
    assert (s.phase, s.snoozes, cmds, nxt) == (Phase.SNOOZED, 1, [StopMedia()], at(7, 20))

    # 07:20: rings again; a second snooze is over the limit of one and changes nothing.
    s, cmds, _ = alarm_step(PLAN, s, at(7, 20), None, playing=False, light_ok=True)
    assert s.phase is Phase.ALARM and Play("alarm") in cmds
    s2, cmds, _ = alarm_step(PLAN, s, at(7, 21), Event.SNOOZE, playing=True, light_ok=True)
    assert s2 == s and cmds == []

    # The alarm restarts its sound if it ended, and stops by itself after auto-off (30 min).
    _, cmds, _ = alarm_step(PLAN, s, at(7, 30), None, playing=False, light_ok=True)
    assert cmds == [Play("alarm")]
    s, cmds, nxt = alarm_step(PLAN, s, at(7, 50), None, playing=True, light_ok=True)
    assert (s.phase, cmds, nxt) == (Phase.DONE, [StopMedia()], None)


def test_light_end_level_holds_and_the_alarm_still_goes_full():
    dimmer = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "light_end_pct": 60})
    _, cmds, _ = alarm_step(dimmer, AlarmState(), at(7, 5), None, playing=True, light_ok=True)
    assert cmds[0] == SetLight(153, 4000, 20.0)  # 255 * 0.6
    _, cmds, _ = alarm_step(dimmer, AlarmState(), at(7, 10), None, playing=True, light_ok=True)
    assert SetLight(255, 5000, 0) in cmds


def test_light_off_at_end_on_stop_and_auto_off_but_only_with_a_light():
    off = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "light_off_at_end": True})
    _, cmds, _ = alarm_step(off, AlarmState(), at(6, 40), Event.STOP, playing=True, light_ok=True)
    assert cmds == [StopMedia(), LightOff()]
    _, cmds, _ = alarm_step(off, AlarmState(Phase.ALARM, 0, at(7, 40)), at(7, 40), None, playing=True, light_ok=True)
    assert cmds == [StopMedia(), LightOff()]
    _, cmds, _ = alarm_step(off, AlarmState(), at(6, 40), Event.STOP, playing=True, light_ok=False)
    assert cmds == [StopMedia()]


def test_stop_ends_any_phase():
    for state in (AlarmState(), AlarmState(Phase.ALARM, 0, at(7, 40)), AlarmState(Phase.SNOOZED, 1, at(7, 20))):
        s, cmds, nxt = alarm_step(PLAN, state, at(7, 12), Event.STOP, playing=True, light_ok=True)
        assert (s.phase, cmds, nxt) == (Phase.DONE, [StopMedia()], None)


def test_snooze_during_the_fade_postpones_into_the_alarm():
    s, cmds, nxt = alarm_step(PLAN, AlarmState(), at(6, 55), Event.SNOOZE, playing=True, light_ok=True)
    assert (s.phase, nxt) == (Phase.SNOOZED, at(7, 4))
    s, _, _ = alarm_step(PLAN, s, at(7, 4), None, playing=False, light_ok=True)
    assert s.phase is Phase.ALARM


def test_without_light_it_runs_sound_only():
    _, cmds, _ = alarm_step(PLAN, AlarmState(), at(6, 55), None, playing=False, light_ok=False)
    assert not any(isinstance(c, SetLight) for c in cmds)
    _, cmds, _ = alarm_step(PLAN, AlarmState(), at(7, 10), None, playing=False, light_ok=False)
    assert cmds == [StopMedia(), SetVolume(0.7), Play("alarm")]


def test_sleep_sounds_fade_out_and_stop():
    plan = SleepPlan(at(22, 0), timedelta(minutes=30), 0.35, 0.05)
    assert sleep_step(plan, at(22, 0), None, playing=False) == ([SetVolume(0.35), Play("sleep")], at(22, 0, 20))
    assert sleep_step(plan, at(22, 15), None, playing=True)[0] == [SetVolume(0.2)]
    assert sleep_step(plan, at(22, 30), None, playing=True) == ([StopMedia()], None)
    assert sleep_step(plan, at(22, 10), Event.STOP, playing=True) == ([StopMedia()], None)


def test_seek_position():
    from custom_components.gentle_wake.sequence import seek_position

    assert seek_position(3600, 1200, 0.5) == 1200.0  # anywhere in the first 40 of 60 min
    assert seek_position(3600, 1200, 0.0) == 0.0
    assert seek_position(600, 1200, 0.9) == 0.0  # shorter than needed: from the start


REMINDER = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "mode": "reminder", "blink_s": 10, "max_snoozes": 1})


def test_reminder_has_no_lead_and_rings_at_its_time():
    assert leads({**ALARM_DEFAULTS, "mode": "reminder"}) == (0, 0)
    assert leads(ALARM_DEFAULTS) == (30, 10)
    assert start_time(RING, *leads({**ALARM_DEFAULTS, "mode": "reminder"}), has_light=True) == RING
    s, cmds, nxt = alarm_step(REMINDER, AlarmState(), at(7, 0), None, playing=False, light_ok=True)
    assert s.phase is Phase.ALARM
    assert cmds == [StopMedia(), SetLight(255, 5000, 0), SetVolume(0.7), Play("alarm")]
    assert nxt == at(7, 0, 5)  # the sound check comes before the first blink


def test_blink_toggles_the_light_while_ringing():
    s, _, _ = alarm_step(REMINDER, AlarmState(), at(7, 0), None, playing=False, light_ok=True)
    s, cmds, nxt = alarm_step(REMINDER, s, at(7, 0, 5), None, playing=True, light_ok=True)
    assert cmds == [] and nxt == at(7, 0, 10)  # next: the blink
    s, cmds, _ = alarm_step(REMINDER, s, at(7, 0, 10), None, playing=True, light_ok=True)
    assert cmds == [LightOff()] and not s.light_on
    s, cmds, _ = alarm_step(REMINDER, s, at(7, 0, 20), None, playing=True, light_ok=True)
    assert cmds == [LightOn()] and s.light_on
    # A reminder's light is restored by the runner: no light command at the end.
    _, cmds, _ = alarm_step(REMINDER, s, at(7, 0, 21), Event.STOP, playing=True, light_ok=True)
    assert cmds == [StopMedia()]


def test_wake_alarm_stopped_between_blinks_leaves_the_light_on():
    plan = AlarmPlan.from_settings(RING, {**ALARM_DEFAULTS, "blink_s": 5})
    dark = AlarmState(Phase.ALARM, 0, at(7, 40), at(7, 11), light_on=False)
    _, cmds, _ = alarm_step(plan, dark, at(7, 10, 30), Event.STOP, playing=True, light_ok=True)
    assert cmds == [StopMedia(), LightOn()]


def test_a_light_that_cannot_dim_switches_on_at_the_alarm_time():
    plan = AlarmPlan.from_settings(RING, ALARM_DEFAULTS, dimmable=False)
    _, cmds, _ = alarm_step(plan, AlarmState(), at(6, 40), None, playing=False, light_ok=True)
    assert not any(isinstance(c, (SetLight, LightOn)) for c in cmds)  # no fade
    _, cmds, _ = alarm_step(plan, AlarmState(), at(7, 1), None, playing=True, light_ok=True)
    assert cmds[0] == LightOn()
    _, cmds, _ = alarm_step(plan, AlarmState(), at(7, 10), None, playing=True, light_ok=True)
    assert LightOn() in cmds and not any(isinstance(c, SetLight) for c in cmds)
