# Wake Alarm for Home Assistant

**Status: first release, not yet run on real hardware by anyone but its author.** Design: [docs/design.md](docs/design.md).

Alarm clocks for Home Assistant that wake you gently: a dimmable light fades in and a nature sound
ramps up during the minutes before the alarm time, then a real alarm rings until you stop or snooze it.

> **Use at your own risk.** An alarm can fail to ring: Home Assistant may be restarting, updating or
> down, a speaker may be offline, a network or download may fail, and this software has bugs. The
> authors accept no responsibility for missed alarms or anything that follows from them (see the
> [licence](LICENSE)). Where waking up matters, keep an independent alarm as a backup.

- one alarm clock per room, with a media player and an optional dimmable light, suggested from the room's devices
- any number of alarms per clock, each with its own weekdays, sound, lead times, volumes and snooze
- skip public holidays, skip the next *n* occurrences
- your own sounds from the media browser, or the bundled ones
- falling-asleep sounds that fade out
- voice control in German and English through sentence triggers, so it works with Speech-to-Phrase

## Installation

In HACS: *⋮ → Custom repositories*, add this repository as an *Integration*, install **Wake Alarm**
and restart Home Assistant. Without HACS: copy `custom_components/wake_alarm` into your
`config/custom_components/` and restart.

Then *Settings → Devices & services → Add integration → Wake Alarm*: pick a room, its media player and
optionally a dimmable light. Add alarms from the clock's entry (*Add alarm*); its options hold the
defaults for new alarms and the sleep sounds.

## Sounds

Leave a sound field empty to use the bundled sounds ([SOUNDS.md](SOUNDS.md)): on first start they are
downloaded from this repository's `sounds-v1` release into `wake_alarm/` in your media folder, about
55 MB per nature sound. Any audio file from the media browser works too, including your own uploads
(*Media → My media*). On a player that can seek, the wake-up and sleep sounds start at a random
point each time.

## License

Code: MIT. Bundled audio files keep their own licences, listed in `SOUNDS.md`.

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
