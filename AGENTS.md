# ha-wake-alarm

A Home Assistant custom integration (domain `wake_alarm`): alarm clocks per room that fade a light in
and ramp a sound up before the alarm time, then ring with snooze. Also falling-asleep sounds. The design
and the phase plan are in [docs/design.md](docs/design.md); read it before adding a feature.

This repo will become public and is installed through HACS. Keep tracked files free of machine names,
home paths, LAN addresses, private hostnames, real entity ids from one installation and links into
private repos. Notes on how it is deployed at home belong in that homelab's own docs, not here.

## Rules

- **Pure functions with unit tests, side effects at the edges.** `schedule.py` and `ramp.py` import
  nothing from Home Assistant and read no clock: `now` is an argument. Entities, the coordinator and the
  ring sequence call them.
- **Datetimes are aware and compared as instants.** Python compares two datetimes that share one tzinfo
  by wall time, ignoring their offsets; `schedule.ring_time` round-trips through UTC for that reason.
- **Voice sentences are conversation sentence triggers** registered through
  `helpers.trigger.async_initialize_triggers`, never `custom_sentences` + intents: Speech-to-Phrase
  trains only on what `conversation/sentences/list` returns, which is the trigger sentences.
- **Audio files keep their own licence**, recorded in `SOUNDS.md` with attribution. Only CC0, CC BY or
  CC BY-SA material, or our own synthesis, is bundled.
- **The suite must be able to fail:** run a new test against a broken version of the code once.
- Dependencies are added when a feature needs them. `holidays` is required as `>=` the version
  the Workday integration pins in the oldest supported Home Assistant (0.106 in 2026.10, 0.109 in
  2026.12), never `==`: an exact pin would clash with Workday's on every other release.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
```
