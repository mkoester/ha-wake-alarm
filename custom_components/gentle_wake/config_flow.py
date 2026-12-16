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
    CONF_LIGHT_END,
    CONF_LIGHT_LEAD,
    CONF_LIGHT_OFF_AT_END,
    CONF_LIGHT_START,
    CONF_MAX_SNOOZES,
    CONF_NAME,
    CONF_PLAYER,
    CONF_PRESENCE,
    CONF_SHOW_ALL,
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
from .form import flatten, order_errors
from .targets import PRESENCE_DOMAINS, Candidate, suggest

# --- target suggestions ----------------------------------------------------------


def _candidates(hass: HomeAssistant) -> list[Candidate]:
    """Media players, lights and presence sensors from the registry, with the area their device gives them."""
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    out = []
    for ent in ent_reg.entities.values():
        if ent.domain not in ("media_player", "light", "binary_sensor") or ent.disabled:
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
                attrs.get("device_class") or ent.device_class or ent.original_device_class,
            )
        )
    return out


def _entity_selector(domain: str | list[str], suggested: list[str], current: str | None, show_all: bool) -> EntitySelector:
    """The area's fitting entities (plus the current choice), or every entity of the domain.

    Every entity when asked to, or when the area has none that fit.
    """
    if suggested and not show_all:
        include = suggested + ([current] if current and current not in suggested else [])
        return EntitySelector(EntitySelectorConfig(include_entities=include))
    return EntitySelector(EntitySelectorConfig(domain=domain))


# --- alarm form ------------------------------------------------------------------


def _minutes(lo: int, hi: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=lo, max=hi, step=1, unit_of_measurement="min", mode=NumberSelectorMode.BOX)
    )


def _volume() -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=0, max=1, step=0.01, mode=NumberSelectorMode.SLIDER))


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
        NumberSelectorConfig(min=0.4, max=100, step=0.1, unit_of_measurement="%", mode=NumberSelectorMode.BOX)
    ),
    CONF_LIGHT_END: NumberSelector(
        NumberSelectorConfig(min=0.4, max=100, step=0.1, unit_of_measurement="%", mode=NumberSelectorMode.BOX)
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


def default_name(language: str) -> str:
    return "Wecker" if language.split("-")[0] == "de" else "Alarm"


def _name_area_schema(name: str, area: str | None) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(CONF_NAME, default=name): TextSelector(),
            probatio.Required(CONF_AREA, description={"suggested_value": area}): AreaSelector(),
        }
    )


def _targets_form(
    hass: HomeAssistant, area_id: str, current: Mapping[str, Any], show_all: bool
) -> tuple[probatio.Schema, dict[str, str]]:
    """Player, light and presence gate, all optional, suggested from the area; `current` pre-fills them.

    The area only suggests: with `show_all` (or nothing fitting in the area) every entity is offered.
    """
    found = suggest(_candidates(hass), area_id)
    fields: dict[Any, Any] = {}
    for key, domain, options in (
        (CONF_PLAYER, "media_player", found.players),
        (CONF_LIGHT, "light", found.lights),
        (CONF_PRESENCE, list(PRESENCE_DOMAINS), found.presence),
    ):
        # Pre-fill a single fitting entity for the targets, never for the gate: it changes what rings.
        guess = options[0] if len(options) == 1 and key != CONF_PRESENCE else None
        value = current.get(key) or guess
        fields[probatio.Optional(key, description={"suggested_value": value})] = _entity_selector(
            domain, options, current.get(key), show_all
        )
    if not show_all:
        fields[probatio.Optional(CONF_SHOW_ALL, default=False)] = BooleanSelector()
    area = ar.async_get(hass).async_get_area(area_id)
    placeholders = {
        "area": area.name if area else area_id,
        "players": str(len(found.players)),
        "lights": str(len(found.lights)),
        "presence": str(len(found.presence)),
    }
    return probatio.Schema(fields), placeholders


def _targets(user_input: Mapping[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """The chosen entities and the form errors: at least one of player and light; the gate is extra."""
    chosen = {k: v for k in (CONF_PLAYER, CONF_LIGHT, CONF_PRESENCE) if (v := user_input.get(k))}
    has_target = CONF_PLAYER in chosen or CONF_LIGHT in chosen
    return chosen, ({} if has_target else {"base": "no_target"})


class GentleWakeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._title = ""
        self._show_all = False

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._title = user_input[CONF_NAME].strip() or default_name(self.hass.config.language)
            self._data = {CONF_AREA: user_input[CONF_AREA]}
            return await self.async_step_targets()
        return self.async_show_form(
            step_id="user", data_schema=_name_area_schema(default_name(self.hass.config.language), None)
        )

    async def async_step_targets(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_SHOW_ALL) and not self._show_all:
                self._show_all = True  # the same step again, with every area's entities
            else:
                chosen, errors = _targets(user_input)
                if not errors:
                    self._data |= chosen
                    return await self.async_step_holidays()
        schema, placeholders = _targets_form(self.hass, self._data[CONF_AREA], user_input or {}, self._show_all)
        return self.async_show_form(
            step_id="targets", data_schema=schema, errors=errors, description_placeholders=placeholders
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Name and area, then the targets: the area decides which targets are suggested."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            self._title = user_input[CONF_NAME].strip() or entry.title
            self._data = {**entry.data, CONF_AREA: user_input[CONF_AREA]}
            return await self.async_step_reconfigure_targets()
        return self.async_show_form(
            step_id="reconfigure", data_schema=_name_area_schema(entry.title, entry.data.get(CONF_AREA))
        )

    async def async_step_reconfigure_targets(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_SHOW_ALL) and not self._show_all:
                self._show_all = True
            else:
                chosen, errors = _targets(user_input)
                if not errors:
                    data = {k: v for k, v in self._data.items() if k not in (CONF_PLAYER, CONF_LIGHT, CONF_PRESENCE)}
                    data |= chosen
                    dev_reg = dr.async_get(self.hass)
                    if device := dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id):
                        dev_reg.async_update_device(device.id, area_id=data[CONF_AREA], name=self._title)
                    return self.async_update_reload_and_abort(entry, title=self._title, data=data)
        current = user_input or self._data
        schema, placeholders = _targets_form(self.hass, self._data[CONF_AREA], current, self._show_all)
        return self.async_show_form(
            step_id="reconfigure_targets", data_schema=schema, errors=errors, description_placeholders=placeholders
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
        values, errors = defaults_for(self.config_entry), {}
        if user_input is not None:
            data = alarm_data(user_input)
            if not (errors := order_errors(data)):
                return self.async_create_entry(data=data)
            values |= data
        schema = alarm_schema(values, per_alarm=False)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)


class AlarmSubentryFlow(ConfigSubentryFlow):
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        values, errors = defaults_for(self._get_entry()), {}
        if user_input is not None:
            data = alarm_data(user_input)
            if not (errors := order_errors(data)):
                return self.async_create_entry(title=data[CONF_LABEL], data=data)
            values |= data
        schema = alarm_schema(values, per_alarm=True)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        values, errors = {**defaults_for(self._get_entry()), **subentry.data}, {}
        if user_input is not None:
            data = alarm_data(user_input)
            if not (errors := order_errors(data)):
                return self.async_update_and_abort(self._get_entry(), subentry, title=data[CONF_LABEL], data=data)
            values |= data
        return self.async_show_form(
            step_id="reconfigure", data_schema=alarm_schema(values, per_alarm=True), errors=errors
        )
