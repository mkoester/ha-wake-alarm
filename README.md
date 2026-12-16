# Gentle Wake for Home Assistant

**Status: first release, not yet run on real hardware by anyone but its author.** Design: [docs/design.md](docs/design.md).

Alarm clocks for Home Assistant that wake you gently: a dimmable light fades in and a nature sound
ramps up during the minutes before the alarm time, then a real alarm rings until you stop or snooze it.

> **Use at your own risk.** An alarm can fail to ring: Home Assistant may be restarting, updating or
> down, a speaker may be offline, a network or download may fail, and this software has bugs. The
> authors accept no responsibility for missed alarms or anything that follows from them (see the
> [licence](LICENSE)). Where waking up matters, keep an independent alarm as a backup.

- alarm clocks as devices, each with a media player, a dimmable light or both, suggested from its room's devices (any other room's work too)
- an optional presence gate: if the sensor says nobody is there when an alarm would start, it does not ring
- a sound folder per clock: pick its files, or random (never the same twice in a row)
- reminders: ring at their time without a fade, with any light (it need not dim), optionally blinking, and the light put back afterwards
- any number of alarms per clock, each with its own weekdays, sound, lead times, volumes, light levels and snooze
- a dashboard card for daily use: times, days, on/off, skip, stop and snooze
- skip days off: public holidays, and the days of a calendar you choose (vacation, sick days; all-day events only by default), per alarm; skip the next *n* occurrences
- your own sounds: any audio file from the media browser, or a sound folder per clock
- falling-asleep sounds that fade out
- voice control in German and English through sentence triggers, so it works with Speech-to-Phrase

## Screenshots

<!-- Taken in an English UI (Profile → Language). Files go in docs/screenshots/; uncomment each line
     once its file is committed, so GitHub never shows a broken image.
![The card: alarms sorted by time, days, on/off, skip; quick settings open on one alarm](docs/screenshots/card.png)
![Setting up a clock: player, light and presence sensor suggested from the room](docs/screenshots/setup-devices.png)
![An alarm's settings: kind, days, sounds, lead times, volumes and light levels](docs/screenshots/alarm-form.png)
-->

## Installation

In Home Assistant's **Marketplace** (HACS): *⋮ → Add from link*, enter this repository's URL with the
type *Integration*, install **Gentle Wake** and restart Home Assistant. Without the Marketplace: copy
`custom_components/gentle_wake` into your `config/custom_components/` and restart.

Then *Settings → Devices & services → Add integration → Gentle Wake*: give the clock a name, pick its
room, then a media player, a dimmable light or both, and optionally a presence sensor. The room's
devices are offered first; *Show devices from all areas* lists every one. *Reconfigure* changes these
later. An unavailable presence sensor counts as present, so a broken sensor never silences an alarm. Add alarms from
the clock's entry (*Add alarm*) or the card; the clock's options hold the defaults for new alarms and the
sleep sounds.

## Card

The integration loads its card on every dashboard by itself; there is no resource to add. A dashboard
that was open during the install does not know the card yet and shows a configuration error: use
*⋮ → Reload resources*, or reload the page. In a
dashboard: *Add card → Gentle Wake*, then pick the clock. It shows the clock's alarms with their next
ring, sorted by time, and lets you change the time, the days and the name, the sound and the lead times (under *Settings*), switch an alarm on or off, skip its next
occurrence, add and delete alarms, and stop or snooze one that is ringing. Defaults, sounds, lead times
and volumes stay in the integration's settings.

## Sounds

Any audio file from the media browser works, including your own uploads (*Media → My media*). Or give
a clock a **sound folder** in its settings (a folder in your media directory, such as `wecker/natur`):
its files then become the choices for the wake-up and sleep sounds, plus *Random*, which never plays
the same file twice in a row. On a player that can seek, the wake-up and sleep sounds start at a random
point each time. Bundled nature sounds are planned; until then, an alarm without a sound wakes you with
light only.

## Related

[hass-wake-alarm](https://github.com/scootaash/hass-wake-alarm) by scootaash is a sunrise alarm
built around music: playlists and favourites on Sonos and other players, phone notifications with
Snooze/Dismiss, presence and condition gates. Gentle Wake is built around local sounds and voice:
several alarms per clock, nature sounds on players that do not repeat (such as the Voice PE), sleep
sounds, and voice control that works with Speech-to-Phrase. The two cannot share a name: this
integration was called "Wake Alarm" (`wake_alarm`) until 2026-12-16, the same domain as theirs.

## License

Code: MIT. Bundled audio files, once there are any, will keep their own licences, listed in `SOUNDS.md`.

## Voice

Sentences are registered in Home Assistant's language (German or English, otherwise English) and
answered by the alarm clock in the voice satellite's room. Without a room, questions cover every clock;
changes need the room, unless there is only one clock.

| German | English |
|---|---|
| Weck mich [morgen / werktags / am Wochenende / täglich / montags …] um 6 Uhr 30 | Wake me up [tomorrow / on weekdays / …] at 6 30 |
| Schalte den Wecker um 6 Uhr 30 an / aus | Turn on / off the alarm at 6 30 |
| Lösch den Wecker um 6 Uhr 30 | Delete the alarm at 6 30 |
| Überspring den nächsten Wecker | Skip the next alarm |
| Überspring den Wecker um 6 Uhr 30 die nächsten drei Male | Skip the alarm at 6 30 the next three times |
| Wann klingelt mein Wecker? Welche Wecker sind gestellt? | When does my alarm ring? Which alarms are set? |
| Wecker aus, Ich bin wach / Schlummern, Noch ein paar Minuten | Stop the alarm, I am awake / Snooze, A few more minutes |
| Schlafgeräusche an / aus | Sleep sounds on / off |

**Speech-to-Phrase** trains on these sentences by itself, but it needs word lists for the numbers in
them. Copy [`examples/speech-to-phrase/<language>/sentences.yaml`](examples/speech-to-phrase) to
`/share/speech-to-phrase/custom_sentences/<language>/sentences.yaml` and restart Speech-to-Phrase. If you
already have lists named `stunde`/`minute` (or `hour`/`minute`), merge them rather than replace them.

Sentence triggers are global: if you have automations of your own that use the same sentences, disable
them, or two answers will compete.
