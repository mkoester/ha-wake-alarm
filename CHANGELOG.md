# Changelog

## 0.1.0

The first release.

- **Alarm clocks as devices**, each with a media player, a dimmable light or both, suggested from its
  room's devices (devices from any other room work too), and any number of alarms per clock.
- **A gentle wake-up:** the light fades in from its lowest step to a chosen level and the sound ramps up
  before the alarm time; then a real alarm rings until you stop or snooze it. Light levels, volumes, lead
  times, escalation, snooze length and limit, and auto-off are set per alarm, with defaults per clock.
- **Days off:** skip public holidays and the days of one or more calendars (vacation, sick days; all-day
  events only by default), per alarm. Skip the next *n* occurrences.
- **Reminders:** ring at their time without a fade, with any light (it need not dim), optionally blinking,
  and the light restored afterwards.
- **Sounds:** your own files from the media browser, or a sound folder per clock with a random pick that
  never repeats. Falling-asleep sounds that fade out.
- **Presence gate:** if a sensor says nobody is there when an alarm would start, it does not ring.
  Unavailable counts as present.
- **Voice control** in German and English through sentence triggers, so it works with Speech-to-Phrase.
- **A dashboard card**, served by the integration: alarms sorted by time, times in Home Assistant's 12- or
  24-hour format, days, on/off, skip, stop and snooze, and quick settings for sound and lead times.
