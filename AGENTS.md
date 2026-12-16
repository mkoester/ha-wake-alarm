# ha-gentle-wake

A Home Assistant custom integration (domain `gentle_wake`): alarm clocks per room that fade a light in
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

- **A timer callback is passed the time it was scheduled for, not now.** Use `dt_util.now()` in
  `_async_timer`: a late timer (after downtime, or one armed for midnight) would otherwise miss the
  occurrences it slept through.

## Testing gotchas

- The tests run on the Home Assistant release that `pytest-homeassistant-custom-component` ships,
  which lags the current one (2026.10.4 when 2026.12 was current). Both use `probatio` in place of
  `voluptuous`.
- `conversation` is a dependency, so the tests need its packages (`hassil`, `home-assistant-intents`,
  `gazetteer-matcher`, pinned in `requirements-test.txt` from its manifest). They also need the
  `homeassistant` core component set up, which `tests/conftest.py` does; without it, conversation
  fails with `KeyError: 'homeassistant.exposed_entities'`.
- Under `freezer`, the loop clock follows the frozen time, so `async_fire_time_changed` also wakes
  the runner's `asyncio.wait_for`. Runners are background tasks, which `async_block_till_done` does not
  wait for: use the `settle` helper in `tests/test_ringing.py`.
- Home Assistant reports timestamp states in UTC: compare against `utc(...)`, not local ISO strings.
- `pytest -p no:logging` breaks the harness's `caplog` ("recursive dependency").
- **The card has no test of its own,** only its pure helpers (`gentle-wake-lib.js`, `node --test`): the HA
  frontend is not in the test environment. To check what it renders, copy both `frontend/*.js` files to
  `$TMPDIR` and import the card in Node with stand-ins: a `HTMLElement` class whose `attachShadow` returns
  an object with `innerHTML` and `querySelectorAll()`, a `customElements` map, `globalThis.window`, and a
  `hass` with `language`, `locale`, `config.time_zone`, `entities`, `states` and an async `callService`
  returning `{response}`. Then call `setConfig`, set `hass`, and read `shadowRoot.innerHTML`. Its first real
  run is in a browser, after *Reload resources*.
- **Work happens on `develop`** since v0.1.0; `main` is what users install (RELEASE.md).

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
node --test 'tests/js/*.test.mjs'   # the card's helpers; a bare directory argument fails on Node 24
```

## Releases

**Read [RELEASE.md](RELEASE.md) before any release:** branches (`main` for users, `develop` for the next
version), the release steps, and how HACS turns GitHub releases into versions.

- **Sounds** are assets of their own release, `sounds-v1`, never in git (`sounds/*.mp3` is ignored).
  **Open decision first** (RELEASE.md § Sounds): HACS would offer a `sounds-v1` release as a version.
  Put the rendered files in `sounds/`, run `scripts/sounds_catalogue.py --files sounds` (writes
  `sounds.json` with hashes and `SOUNDS.md`), commit both, then
  `gh release create sounds-v1 sounds/*.mp3 --notes-file SOUNDS.md`. Changed files need a new tag
  (`sounds-v2`) and `base_url` in `sounds/metadata.json`, because installed versions pin the old hashes.
- **Code**: the steps in RELEASE.md. The version is in `manifest.json` and `pyproject.toml`;
  `tests/test_version.py` keeps them equal. Each release needs a `## X` section in `CHANGELOG.md`.
