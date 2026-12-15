# Wake Alarm for Home Assistant

**Status: in development, not usable yet.** See [docs/design.md](docs/design.md) for the plan.

Alarm clocks for Home Assistant that wake you gently: a dimmable light fades in and a nature sound
ramps up during the minutes before the alarm time, then a real alarm rings until you stop or snooze it.

- one alarm clock per room, with a media player and an optional dimmable light, suggested from the room's devices
- any number of alarms per clock, each with its own weekdays, sound, lead times, volumes and snooze
- skip public holidays, skip the next *n* occurrences
- your own sounds from the media browser, or the bundled ones
- falling-asleep sounds that fade out
- voice control in German and English through sentence triggers, so it works with Speech-to-Phrase

## License

Code: MIT. Bundled audio files keep their own licences, listed in `SOUNDS.md`.
