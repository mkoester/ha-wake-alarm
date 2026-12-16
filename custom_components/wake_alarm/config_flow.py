"""Clock setup (config entry), alarm defaults (options) and alarms (subentries)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.selector import (
    AreaSelector,
    BooleanSelector,
    CountrySelector,
    CountrySelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    MediaSelector,
    MediaSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)

from .const import (
    ALARM_DEFAULTS,
    CONF_ALARM_SOUND,
    CONF_AREA,
    CONF_AUTO_OFF,
    CONF_COUNTRY,
    CONF_ENABLED,
    CONF_ESCALATION,
    CONF_LABEL,
    CONF_LIGHT,
    CONF_LIGHT_LEAD,
    CONF_LIGHT_END,
    CONF_LIGHT_OFF_AT_END,
    CONF_LIGHT_START,
    CONF_MAX_SNOOZES,
    CONF_PLAYER,
    CONF_SKIP_HOLIDAYS,
    CONF_SLEEP_DURATION,
    CONF_SLEEP_SOUND,
    CONF_SLEEP_VOLUME_END,
    CONF_SLEEP_VOLUME_START,
    CONF_SNOOZE,
    CONF_SOUND,
    CONF_SOUND_LEAD,
    CONF_SUBDIVISION,
    CONF_TIME,
    CONF_VOLUME_ALARM,
    CONF_VOLUME_END,
    CONF_VOLUME_START,
    CONF_WEEKDAYS,
    DEFAULT_TIME,
    DOMAIN,
    SECTIONS,
    SLEEP_DEFAULTS,
    SLEEP_SECTION,
    SUBENTRY_ALARM,
    WEEKDAYS,
)
from .form import flatten
from .targets import Candidate, suggest

# --- target suggestions ----------------------------------------------------------


def _candidates(hass: HomeAssistant) -> list[Candidate]:
    """Media players and lights from the registry, with the area their device gives them."""
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    out = []
    for ent in ent_reg.entities.values():
        if ent.domain not in ("media_player", "light") or ent.disabled:
            continue
        area = ent.area_id
        if area is None and ent.device_id and (dev := dev_reg.async_get(ent.device_id)):
            area = dev.area_id
        state = hass.states.get(ent.entity_id)
        attrs = state.attributes if state else {}
        caps = ent.capabilities or {}
        out.append(
            Candidate(
                ent.entity_id,
                area,
                attrs.get("supported_features", ent.supported_features) or 0,
                frozenset(attrs.get("supported_color_modes") or caps.get("supported_color_modes") or ()),
            )
        )
    return out


def _entity_selector(domain: str, suggested: list[str]) -> EntitySelector:
    """Only the area's fitting entities; any entity of the domain if the area has none."""
    if suggested:
        return EntitySelector(EntitySelectorConfig(include_entities=suggested))
    return EntitySelector(EntitySelectorConfig(domain=domain))


# --- alarm form ------------------------------------------------------------------


def _minutes(lo: int, hi: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=lo, max=hi, step=1, unit_of_measurement="min", mode=NumberSelectorMode.BOX)
    )


def _volume() -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=0, max=1, step=0.05, mode=NumberSelectorMode.SLIDER))


_SOUND = MediaSelector(MediaSelectorConfig(accept=["audio/*"]))

_FIELDS: dict[str, Any] = {
    CONF_SOUND: _SOUND,
    CONF_ALARM_SOUND: _SOUND,
    CONF_LIGHT_LEAD: _minutes(0, 90),
    CONF_SOUND_LEAD: _minutes(0, 60),
    CONF_ESCALATION: _minutes(0, 60),
    CONF_SNOOZE: _minutes(1, 30),
    CONF_MAX_SNOOZES: NumberSelector(NumberSelectorConfig(min=0, max=10, step=1, mode=NumberSelectorMode.BOX)),
    CONF_AUTO_OFF: _minutes(1, 120),
    CONF_VOLUME_START: _volume(),
    CONF_VOLUME_END: _volume(),
    CONF_VOLUME_ALARM: _volume(),
    CONF_LIGHT_START: NumberSelector(
        NumberSelectorConfig(min=0.4, max=20, step=0.1, unit_of_measurement="%", mode=NumberSelectorMode.BOX)
    ),
    CONF_LIGHT_END: NumberSelector(
        NumberSelectorConfig(min=5, max=100, step=5, unit_of_measurement="%", mode=NumberSelectorMode.SLIDER)
    ),
    CONF_LIGHT_OFF_AT_END: BooleanSelector(),
}
_FIELDS |= {
    CONF_SLEEP_SOUND: _SOUND,
    CONF_SLEEP_DURATION: _minutes(5, 120),
    CONF_SLEEP_VOLUME_START: _volume(),
    CONF_SLEEP_VOLUME_END: _volume(),
}
_OPTIONAL = frozenset({CONF_SOUND, CONF_ALARM_SOUND, CONF_SLEEP_SOUND})  # empty: the bundled sounds (phase 5)
_INT_FIELDS = frozenset(
    {CONF_LIGHT_LEAD, CONF_SOUND_LEAD, CONF_ESCALATION, CONF_SNOOZE, CONF_MAX_SNOOZES, CONF_AUTO_OFF, CONF_SLEEP_DURATION}
)


def _key(name: str, values: Mapping[str, Any]) -> probatio.Marker:
    if name in _OPTIONAL:
        return probatio.Optional(name, description={"suggested_value": values.get(name)})
    # An alarm stored before a field existed has no value for it: offer the default.
    return probatio.Required(name, default=values.get(name, ALARM_DEFAULTS.get(name)))


def alarm_schema(values: Mapping[str, Any], *, per_alarm: bool) -> probatio.Schema:
    """The alarm form, pre-filled from `values`.

    Without `per_alarm`: the clock's options, i.e. the defaults for new alarms plus the sleep sounds.
    """
    fields: dict[Any, Any] = {}
    if per_alarm:
        fields[probatio.Required(CONF_LABEL, default=values.get(CONF_LABEL, ""))] = TextSelector()
        fields[probatio.Required(CONF_TIME, default=values.get(CONF_TIME, DEFAULT_TIME))] = TimeSelector()
    fields[probatio.Required(CONF_WEEKDAYS, default=values[CONF_WEEKDAYS])] = SelectSelector(
        SelectSelectorConfig(
            options=list(WEEKDAYS), multiple=True, mode=SelectSelectorMode.LIST, translation_key="weekdays"
        )
    )
    fields[probatio.Required(CONF_SKIP_HOLIDAYS, default=values[CONF_SKIP_HOLIDAYS])] = BooleanSelector()
    if per_alarm:
        fields[probatio.Required(CONF_ENABLED, default=values.get(CONF_ENABLED, True))] = BooleanSelector()
    sections = SECTIONS if per_alarm else SECTIONS | SLEEP_SECTION
    for name, keys in sections.items():
        inner = probatio.Schema({_key(k, values): _FIELDS[k] for k in keys})
        fields[probatio.Required(name)] = section(inner, {"collapsed": True})
    return probatio.Schema(fields)


def alarm_data(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Submitted form → stored data: flat, minutes as int, weekdays in calendar order."""
    data = flatten(dict(user_input), SECTIONS | SLEEP_SECTION)
    for k in _INT_FIELDS & data.keys():
        data[k] = int(data[k])
    if CONF_WEEKDAYS in data:
        data[CONF_WEEKDAYS] = [d for d in WEEKDAYS if d in data[CONF_WEEKDAYS]]
    return data


def defaults_for(entry: ConfigEntry) -> dict[str, Any]:
    return {**ALARM_DEFAULTS, **SLEEP_DEFAULTS, **entry.options}


# --- flows -----------------------------------------------------------------------


class WakeAlarmConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._title = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            area_id = user_input[CONF_AREA]
            await self.async_set_unique_id(area_id)
            self._abort_if_unique_id_configured()
            area = ar.async_get(self.hass).async_get_area(area_id)
            self._title = area.name if area else area_id
            self._data = {CONF_AREA: area_id}
            return await self.async_step_targets()
        return self.async_show_form(
            step_id="user", data_schema=probatio.Schema({probatio.Required(CONF_AREA): AreaSelector()})
        )

    async def async_step_targets(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._data |= user_input
            return await self.async_step_holidays()
        players, lights = suggest(_candidates(self.hass), self._data[CONF_AREA])
        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_PLAYER, description={"suggested_value": players[0] if len(players) == 1 else None}
                ): _entity_selector("media_player", players),
                probatio.Optional(
                    CONF_LIGHT, description={"suggested_value": lights[0] if len(lights) == 1 else None}
                ): _entity_selector("light", lights),
            }
        )
        return self.async_show_form(
            step_id="targets",
            data_schema=schema,
            description_placeholders={"area": self._title, "players": str(len(players)), "lights": str(len(lights))},
        )

    async def async_step_holidays(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        countries = await self.hass.async_add_executor_job(_supported_countries)
        if user_input is not None:
            country = user_input.get(CONF_COUNTRY)
            if country:
                self._data[CONF_COUNTRY] = country
                if countries.get(country):
                    return await self.async_step_subdivision()
            return self._create()
        default = self.hass.config.country if self.hass.config.country in countries else None
        return self.async_show_form(
            step_id="holidays",
            data_schema=probatio.Schema(
                {
                    probatio.Optional(CONF_COUNTRY, description={"suggested_value": default}): CountrySelector(
                        CountrySelectorConfig(countries=sorted(countries))
                    )
                }
            ),
        )

    async def async_step_subdivision(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if sub := user_input.get(CONF_SUBDIVISION):
                self._data[CONF_SUBDIVISION] = sub
            return self._create()
        countries = await self.hass.async_add_executor_job(_supported_countries)
        return self.async_show_form(
            step_id="subdivision",
            data_schema=probatio.Schema(
                {
                    probatio.Optional(CONF_SUBDIVISION): SelectSelector(
                        SelectSelectorConfig(
                            options=list(countries[self._data[CONF_COUNTRY]]), mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
        )

    def _create(self) -> ConfigFlowResult:
        return self.async_create_entry(title=self._title, data=self._data, options={**ALARM_DEFAULTS, **SLEEP_DEFAULTS})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return AlarmDefaultsOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_ALARM: AlarmSubentryFlow}


def _supported_countries() -> dict[str, list[str]]:
    """Country code → subdivision codes. Blocking: imports holidays."""
    from holidays import list_supported_countries  # noqa: PLC0415

    return list_supported_countries(include_aliases=False)


class AlarmDefaultsOptionsFlow(OptionsFlow):
    """The clock's defaults for new alarms."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=alarm_data(user_input))
        schema = alarm_schema(defaults_for(self.config_entry), per_alarm=False)
        return self.async_show_form(step_id="init", data_schema=schema)


class AlarmSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            data = alarm_data(user_input)
            return self.async_create_entry(title=data[CONF_LABEL], data=data)
        schema = alarm_schema(defaults_for(self._get_entry()), per_alarm=True)
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            data = alarm_data(user_input)
            return self.async_update_and_abort(self._get_entry(), subentry, title=data[CONF_LABEL], data=data)
        values = {**defaults_for(self._get_entry()), **subentry.data}
        return self.async_show_form(step_id="reconfigure", data_schema=alarm_schema(values, per_alarm=True))
