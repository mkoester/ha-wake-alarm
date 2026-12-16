"""One alarm clock: when its alarms ring, the timer that starts them, and what is running.

Each alarm has one *pending* occurrence: its next ring time that has not been handled.
An occurrence is handled when its sequence starts (ring - lead): it is either used up by
a skip or rung. Remembering the handled ring time matters because the ring time itself is
still ahead during the lead, so "the next occurrence from now" would find it again.
"""

from __future__ import annotations

from collections.abc import Callable, Container, Mapping
from datetime import date, datetime, time, timedelta
import logging
import random
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ALL_DAY_ONLY,
    CONF_ALARM_SOUND,
    CONF_AUTO_OFF,
    CONF_COUNTRY,
    CONF_ENABLED,
    CONF_ESCALATION,
    CONF_FREE_DAYS_CALENDAR,
    CONF_LABEL,
    CONF_LIGHT,
    CONF_PLAYER,
    CONF_PRESENCE,
    CONF_SKIP_HOLIDAYS,
    CONF_SLEEP_DURATION,
    CONF_SLEEP_SOUND,
    CONF_SLEEP_VOLUME_END,
    CONF_SLEEP_VOLUME_START,
    CONF_SOUND,
    CONF_SOUND_FOLDER,
    CONF_SUBDIVISION,
    CONF_TIME,
    CONF_WEEKDAYS,
    DOMAIN,
    SLEEP_DEFAULTS,
    SUBENTRY_ALARM,
    WEEKDAYS,
)
from .folder import RANDOM, async_folder_sounds, media_item, media_key
from .runner import Runner
from .schedule import DaysOff, SEARCH_DAYS, calendar_list, days_of_events, next_occurrence
from .sounds import ALARM, NATURE
from .sequence import AlarmPlan, AlarmState, Event, Phase, SleepPlan, alarm_step, leads, sleep_step, start_time
from .targets import is_present

if TYPE_CHECKING:
    from . import GentleWakeConfigEntry

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
SKIP_COUNTS = "skip_counts"
LAST_SOUND = "last_nature_sound"


def weekday_set(names: list[str]) -> frozenset[int]:
    return frozenset(WEEKDAYS.index(n) for n in names)


def _holiday_calendar(country: str, subdivision: str | None, year: int) -> Container[date]:
    """Blocking: imports the country's holiday data. Run in the executor."""
    import holidays  # noqa: PLC0415 - heavy, only needed with a country set

    return holidays.country_holidays(country, subdiv=subdivision, years=range(year, year + 2))


class AlarmRun:
    """The state of one ringing alarm, stepped by its Runner."""

    def __init__(self, alarm_id: str, plan: AlarmPlan, on_change: CALLBACK_TYPE) -> None:
        self.alarm_id = alarm_id
        self.plan = plan
        self.state = AlarmState()
        self._on_change = on_change

    def step(self, now: datetime, event: Event | None, playing: bool, light_ok: bool):
        before = self.state
        self.state, cmds, next_at = alarm_step(self.plan, self.state, now, event, playing, light_ok)
        if self.state != before:  # phase or snooze count: the ringing entity shows both
            self._on_change()
        return cmds, next_at


class ClockCoordinator:
    def __init__(
        self,
        hass: HomeAssistant,
        entry: GentleWakeConfigEntry,
        store: Store[dict[str, Any]],
        state: dict[str, Any],
        holidays: Container[date],
    ) -> None:
        self.hass = hass
        self.entry = entry
        self._store = store
        self._state = state
        self._holidays = holidays
        self._clock_data = dict(entry.data)
        self._folder_path = entry.options.get(CONF_SOUND_FOLDER)
        self._calendars = calendar_list(entry.options.get(CONF_FREE_DAYS_CALENDAR))
        self._all_day_only = entry.options.get(CONF_ALL_DAY_ONLY, True)
        self._free_days: frozenset[date] = frozenset()  # from the free-days calendar
        self._unsub_calendar: list[CALLBACK_TYPE] = []
        self.folder_sounds: list[tuple[str, str]] = []  # (media-source id, title) of the sound folder
        self._alarm_ids = self._current_alarm_ids()
        self._listeners: list[CALLBACK_TYPE] = []
        self._pending: dict[str, tuple[datetime, datetime]] = {}  # alarm → (ring, start)
        self._handled: dict[str, datetime] = {}  # alarm → ring time already started or skipped
        self._unsub_timer: CALLBACK_TYPE | None = None
        self.clock_device_id: str | None = None
        self.alarm_run: AlarmRun | None = None
        self._alarm_runner: Runner | None = None
        self._sleep_runner: Runner | None = None

    @classmethod
    async def create(cls, hass: HomeAssistant, entry: GentleWakeConfigEntry) -> ClockCoordinator:
        store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        state = await store.async_load() or {SKIP_COUNTS: {}}
        return cls(hass, entry, store, state, await cls._load_holidays(hass, entry))

    @staticmethod
    async def _load_holidays(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> Container[date]:
        if not (country := entry.data.get(CONF_COUNTRY)):
            return frozenset()
        return await hass.async_add_executor_job(
            _holiday_calendar, country, entry.data.get(CONF_SUBDIVISION), dt_util.now().year
        )

    @staticmethod
    async def remove_store(hass: HomeAssistant, entry: GentleWakeConfigEntry) -> None:
        await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()

    # --- reading -------------------------------------------------------------

    def _current_alarm_ids(self) -> frozenset[str]:
        return frozenset(
            sid for sid, sub in self.entry.subentries.items() if sub.subentry_type == SUBENTRY_ALARM
        )

    @property
    def alarm_ids(self) -> frozenset[str]:
        return self._alarm_ids

    def needs_reload(self) -> bool:
        return (
            self._current_alarm_ids() != self._alarm_ids
            or dict(self.entry.data) != self._clock_data
            or self.entry.options.get(CONF_SOUND_FOLDER) != self._folder_path  # re-read the folder
            or calendar_list(self.entry.options.get(CONF_FREE_DAYS_CALENDAR)) != self._calendars
            or self.entry.options.get(CONF_ALL_DAY_ONLY, True) != self._all_day_only
        )

    async def async_load_free_days(self) -> None:
        """Read the free-days calendars for the scheduler's horizon. Unreadable: keep the last days."""
        if not self._calendars:
            return
        start = dt_util.start_of_local_day()
        try:
            response = await self.hass.services.async_call(
                "calendar",
                "get_events",
                {
                    "entity_id": self._calendars,
                    "start_date_time": start.isoformat(),
                    "end_date_time": (start + timedelta(days=SEARCH_DAYS)).isoformat(),
                },
                blocking=True,
                return_response=True,
            )
            events = [e for cal in self._calendars for e in (response or {}).get(cal, {}).get("events", [])]
            all_day_only = self.entry.options.get(CONF_ALL_DAY_ONLY, True)
            self._free_days = days_of_events(events, dt_util.get_default_time_zone(), all_day_only)
        except (HomeAssistantError, KeyError, ValueError) as err:
            _LOGGER.warning("Free-days calendars %s cannot be read: %s", self._calendars, err)

    async def _async_reread_free_days(self, *_: Any) -> None:
        await self.async_load_free_days()
        self.refresh()

    async def async_load_folder(self) -> None:
        """Read the sound folder's files; a folder that cannot be read leaves the list empty."""
        if not self._folder_path or (key := media_key(self.hass.config.media_dirs)) is None:
            return
        try:
            self.folder_sounds = await async_folder_sounds(self.hass, key, self._folder_path)
        except Exception as err:  # noqa: BLE001 - browsing raises several unrelated types
            _LOGGER.warning("Sound folder %s cannot be read: %s", self._folder_path, err)

    def _sound(self, value: Any) -> dict[str, Any] | None:
        """A stored sound → a media item; random picks from the folder, never last time's file."""
        item = media_item(value, self.folder_sounds, self._state.get(LAST_SOUND), random.random())
        if item and value == RANDOM:
            self._state[LAST_SOUND] = item["media_content_id"]
            self._save()
        return item

    def _light_dimmable(self) -> bool:
        """From the light's colour modes; unknown counts as dimmable (the old behaviour)."""
        light = self.entry.data.get(CONF_LIGHT)
        state = self.hass.states.get(light) if light else None
        modes = state.attributes.get("supported_color_modes") if state else None
        return not modes or bool(set(modes) - {"onoff", "unknown"})

    def alarm(self, alarm_id: str) -> Mapping[str, Any]:
        return self.entry.subentries[alarm_id].data

    def skip_count(self, alarm_id: str) -> int:
        return self._state[SKIP_COUNTS].get(alarm_id, 0)

    @property
    def has_light(self) -> bool:
        return bool(self.entry.data.get(CONF_LIGHT))

    def someone_present(self) -> bool:
        """The presence gate; without one, always. Unavailable counts as present (`targets.is_present`)."""
        if not (gate := self.entry.data.get(CONF_PRESENCE)):
            return True
        state = self.hass.states.get(gate)
        return is_present(state.state if state else None)

    @property
    def has_player(self) -> bool:
        return bool(self.entry.data.get(CONF_PLAYER))

    def _occurrence(self, alarm_id: str, now: datetime, skip: int) -> datetime | None:
        """The ring time `skip` occurrences after the pending one."""
        a = self.alarm(alarm_id)
        if not a.get(CONF_ENABLED, True):
            return None
        at, days = time.fromisoformat(a[CONF_TIME]), weekday_set(a[CONF_WEEKDAYS])
        holidays = (a.get(CONF_SKIP_HOLIDAYS, False), DaysOff(self._holidays, self._free_days))
        first = next_occurrence(now, at, days, *holidays)
        if first is not None and first == self._handled.get(alarm_id):
            skip += 1
        return next_occurrence(now, at, days, *holidays, skip_count=skip)

    def next_ring(self, alarm_id: str) -> datetime | None:
        """When this alarm actually rings next, after its skips."""
        return self._occurrence(alarm_id, dt_util.now(), self.skip_count(alarm_id))

    def next_clock_ring(self) -> datetime | None:
        rings = [r for aid in self._alarm_ids if (r := self.next_ring(aid)) is not None]
        return min(rings, default=None)

    @property
    def ringing(self) -> bool:
        return self._alarm_runner is not None

    @property
    def sleep_sounds_on(self) -> bool:
        return self._sleep_runner is not None

    # --- writing -------------------------------------------------------------

    @callback
    def update_alarm(self, alarm_id: str, **changes: Any) -> None:
        """Change stored alarm settings; the entry's update listener refreshes us."""
        sub = self.entry.subentries[alarm_id]
        title = changes.get(CONF_LABEL) or sub.title  # the label is also the alarm device's name
        self.hass.config_entries.async_update_subentry(self.entry, sub, data={**sub.data, **changes}, title=title)

    @callback
    def set_skip_count(self, alarm_id: str, count: int) -> None:
        self._state[SKIP_COUNTS][alarm_id] = max(0, count)
        self._save()
        self.refresh()

    def _save(self) -> None:
        self._store.async_delay_save(lambda: self._state, 1)

    # --- timer and listeners ---------------------------------------------------

    @callback
    def async_add_listener(self, update: CALLBACK_TYPE) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def start(self) -> None:
        if self._calendars:
            # Events are added without the entity changing, hence the interval as well.
            self._unsub_calendar = [
                async_track_time_interval(self.hass, self._async_reread_free_days, timedelta(minutes=30)),
                async_track_state_change_event(self.hass, self._calendars, self._async_reread_free_days),
            ]
        self.refresh()

    @callback
    def shutdown(self) -> None:
        """On unload. Running sequences are background tasks of the entry, cancelled with it."""
        self._cancel_timer()
        for unsub in self._unsub_calendar:
            unsub()
        self._unsub_calendar = []

    @callback
    def _cancel_timer(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None

    @callback
    def refresh(self) -> None:
        """Recompute the pending occurrences, re-arm the timer, update the entities."""
        self._cancel_timer()
        now = dt_util.now()
        self._pending = {}
        for aid in self._alarm_ids:
            if (ring := self._occurrence(aid, now, 0)) is not None:
                a = self.alarm(aid)
                self._pending[aid] = (ring, start_time(ring, *leads(a), self.has_light, self.has_player))
        midnight = dt_util.start_of_local_day(now + timedelta(days=1))
        # A start already in the past (an alarm set inside its lead time) fires at once.
        fire_at = min([*(start for _, start in self._pending.values()), midnight])
        self._unsub_timer = async_track_point_in_time(self.hass, self._async_timer, fire_at)
        self._notify()

    async def _async_timer(self, scheduled: datetime) -> None:
        # `scheduled` is when the timer was meant to fire, not now: a late timer (after
        # downtime, or one armed for midnight) must still handle every start it slept through.
        self._unsub_timer = None
        now = dt_util.now()
        if now.year + 1 not in getattr(self._holidays, "years", {now.year + 1}):
            self._holidays = await self._load_holidays(self.hass, self.entry)
        await self.async_load_free_days()  # before deciding: a day off may have been added since
        for aid, (ring, start) in sorted(self._pending.items(), key=lambda kv: kv[1][0]):
            if start <= now:
                self._handled[aid] = ring
                self._occurrence_due(aid, ring, now)
        self.refresh()

    @callback
    def _occurrence_due(self, alarm_id: str, ring: datetime, now: datetime) -> None:
        if skips := self.skip_count(alarm_id):
            _LOGGER.debug("Alarm %s: occurrence at %s skipped, %d left", alarm_id, ring, skips - 1)
            self._state[SKIP_COUNTS][alarm_id] = skips - 1
            self._save()
            return
        a = self.alarm(alarm_id)
        if now >= ring + timedelta(minutes=a[CONF_ESCALATION] + a[CONF_AUTO_OFF]):
            # Only a timer that fired hours late gets here: the whole run would be over.
            _LOGGER.info("Alarm %s: occurrence at %s is long past, not ringing", alarm_id, ring)
            return
        if not a[CONF_WEEKDAYS]:
            self.update_alarm(alarm_id, **{CONF_ENABLED: False})  # a one-off alarm is used up
        if not self.someone_present():
            _LOGGER.info("Alarm %s: occurrence at %s not rung, %s says nobody is there",
                         alarm_id, ring, self.entry.data[CONF_PRESENCE])
            return
        self.start_alarm(alarm_id, ring)

    # --- running -----------------------------------------------------------------

    @callback
    def start_alarm(self, alarm_id: str, ring: datetime) -> None:
        if self._alarm_runner is not None:
            _LOGGER.warning("Alarm %s not started: another alarm of this clock is ringing", alarm_id)
            return
        self.stop_sleep_sounds()
        a = self.alarm(alarm_id)
        self.alarm_run = AlarmRun(alarm_id, AlarmPlan.from_settings(ring, a, self._light_dimmable()), self._notify)
        sound = self._sound(a.get(CONF_SOUND)) or self._bundled(NATURE)
        media = {"sound": sound, "alarm": self._sound(a.get(CONF_ALARM_SOUND)) or self._bundled(ALARM) or sound}
        plan = self.alarm_run.plan
        needed = {"sound": (plan.escalate_at - plan.sound_from).total_seconds()}
        self._alarm_runner = self._launch(
            media, self.alarm_run.step, "alarm", self._alarm_finished, needed, restore_light=plan.reminder
        )
        self._notify()

    @callback
    def _alarm_finished(self) -> None:
        self._alarm_runner = None
        self.alarm_run = None
        self._notify()

    def snooze(self) -> bool:
        """False if no alarm is running or the snooze limit is reached."""
        if self._alarm_runner is None or self.alarm_run is None:
            return False
        state, plan = self.alarm_run.state, self.alarm_run.plan
        if state.phase is Phase.SNOOZED or state.snoozes >= plan.max_snoozes:
            return False
        self._alarm_runner.send(Event.SNOOZE)
        return True

    def stop_alarm(self) -> bool:
        if self._alarm_runner is None:
            return False
        self._alarm_runner.send(Event.STOP)
        return True

    @callback
    def start_sleep_sounds(self) -> None:
        if self._sleep_runner is not None or self._alarm_runner is not None or not self.has_player:
            return
        o = {**SLEEP_DEFAULTS, **self.entry.options}
        plan = SleepPlan(
            dt_util.now(),
            timedelta(minutes=o[CONF_SLEEP_DURATION]),
            o[CONF_SLEEP_VOLUME_START],
            o[CONF_SLEEP_VOLUME_END],
        )

        def step(now: datetime, event: Event | None, playing: bool, light_ok: bool):
            return sleep_step(plan, now, event, playing)

        self._sleep_runner = self._launch(
            {"sleep": self._sound(o.get(CONF_SLEEP_SOUND)) or self._bundled(NATURE)}, step, "sleep", self._sleep_finished, {"sleep": plan.duration.total_seconds()}
        )
        self._notify()

    @callback
    def stop_sleep_sounds(self) -> None:
        if self._sleep_runner is not None:
            self._sleep_runner.send(Event.STOP)

    @callback
    def _sleep_finished(self) -> None:
        self._sleep_runner = None
        self._notify()

    def _bundled(self, kind: str) -> dict[str, Any] | None:
        """A bundled sound of `kind` that is on disk: a nature sound is never last time's."""
        sounds = self.hass.data.get(DOMAIN)
        if sounds is None:
            return None
        item, file = sounds.choose(kind, self._state.get(LAST_SOUND), random.random())
        if file and kind == NATURE:
            self._state[LAST_SOUND] = file
            self._save()
        return item

    def _launch(
        self, media, step, name: str, finished: CALLBACK_TYPE, seek_needed: dict[str, float], restore_light: bool = False
    ) -> Runner:
        runner = Runner(
            self.hass, self.entry.data.get(CONF_PLAYER), self.entry.data.get(CONF_LIGHT), media, step, seek_needed,
            restore_light,
        )
        task = self.entry.async_create_background_task(
            self.hass, runner.run(), f"{DOMAIN} {self.entry.title} {name}"
        )
        task.add_done_callback(lambda _: finished())
        return runner
