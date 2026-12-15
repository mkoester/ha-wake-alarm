"""Download the bundled sounds into Home Assistant's media directory, once."""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .sounds import FOLDER, Catalogue, Sound, missing, parse_catalogue, pick
from .sounds import media_item as _media_item

_LOGGER = logging.getLogger(__name__)
CATALOGUE = Path(__file__).with_name("sounds.json")
_CHUNK = 1 << 20


def _sizes(directory: Path) -> dict[str, int]:
    if not directory.is_dir():
        return {}
    return {p.name: p.stat().st_size for p in directory.iterdir() if p.is_file()}


class BundledSounds:
    """Which bundled sounds are on disk, and getting the missing ones there."""

    def __init__(self, hass: HomeAssistant, catalogue: Catalogue, media_key: str | None, directory: Path | None) -> None:
        self.hass = hass
        self.catalogue = catalogue
        self.media_key = media_key
        self.directory = directory
        self.available: list[Sound] = []

    @classmethod
    async def create(cls, hass: HomeAssistant) -> BundledSounds:
        catalogue = parse_catalogue(await hass.async_add_executor_job(CATALOGUE.read_text))
        dirs = hass.config.media_dirs
        key = "local" if "local" in dirs else next(iter(dirs), None)
        return cls(hass, catalogue, key, Path(dirs[key]) / FOLDER if key else None)

    async def async_ensure(self) -> None:
        """Download what is missing; afterwards `available` lists what is usable."""
        if self.directory is None:
            _LOGGER.warning("No media directory configured: bundled sounds are not available")
            return
        sizes = await self.hass.async_add_executor_job(_sizes, self.directory)
        todo = missing(self.catalogue, sizes)
        self.available = [s for s in self.catalogue.sounds if s not in todo]
        for sound in todo:
            if await self._download(sound):
                self.available.append(sound)

    async def _download(self, sound: Sound) -> bool:
        assert self.directory is not None
        target = self.directory / sound.file
        part = target.with_name(target.name + ".part")
        url = self.catalogue.url(sound)
        _LOGGER.info("Downloading %s", url)
        digest = hashlib.sha256()
        session = async_get_clientsession(self.hass)
        try:
            await self.hass.async_add_executor_job(lambda: self.directory.mkdir(parents=True, exist_ok=True))
            out = await self.hass.async_add_executor_job(part.open, "wb")
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=None, sock_read=60)) as resp:
                    resp.raise_for_status()
                    async for chunk in resp.content.iter_chunked(_CHUNK):
                        digest.update(chunk)
                        await self.hass.async_add_executor_job(out.write, chunk)
            finally:
                await self.hass.async_add_executor_job(out.close)
            if digest.hexdigest() != sound.sha256:
                _LOGGER.error("%s: checksum mismatch, discarded", url)
                await self.hass.async_add_executor_job(part.unlink)
                return False
            await self.hass.async_add_executor_job(os.replace, part, target)
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            _LOGGER.warning("%s: download failed, will retry at the next start: %s", url, err)
            await self.hass.async_add_executor_job(lambda: part.unlink(missing_ok=True))
            return False
        return True

    def choose(self, kind: str, last: str | None, fraction: float) -> tuple[dict[str, Any] | None, str | None]:
        """A media item for a bundled sound of `kind`, and its file name; (None, None) if none is there."""
        sound = pick(self.available, kind, last, fraction)
        if sound is None or self.media_key is None:
            return None, None
        return _media_item(self.media_key, sound.file), sound.file
