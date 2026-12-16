"""The version lives in two files; a release bumps both (RELEASE.md)."""

import json
from pathlib import Path
import tomllib

ROOT = Path(__file__).parent.parent


def test_manifest_and_pyproject_carry_the_same_version():
    manifest = json.loads((ROOT / "custom_components/gentle_wake/manifest.json").read_text())["version"]
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert manifest == pyproject
