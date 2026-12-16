# Releases

How Gentle Wake is versioned and released. The general flow (branches, merge, tag, bump) follows the
maintainer's usual one; this file holds what is specific to a Home Assistant integration installed
through HACS (the Marketplace).

## Current status

- **Version:** `develop` carries 0.1.1 (in `custom_components/gentle_wake/manifest.json` and
  `pyproject.toml`; `tests/test_version.py` fails if they differ). Released: **v0.1.0** (2026-12-16).
- **HACS default list:** not submitted yet. Until it is, users add the repo as a custom repository.
- **Branches:** `main` is what users get, `develop` carries the next version. The default branch on
  GitHub must stay `main`: HACS installs the default branch while a repo has no release, and the README
  and HACS link to it.

## How HACS sees versions

- **HACS offers GitHub *releases* as versions, not bare tags.** A tag without a release is invisible to
  it. With at least one release, HACS installs the newest release; before the first one it installs the
  default branch.
- **Every release counts**, whatever its tag. A release that is not code (see *Sounds* below) would be
  offered as a version of the integration.
- **The card's URL carries the manifest version** (`gentle-wake-card.js?v=<version>`). A release with a
  new version therefore reaches open dashboards without *Reload resources*; installs of the same version
  (a branch, a redownload) still need it.

## Releasing version X

The version `develop` carries is X. Nothing below is pushed or uploaded until the last two steps, so the
local part can be undone.

1. All work for X is committed on `develop`, the suite is green
   (`.venv/bin/python -m pytest -q` and `node --test 'tests/js/*.test.mjs'`), and `CHANGELOG.md` has
   a `## X` section.
2. `git fetch`, then on `main`: `git status -sb` shows nothing behind `origin/main`.
3. `git merge --no-ff develop -m "Release vX (merge develop)"` on `main`.
4. Tag the merge commit: `git tag vX` (lightweight, like the maintainer's other projects).
5. Back on `develop`, bump the patch in both version files and commit `version bump (vX+1)`.
6. Push: `git push origin main develop --tags`.
7. **Wait until both workflows (`tests`, `validate`) are green on the tagged commit**
   (`gh run list --commit $(git rev-parse vX)`). The HACS default list requires a release created after
   the validation passed (its PR template), and a red run means the release is not ready.
8. Create the GitHub release from the tag, with that version's changelog section as notes:
   `gh release create vX --title vX --notes-file <(sed -n '/^## X$/,/^## /{/^## /!p}' CHANGELOG.md)`.

Below 1.0, a build handed over for testing may bump the patch too.

## Sounds (open decision)

`AGENTS.md` plans bundled sounds as assets of a separate `sounds-v1` GitHub release. **That release would
show up in HACS as a version of the integration**, see above. Before releasing sounds, pick one of:
attach them to a code release (and point `base_url` at it), mark the sounds release as a pre-release
(hidden unless a user enables beta versions), or host them in a separate repository.
