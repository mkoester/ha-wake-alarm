"""One alarm clock: its alarms' next ring times, skip counts, and the timer that advances them.

Phase 2 scope: no ringing yet. When an occurrence is due, a skipped one is used up; the
ring sequence plugs in at `_occurrence_due` in phase 3.
"""

from __future__ import annotations

from collections.abc import Callable, Container, Mapping
from datetime import date, datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COUNTRY,
    CONF_ENABLED,
    CONF_SKIP_HOLIDAYS,
    CONF_SUBDIVISION,
    CONF_TIME,
    CONF_WEEKDAYS,
    DOMAIN,
    SUBENTRY_ALARM,
    WEEKDAYS,
)
from .schedule import next_occurrence

if TYPE_CHECKING:
    from . import WakeAlarmConfigEntry

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
SKIP_COUNTS = "skip_counts"


def weekday_set(names: list[str]) -> frozenset[int]:
    return frozenset(WEEKDAYS.index(n) for n in names)


def _holiday_calendar(country: str, subdivision: str | None, year: int) -> Container[date]:
    """Blocking: imports the country's holiday data. Run in the executor."""
    import holidays  # noqa: PLC0415 - heavy, only needed with a country set

    return holidays.country_holidays(country, subdiv=subdivision, years=range(year, year + 2))


class ClockCoordinator:
    def __init__(
        self,
        hass: HomeAssistant,
        entry: WakeAlarmConfigEntry,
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
        self._alarm_ids = self._current_alarm_ids()
        self._listeners: list[CALLBACK_TYPE] = []
        self._due: dict[str, datetime] = {}
        self._unsub_timer: CALLBACK_TYPE | None = None
        self.clock_device_id: str | None = None

    @classmethod
    async def create(cls, hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> ClockCoordinator:
        store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        state = await store.async_load() or {SKIP_COUNTS: {}}
        return cls(hass, entry, store, state, await cls._load_holidays(hass, entry))

    @staticmethod
    async def _load_holidays(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> Container[date]:
        if not (country := entry.data.get(CONF_COUNTRY)):
            return frozenset()
        return await hass.async_add_executor_job(
            _holiday_calendar, country, entry.data.get(CONF_SUBDIVISION), dt_util.now().year
        )

    @staticmethod
    async def remove_store(hass: HomeAssistant, entry: WakeAlarmConfigEntry) -> None:
        await Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()

    # --- reading -------------------------------------------------------------

    def _current_alarm_ids(self) -> frozenset[str]:
        return frozenset(
            sid for sid, sub in self.entry.subentries.items() if sub.subentry_type == SUBENTRY_ALARM
        )

    def needs_reload(self) -> bool:
        return self._current_alarm_ids() != self._alarm_ids or dict(self.entry.data) != self._clock_data

    def alarm(self, alarm_id: str) -> Mapping[str, Any]:
        return self.entry.subentries[alarm_id].data

    def skip_count(self, alarm_id: str) -> int:
        return self._state[SKIP_COUNTS].get(alarm_id, 0)

    def _occurrence(self, alarm_id: str, now: datetime, skip_count: int) -> datetime | None:
        a = self.alarm(alarm_id)
        if not a.get(CONF_ENABLED, True):
            return None
        return next_occurrence(
            now,
            time.fromisoformat(a[CONF_TIME]),
            weekday_set(a[CONF_WEEKDAYS]),
            a.get(CONF_SKIP_HOLIDAYS, False),
            self._holidays,
            skip_count,
        )

    def next_ring(self, alarm_id: str) -> datetime | None:
        """When this alarm actually rings next, after its skips."""
        return self._occurrence(alarm_id, dt_util.now(), self.skip_count(alarm_id))

    def next_clock_ring(self) -> datetime | None:
        rings = [r for aid in self._alarm_ids if (r := self.next_ring(aid)) is not None]
        return min(rings, default=None)

    # --- writing -------------------------------------------------------------

    @callback
    def update_alarm(self, alarm_id: str, **changes: Any) -> None:
        """Change stored alarm settings; the entry's update listener refreshes us."""
        sub = self.entry.subentries[alarm_id]
        self.hass.config_entries.async_update_subentry(self.entry, sub, data={**sub.data, **changes})

    @callback
    def set_skip_count(self, alarm_id: str, count: int) -> None:
        self._state[SKIP_COUNTS][alarm_id] = max(0, count)
        self._store.async_delay_save(lambda: self._state, 1)
        self.refresh()

    # --- timer and listeners ---------------------------------------------------

    @callback
    def async_add_listener(self, update: CALLBACK_TYPE) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def start(self) -> None:
        self.refresh()

    @callback
    def stop(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None

    @callback
    def refresh(self) -> None:
        """Recompute what is due next, re-arm the timer, update the entities."""
        self.stop()
        now = dt_util.now()
        # The timer fires at each alarm's next *raw* occurrence, skipped or not, so that a
        # skipped occurrence is counted off when it passes.
        self._due = {
            aid: due for aid in self._alarm_ids if (due := self._occurrence(aid, now, 0)) is not None
        }
        midnight = dt_util.start_of_local_day(now + timedelta(days=1))
        self._unsub_timer = async_track_point_in_time(
            self.hass, self._async_timer, min([*self._due.values(), midnight])
        )
        for update in list(self._listeners):
            update()

    async def _async_timer(self, scheduled: datetime) -> None:
        # `scheduled` is when the timer was meant to fire, not now: a late timer (after
        # downtime, or one armed for midnight) must still count every occurrence it slept through.
        self._unsub_timer = None
        now = dt_util.now()
        if now.year + 1 not in getattr(self._holidays, "years", {now.year + 1}):
            self._holidays = await self._load_holidays(self.hass, self.entry)
        for aid, due in self._due.items():
            if due <= now:
                self._occurrence_due(aid)
        self.refresh()

    @callback
    def _occurrence_due(self, alarm_id: str) -> None:
        if skips := self.skip_count(alarm_id):
            _LOGGER.debug("Alarm %s: occurrence skipped, %d left", alarm_id, skips - 1)
            self._state[SKIP_COUNTS][alarm_id] = skips - 1
            self._store.async_delay_save(lambda: self._state, 1)
        # Phase 3: otherwise ring (and disable a one-off alarm afterwards).
