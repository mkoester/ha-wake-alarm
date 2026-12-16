"""Config flow, alarm subentries and entities, inside a real Home Assistant."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

from custom_components.gentle_wake.const import ALARM_DEFAULTS, DOMAIN, SUBENTRY_ALARM

TZ = ZoneInfo("Europe/Berlin")
MONDAY_EVENING = datetime(2026, 12, 14, 21, 0, tzinfo=TZ)


def utc(y, mo, d, h, mi=0):
    """A Berlin wall time as Home Assistant states a timestamp: in UTC."""
    return datetime(y, mo, d, h, mi, tzinfo=TZ).astimezone(UTC).isoformat()


@pytest.fixture
async def berlin(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Europe/Berlin")


def _schema_field(result, name):
    for marker, selector in result["data_schema"].schema.items():
        if marker == name:
            return selector
    raise KeyError(name)


async def test_clock_flow_suggests_room_devices(hass: HomeAssistant, berlin):
    bedroom = ar.async_get(hass).async_create("Bedroom")
    kitchen = ar.async_get(hass).async_create("Kitchen")
    cfg = MockConfigEntry(domain="test")
    cfg.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)

    def add(domain, name, area, attrs):
        dev = dev_reg.async_get_or_create(config_entry_id=cfg.entry_id, identifiers={("test", name)})
        dev_reg.async_update_device(dev.id, area_id=area.id)
        ent = ent_reg.async_get_or_create(domain, "test", name, device_id=dev.id, suggested_object_id=name)
        hass.states.async_set(ent.entity_id, "idle", attrs)
        return ent.entity_id

    speaker = add("media_player", "bed_speaker", bedroom, {"supported_features": 512 | 4})
    add("media_player", "bed_remote", bedroom, {"supported_features": 4})
    add("media_player", "kitchen_speaker", kitchen, {"supported_features": 512 | 4})
    lamp = add("light", "bed_lamp", bedroom, {"supported_color_modes": ["color_temp"]})
    add("light", "bed_plug", bedroom, {"supported_color_modes": ["onoff"]})
    bed = add("binary_sensor", "bed_occupancy", bedroom, {"device_class": "occupancy"})
    add("binary_sensor", "bed_window", bedroom, {"device_class": "window"})

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert _schema_field(result, "name") is not None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Alarm", "area": bedroom.id})
    assert result["step_id"] == "targets"
    assert _schema_field(result, "player").config["include_entities"] == [speaker]
    assert _schema_field(result, "light").config["include_entities"] == [lamp]
    assert _schema_field(result, "presence").config["include_entities"] == [bed]

    # Neither a player nor a light: refused on the form. A presence sensor alone is not a target.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"presence": bed})
    assert result["errors"] == {"base": "no_target"}

    # "Show all": the same step again, every area's entities, and the switch is gone.
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"show_all": True})
    assert result["step_id"] == "targets" and not result["errors"]
    player_cfg = _schema_field(result, "player").config
    assert "include_entities" not in player_cfg and player_cfg["domain"] == ["media_player"]
    with pytest.raises(KeyError):
        _schema_field(result, "show_all")

    kitchen_speaker = "media_player.kitchen_speaker"  # another room
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"player": kitchen_speaker, "light": lamp, "presence": bed}
    )
    assert result["step_id"] == "holidays"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"country": "DE"})
    assert result["step_id"] == "subdivision"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"subdivision": "BE"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Alarm"
    assert result["data"] == {
        "area": bedroom.id, "player": kitchen_speaker, "light": lamp, "presence": bed,
        "country": "DE", "subdivision": "BE",
    }

    # The clock's device is placed in its room.
    clock = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, result["result"].entry_id), result["result"].entry_id)
    assert clock.area_id == bedroom.id

    # A second clock for the same room, light-only.
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {"name": "Lamp", "area": bedroom.id})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {"light": lamp})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {})
    assert again["type"] is FlowResultType.CREATE_ENTRY
    assert again["data"] == {"area": bedroom.id, "light": lamp}

    # Reconfigure: rename, move to the kitchen, swap the light for the kitchen speaker.
    entry = again["result"]
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"name": "Kitchen alarm", "area": kitchen.id})
    assert flow["step_id"] == "reconfigure_targets"
    assert _schema_field(flow, "player").config["include_entities"] == [kitchen_speaker]
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"player": kitchen_speaker})
    assert flow["type"] is FlowResultType.ABORT and flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.title == "Kitchen alarm"
    assert entry.data == {"area": kitchen.id, "player": kitchen_speaker}
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert (device.name, device.area_id) == ("Kitchen alarm", kitchen.id)


def _alarm(title="Work", **data) -> ConfigSubentryData:
    return ConfigSubentryData(
        subentry_type=SUBENTRY_ALARM,
        title=title,
        unique_id=None,
        data={"label": title, "time": "07:00:00", "enabled": True, **ALARM_DEFAULTS, **data},
    )


async def _setup(hass, *alarms, country="DE"):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Bedroom",
        data={"area": "bedroom", "player": "media_player.x", "country": country},
        options=dict(ALARM_DEFAULTS),
        subentries_data=list(alarms),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_alarm_subentry_flow_creates_entities(hass: HomeAssistant, berlin, freezer: FrozenDateTimeFactory):
    freezer.move_to(MONDAY_EVENING)
    entry = await _setup(hass)
    assert hass.states.get("sensor.bedroom_next_alarm").state == "unknown"

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ALARM), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    backwards = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "label": "Work", "time": "06:30:00", "weekdays": [], "skip_holidays": True, "enabled": True,
            "sounds": {},
            "timing": {"light_lead_min": 20, "sound_lead_min": 10, "escalation_min": 10, "snooze_min": 5,
                       "max_snoozes": 3, "auto_off_min": 30},
            "volume": {"volume_start": 0.6, "volume_end": 0.5, "volume_alarm": 0.7},
            "light": {"light_start_pct": 1.5, "light_end_pct": 80, "light_off_at_end": True},
        },
    )
    assert backwards["errors"] == {"base": "volume_order"}  # the form comes back; nothing is stored
    assert not entry.subentries
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "label": "Work",
            "time": "06:30:00",
            "weekdays": ["fri", "mon", "tue", "wed", "thu"],
            "skip_holidays": True,
            "enabled": True,
            "sounds": {},
            "timing": {"light_lead_min": 20.0, "sound_lead_min": 10, "escalation_min": 10, "snooze_min": 5,
                       "max_snoozes": 3, "auto_off_min": 30},
            "volume": {"volume_start": 0.05, "volume_end": 0.5, "volume_alarm": 0.7},
            "light": {"light_start_pct": 1.5, "light_end_pct": 80, "light_off_at_end": True},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    (sub,) = entry.subentries.values()
    assert sub.data["weekdays"] == ["mon", "tue", "wed", "thu", "fri"]  # calendar order
    assert sub.data["light_lead_min"] == 20 and isinstance(sub.data["light_lead_min"], int)
    assert (sub.data["light_start_pct"], sub.data["light_end_pct"], sub.data["light_off_at_end"]) == (1.5, 80, True)
    assert hass.states.get("sensor.work_next_ring").state == utc(2026, 12, 15, 6, 30)
    assert hass.states.get("switch.work_enabled").state == "on"
    assert hass.states.get("time.work_time").state == "06:30:00"


async def test_monday_evening_rings_tuesday(hass: HomeAssistant, berlin, freezer):
    """The case the YAML version got wrong ("übermorgen")."""
    freezer.move_to(MONDAY_EVENING)
    await _setup(hass, _alarm())
    expected = utc(2026, 12, 15, 7)
    assert hass.states.get("sensor.work_next_ring").state == expected
    assert hass.states.get("sensor.bedroom_next_alarm").state == expected


async def test_switch_and_time_update_without_reload(hass: HomeAssistant, berlin, freezer):
    freezer.move_to(MONDAY_EVENING)
    entry = await _setup(hass, _alarm())
    coordinator = entry.runtime_data

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.work_enabled"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.work_next_ring").state == "unknown"
    assert entry.runtime_data is coordinator  # not reloaded

    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.work_enabled"}, blocking=True)
    await hass.services.async_call(
        "time", "set_value", {"entity_id": "time.work_time", "time": "06:15:00"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.work_next_ring").state == utc(2026, 12, 15, 6, 15)
    assert entry.runtime_data is coordinator


async def test_skip_is_used_up_when_the_skipped_occurrence_passes(hass: HomeAssistant, berlin, freezer):
    freezer.move_to(MONDAY_EVENING)
    await _setup(hass, _alarm())
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.work_skip_next", "value": 1}, blocking=True
    )
    await hass.async_block_till_done()
    wednesday = utc(2026, 12, 16, 7)
    assert hass.states.get("sensor.work_next_ring").state == wednesday

    freezer.move_to(datetime(2026, 12, 15, 7, 0, 1, tzinfo=TZ))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("number.work_skip_next").state == "0"
    assert hass.states.get("sensor.work_next_ring").state == wednesday


async def test_holidays_skipped(hass: HomeAssistant, berlin, freezer):
    freezer.move_to(datetime(2026, 12, 24, 21, tzinfo=TZ))  # Christmas Eve, a Thursday
    await _setup(hass, _alarm())
    # Fri 25th is a holiday, then the weekend: Monday 28th.
    assert hass.states.get("sensor.work_next_ring").state == utc(2026, 12, 28, 7)


async def test_deleting_an_alarm_reloads_and_removes_it(hass: HomeAssistant, berlin, freezer):
    freezer.move_to(MONDAY_EVENING)
    entry = await _setup(hass, _alarm("Work"), _alarm("Weekend", weekdays=["sat", "sun"], time="09:00:00"))
    assert hass.states.get("sensor.weekend_next_ring") is not None
    weekend_id = next(sid for sid, s in entry.subentries.items() if s.title == "Weekend")
    hass.config_entries.async_remove_subentry(entry, weekend_id)
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get("sensor.weekend_next_ring") is None
    assert hass.states.get("sensor.work_next_ring").state != "unavailable"


async def test_skip_used_up_on_time_through_midnight(hass: HomeAssistant, berlin, freezer):
    """The usual path: the midnight timer fires first, then the one at the occurrence."""
    freezer.move_to(MONDAY_EVENING)
    await _setup(hass, _alarm())
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.work_skip_next", "value": 1}, blocking=True
    )
    for moment in (datetime(2026, 12, 15, 0, 0, 1, tzinfo=TZ), datetime(2026, 12, 15, 7, 0, 1, tzinfo=TZ)):
        freezer.move_to(moment)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        if moment.hour == 0:
            assert hass.states.get("number.work_skip_next").state == "1"
    assert hass.states.get("number.work_skip_next").state == "0"
    assert hass.states.get("sensor.work_next_ring").state == utc(2026, 12, 16, 7)


async def test_options_with_a_sound_folder(hass: HomeAssistant, berlin, monkeypatch):
    files = [("media-source://media_source/local/natur/bach.mp3", "bach")]

    async def listing(hass, key, path):
        if path != "natur":
            raise ValueError("Unknown source directory")
        return files

    monkeypatch.setattr("custom_components.gentle_wake.config_flow.async_folder_sounds", listing)
    monkeypatch.setattr("custom_components.gentle_wake.coordinator.async_folder_sounds", listing)
    hass.config.media_dirs = {"local": "/media"}
    entry = await _setup(hass)

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"sound_folder": "nope"})
    assert flow["errors"] == {"base": "folder_unreadable"}
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"sound_folder": "/natur/"})
    assert flow["step_id"] == "defaults"
    sounds = flow["data_schema"].schema["sounds"].schema.schema
    choices = next(sel for marker, sel in sounds.items() if marker == "sound").config["options"]
    assert [c["value"] for c in choices] == ["random", files[0][0]]

    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {
            "weekdays": ["mon"], "skip_holidays": True, "sounds": {"sound": "random"},
            "timing": {"light_lead_min": 30, "sound_lead_min": 10, "escalation_min": 10, "snooze_min": 9,
                       "max_snoozes": 3, "auto_off_min": 30},
            "volume": {"volume_start": 0.05, "volume_end": 0.5, "volume_alarm": 0.7},
            "light": {"light_start_pct": 0.4, "light_end_pct": 100, "light_off_at_end": False, "blink_s": 0},
            "sleep": {"sleep_duration_min": 30, "sleep_volume_start": 0.35, "sleep_volume_end": 0.05},
        },
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert (entry.options["sound_folder"], entry.options["sound"]) == ("natur", "random")
    await hass.async_block_till_done()
    assert entry.runtime_data.folder_sounds == files  # the folder change reloaded the clock
