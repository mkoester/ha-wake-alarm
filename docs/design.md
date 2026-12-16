# Design

**Renamed 2026-12-16 from "Wake Alarm" (`wake_alarm`) to "Gentle Wake" (`gentle_wake`).** The old
domain, name and card element (`wake-alarm-card`) were already taken by
[scootaash/hass-wake-alarm](https://github.com/scootaash/hass-wake-alarm), which is in the HACS default
list since 2026-05. Two integrations with one domain install into the same folder, so only one can be
installed at a time.

Decided 2026-12-15. It grew out of a YAML package with two fixed alarms (workday and one-off), one
hard-coded player and one light. It worked but could not grow.

## Data model

- **Clock = config entry**, one per room. The config flow asks for an **area**, then offers only the
  `media_player`s in it that support `PLAY_MEDIA` and `VOLUME_SET`, and only the `light`s there with a
  brightness colour mode. The light is optional. An entity counts as in the area when its device is.
  "Show all" is the fallback for an area without matches. The clock also holds the holiday country and
  subdivision and, in its options flow, the **defaults for new alarms**.
- **Alarm = config subentry** of its clock, so adding, editing and deleting are native UI flows. Fields:
  label, time, weekdays (empty means once), skip public holidays, enabled, sound (a media item or "random
  from a folder"), volumes (start, end, alarm), light start and end level, light off at the end, light lead, sound lead, escalation delay, snooze length,
  max snoozes, auto-off. New alarms are pre-filled from the clock's defaults.
  Levels span the full range (volume 0–1, light 0.4–100 %); the forms refuse a fade whose start is above its
  end, for light and volume (`form.order_errors`).
- **Runtime state** goes in a `helpers.storage.Store`: skip count, last random sound, and whether a
  one-off alarm has been used up. Changing these must not reload the entry.

## Clocks: name, targets, area (decided 2026-12-16)

- A clock is a virtual device with a **name** (default "Wecker" in German, "Alarm" otherwise), an
  **area**, and a **media player, a dimmable light, or both**. At least one of the two is required. There
  can be any number of clocks per area. Voice picks the first clock in the satellite's area.
- **The area suggests, it does not restrict (2026-12-16).** The device step first offers the area's
  fitting entities. A "show devices from all areas" switch brings the step back with every entity of the
  domain, for a speaker in the hall or a lamp assigned to no area.
- **Presence gate (optional, 2026-12-16):** an entity that says someone is there, suggested from the area's
  occupancy, presence and motion binary sensors, or any `binary_sensor`, `person` or `device_tracker`.
  Present means `on` or `home`. It is checked once, when an occurrence's sequence would start. Absent: the
  occurrence is handled without ringing (a one-off alarm is used up all the same) and logged. **Unavailable
  or unknown counts as present:** a missed alarm is worse than an unneeded one.
- A light-only clock fades the light and, at escalation, switches it to full and cold. It has no sleep
  sounds, and its start time counts only the light lead.
- The clock's **reconfigure** flow changes the name, area, player and light. It moves the device to the
  new area. A change to the clock's data reloads the entry.

## Sound folder, reminders, quick settings (decided 2026-12-16)

- **Sound folder (clock option, optional):** a folder in the local media directory, such as `wecker/natur`.
  With one, the wake-up and sleep sound fields list its files plus **random** (never the same file twice in a
  row), in the flows and in the card. Without one, they use the media selector. A stored sound is a media
  selector value (dict), a media-source id (str) or `random`; all three resolve at ring time. The folder's
  files are read when the clock loads and when its options change.
- **Mode per alarm: wake (default) or reminder.** A reminder has no lead and no escalation: at its time it
  rings at once, with the alarm sound and the light. Its light need not be dimmable.
- **Blink (per alarm, seconds, 0 = steady):** while ringing, the light toggles every *n* seconds. Meant for
  reminders, allowed for any alarm. A reminder restores the light afterwards (a scene snapshot taken at the
  start), since it was not meant to light the room.
- **Lights that cannot dim** may be the clock's light (shown with "all areas"). A wake alarm then switches
  the light on at the alarm time instead of fading.
- **Low brightness:** some lights stay off or flicker below a few percent. The form says so next to the start
  level.
- **Card quick settings:** a collapsed section per alarm with the sound and the light and sound leads.
- **`integration_type: device`:** with `hub`, Home Assistant called the clocks "hubs".

## Days off: holidays and a calendar (decided 2026-12-16)

- **Free-days calendars (clock option, optional):** one or more `calendar` entities, for example local
  calendars for vacation and sick days. Every day an event touches is a day off, like a public holiday. A multi-day event covers each of
  its days, and an all-day event's end date is exclusive, as in the calendar API. **Only all-day events count
  by default** (a switch next to the calendar): an appointment with a time should not silence the next morning. A sick day is an all-day
  event; for a single day, "skip next" does the same.
- **One switch per alarm:** `skip_holidays` now means **skip days off**, the public holidays and the
  calendar's days. The key stays, so stored alarms keep their choice. One-off alarms ignore days off, as before.
- **Reading the calendar:** `calendar.get_events` for the next 400 days (the scheduler's search horizon),
  when the clock loads, every 30 minutes, at the midnight refresh and when the calendar entity changes. An
  unreadable calendar logs a warning and keeps the days it last read, none at first: the alarm rings rather
  than staying silent.
  `schedule.days_of_events` turns the events into dates (pure), `schedule.DaysOff` joins them with the
  holidays.

## Entities

Each alarm is a device under the clock, with entities: `switch` enabled, `time` alarm time, `sensor` next ring (timestamp),
`number` skip count. Per clock: `sensor` next alarm (the earliest of its alarms), `binary_sensor`
ringing, `button` snooze and stop, and the sleep-sound entities (below). Weekdays and the remaining fields
are edited in the subentry's reconfigure flow. A select entity cannot do multiple choice, and seven
weekday switches per alarm are noise.

## Scheduling: `schedule.py` (pure)

`next_occurrence(now, at, weekdays, skip_holidays, holidays, skip_count)`:

- It goes through days from today and keeps those on a chosen weekday, minus holidays when asked, at a time
  strictly after `now`. It skips the first `skip_count` of them.
- A one-off alarm rings today if the time is still ahead, otherwise tomorrow, whatever the holidays.
- A wall time inside a spring-forward gap moves forward by the gap.

`holidays` is any `Container[date]`. The coordinator passes a calendar from the `holidays` library, required in
the manifest as `holidays>=0.106` (compatible with the Workday integration's pins), so no Workday helper entities are needed. Depending on helpers was the
weak point of the YAML version: with its Workday sensors missing, a workday alarm skipped today and
tomorrow and showed "the day after tomorrow".

The coordinator schedules the sequence start at `next − max(light lead, sound lead)` with
`async_track_point_in_time`. It reschedules when the settings change and at local midnight. When a skipped
occurrence passes, it decrements the skip count. A one-off alarm disables itself after ringing. An alarm
set inside its lead time starts at once.

## Ring sequence: `sequence.py`

1. **Fade:** the light runs from the alarm's start level, warm, to its end level, neutral (`ramp.brightness` with gamma 2.2, and
   `ramp.color_temp_kelvin`). The sound runs from the start volume to the end volume (`ramp.volume`). Both
   reach full at the alarm time and step every ~20 s.
   The start level defaults to 0.4 %, the lowest of a light's 255 steps. The light gets raw `brightness`,
   because `brightness_pct` stops at 1 %, which a first test found too bright (2026-12-16).
2. **Hold:** both stay at full until stop, or until the escalation delay is over.
3. **Alarm:** the alarm sound at the alarm volume, with the light full and cold. Snooze pauses it for the snooze
   length, up to max snoozes. A round with no reaction ends after auto-off.
4. **Wrap-up:** the sound stops and the volume goes back to what it was. The light stays on, unless the alarm
   turns it off at the end (for lamps not meant to stay on; off by default).

There is one task per clock, and stop and snooze go to the running one. A second alarm on the same clock
while one runs is logged and ignored. Some media players (the Voice PE, for one) do not repeat, so the
sequence restarts a file when it ends. Without a light, the sequence runs sound-only.

## Sleep sounds

There is one per clock. A `switch` starts the sound and stops it, restoring the volume. The sound, the
duration and the start and end volumes are clock settings. The volume ramps down over the duration and
then the sound stops. It reuses `ramp.volume` and the player loop from `sequence.py`. An alarm starting
on the same clock stops it.

## Sounds

- Every sound field uses the media selector, so any media-source item works, including files uploaded
  through *Media → My media*. "Random" picks from a folder and never repeats the previous pick.
- Bundled sounds are downloaded into `gentle_wake/` in the media folder, so they sit next to the
  user's files in the media browser.
- Audio licences are in `SOUNDS.md`. Only CC0, CC BY and CC BY-SA material, or our own synthesis, is
  bundled.
- **Bundled sounds are downloaded on first use (decided 2026-12-15).** Long nature recordings (60 min,
  ~55 MB as mono 128 kbps MP3) do not belong in git or in a HACS download. They are assets of a GitHub
  release, fetched when the integration is set up into its own folder under the media directory, and
  checked against SHA-256 sums pinned in the code. A failed download leaves the clock working with the
  user's own sounds. Only the small alarm tone could live in the repo.

## Random start (seek)

On a player that lists `SEEK` in its supported features, the wake-up sound and the sleep sound
start at a random point, once per run. The player reports `media_duration` only once playback has
started, so the seek happens one step later, while the volume is still at its lowest. The point is
chosen so that the rest of the file lasts the whole phase (`sequence.seek_position`). A file that is
too short starts at 0. A restart after the file ends plays from 0. Players without `SEEK` (ESPHome,
so the Voice PE) need files with the random start rendered in.

## Phone as backup ringer (planned)

The companion apps give Home Assistant no media player for arbitrary files, so a phone cannot do
the fade. It can ring, though: Android through a notification on the alarm stream (it also breaks
through do-not-disturb), iOS through a critical notification. **Check these against the companion
app docs before building.** Plan: per clock, an optional notify target that rings when the real
alarm starts, or later if no one has stopped it, and is cleared by Stop and Snooze. A clock with only a
phone and no speaker is out of scope.

## Services

`gentle_wake.create` (clock, time, weekdays, label, … returns the alarm id; without weekdays the clock's
default), `update` (time, weekdays, label, enabled), `skip` (n, 0 undoes), `delete`, `snooze`, `stop`, `list`
(`SupportsResponse.ONLY`; with `clock` it also returns that clock's name and running state). Voice and a later dashboard card use
these and nothing else.

## Voice: `voice.py`

The sentences are conversation sentence triggers, registered through
`helpers.trigger.async_initialize_triggers` with `{"trigger": "conversation", …}` configs, the way an
automation registers them. Why sentence triggers: Speech-to-Phrase trains on the
`conversation/sentences/list` websocket result, which lists only trigger sentences (read in HA
2026.12.2 `conversation/http.py` and speech-to-phrase `hass_api.py`, 2026-12-15). Speech-to-Phrase fills
the wildcards (`{hour}`, `{minute}`, `{n}`) from same-named lists in its own `custom_sentences`, so the
README ships an example file.

German sentences (English equivalents too):

- create: "weck mich (montags|werktags|am wochenende|morgen|…) um {stunde} uhr [{minute}]"
- enable/disable: "(schalte|mach) den wecker [um] {zeit|label} (an|aus)"
- skip: "überspring[e] den nächsten wecker", "überspring[e] die nächsten {n} wecker"
- query: "wann klingelt [mein|der] wecker", "welche wecker sind gestellt"
- ringing: "wecker aus", "ich bin wach", "schlummern", "noch [ein paar] minuten"
- sleep sounds: "schlafgeräusche (an|aus)"

There is deliberately no bare "stopp": a sentence trigger is global and would shadow the built-in stop
sentences for timers and media. The clock is the one in the satellite's area. With more than one clock
and no area, the reply asks which one. Replies name days by calendar day ("heute", "morgen",
"übermorgen", "am Mittwoch, 23.12."), the same rule the frontend's relative time uses.

## Phases

1. Scaffold, `schedule.py` and `ramp.py` with tests, the voice spike. **Done 2026-12-15.**
2. Config flow (clock) and subentry flow (alarm) with area-filtered targets, plus entities. **Done 2026-12-15**
   (tested against HA 2026.10.4, the newest the test harness ships).
3. Coordinator, ring sequence, sleep sounds, services. **Done 2026-12-15.** Decisions made on the way:
   - The sequence is a pure step function (`sequence.py`); `runner.py` only executes its commands.
   - An occurrence is *handled* (rung or skipped) at its start time, not its ring time. The handled
     ring time is remembered, because during the lead the ring time is still ahead and would be
     found again.
   - Snooze during the fade postpones straight into the alarm. A snooze over the limit changes nothing.
   - A one-off alarm switches itself off when it starts.
   - Without an alarm sound the wake-up sound is used for the alarm too; without any sound the
     run is light-only. "Random from a folder" comes with the bundled sounds (phase 5).
4. Voice. **Done 2026-12-15.** Decisions made on the way:
   - Only the sentences of Home Assistant's language are registered (German or English, otherwise English),
     so Speech-to-Phrase does not train foreign phrases.
   - Every set of days is its own trigger, because a trigger does not report which `(a|b)` alternative matched.
   - Numbers are parsed from digits or number words, so it works with and without Speech-to-Phrase lists.
   - "Weck mich …" for an alarm that already exists with that time and those days switches it on
     instead of adding a duplicate.
   - Without a known room, questions cover every clock, stop and snooze go to the ringing clock, and
     changes are refused unless there is only one clock.
5. Bundled sounds and `SOUNDS.md`, hassfest and HACS validation in CI, first release. **Code done 2026-12-15.**
   The files go into the media folder itself, so the media browser shows them and no `media_source`
   platform is needed. `scripts/sounds_catalogue.py` writes `sounds.json` (hashes, sizes) and `SOUNDS.md`
   from `sounds/metadata.json` and the rendered files. The files are assets of a separate `sounds-v1`
   release, so a code release never re-uploads them.
6. Phone as backup ringer.
7. The alarm card (decided 2026-12-16), below.

## Card: `frontend/gentle-wake-card.js`

A Lovelace card for one clock, for daily use. The defaults and the lead times stay in the integration's
flows. Its config is `entry` (the clock's config entry id), picked in the visual editor with a config entry
selector.

- **Shown:** the clock's name, its room and its next alarm, and a row per alarm with its time, label, weekdays
  (none means once), an on/off switch and its next ring. While an alarm runs: its phase, and *Stop* and *Snooze*.
  A ⚙ opens the integration's page, where the clock holds the defaults and each alarm its own settings.
- **Order:** by time of day, then name. Sorting by next ring made a row jump when it was switched off.
- **Times follow Home Assistant's 12/24-hour setting** (the profile's time format, else the language; the
  frontend's `useAmPm` rule). A text field, not `<input type=time>`: the browser formats that one by its own
  locale and showed "A"/"P" in a 24-hour setup. It takes "6:40", "0640", "6.40", "6:40 pm".
- **Names:** a new alarm is named after its time, and that automatic name follows a time change. The card
  shows it as an empty name field, so it does not look like a second time.
- **Actions:** add an alarm (07:00, the clock's default weekdays), change the time, toggle a weekday, switch it
  on or off, skip the next occurrence or undo the skips, delete it after a confirmation.
- **Data:** `gentle_wake.list` with `clock`, which also returns the clock (name, ringing, phase). Changes go
  through `gentle_wake.update`, `skip`, `create`, `delete`, `stop` and `snooze`, so the card needs no
  entity ids. It reloads the list when a state of one of the integration's entities changes.
- **Served by the integration:** a static path plus `frontend.add_extra_js_url`, so no manual resource.
  Both only when `http` and `frontend` are loaded (`after_dependencies`), which keeps the tests free of
  the frontend.
- No build step and no Lit: plain custom elements, with the date and weekday formatting in a pure
  module (`gentle-wake-lib.js`) tested with `node --test`.
