#!/usr/bin/env python3
"""Write the sound catalogue and SOUNDS.md from sounds/metadata.json and the rendered files.

    scripts/sounds_catalogue.py --files DIR

DIR holds the rendered files named as in metadata.json. Hashes and sizes come from them;
the files themselves go onto the GitHub release, never into git. A metadata entry without
a file is left out of the catalogue and reported, so the catalogue never names a file the
release lacks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
METADATA = ROOT / "sounds" / "metadata.json"
CATALOGUE = ROOT / "custom_components" / "gentle_wake" / "sounds.json"
SOUNDS_MD = ROOT / "SOUNDS.md"


def catalogue(meta: dict, files: dict[str, tuple[str, int]]) -> dict:
    """Metadata + {file: (sha256, size)} → the catalogue the integration reads."""
    return {
        "base_url": meta["base_url"],
        "sounds": [
            {"file": s["file"], "kind": s["kind"], "sha256": files[s["file"]][0], "size": files[s["file"]][1]}
            for s in meta["sounds"]
            if s["file"] in files
        ],
    }


def sounds_md(meta: dict, files: dict[str, tuple[str, int]]) -> str:
    lines = [
        "# Bundled sounds",
        "",
        "Downloaded on first use from the `sounds-v1` release into the `gentle_wake` folder of the media",
        "directory. Each file keeps its own licence; the code is MIT.",
        "",
        "| File | Sound | Source | Author | Licence | Changes |",
        "|---|---|---|---|---|---|",
    ]
    for s in meta["sounds"]:
        if s["file"] not in files:
            continue
        src, lic = s["source"], s["license"]
        title = f"[{src['title']}]({src['url']})" if src["url"] else src["title"]
        lines.append(
            f"| `{s['file']}` | {s['title']} | {title} | {src['author']} | [{lic['name']}]({lic['url']}) | {s['changes'] or ''} |"
        )
    return "\n".join(lines) + "\n"


def _hash(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest(), path.stat().st_size


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--files", type=Path, required=True, help="folder with the rendered sound files")
    args = parser.parse_args()
    meta = json.loads(METADATA.read_text())
    files = {s["file"]: _hash(args.files / s["file"]) for s in meta["sounds"] if (args.files / s["file"]).is_file()}
    for s in meta["sounds"]:
        if s["file"] not in files:
            print(f"missing, left out: {s['file']}", file=sys.stderr)
    CATALOGUE.write_text(json.dumps(catalogue(meta, files), indent=2) + "\n")
    SOUNDS_MD.write_text(sounds_md(meta, files))
    print(f"{len(files)} sounds → {CATALOGUE.relative_to(ROOT)}, {SOUNDS_MD.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
