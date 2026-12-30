"""The one object every part of the plugin reaches the program through. Building it writes
nothing and runs nothing."""

from __future__ import annotations

from typing import Any

from orberad.kernel import config
from orberad.kernel.types import Event

from . import sources
from .archive import Archive
from .bridge import BridgeSource
from .links import Links
from .settings import MB, Settings
from .stage import Stage, ThumbCache

_current: Runtime | None = None


def current() -> Runtime:
    """The Runtime of this process."""
    if _current is None:
        raise RuntimeError("documents is not booted")
    return _current


class Runtime:
    """One per boot; creating it also makes it current()."""

    def __init__(self, api: Any) -> None:
        global _current  # noqa: PLW0603 - one plugin instance per process
        self._api = api
        self.log = api.log
        self.clock = api.clock
        self.paths = api.paths
        self.booted: Any | None = None
        self.settings = Settings(api.settings, self._file_section, api.log)
        cache = api.paths.cache_dir / "plugins" / "documents"
        self.links = Links(api.store("links"), api.clock)
        self.stage = Stage(cache / "stage")
        self.thumbs = ThumbCache(cache / "thumbs", self.settings.get("thumb_cache_mb") * MB)
        self.archive = Archive(
            sources=self.sources,
            settings=self.settings.values,
            links=self.links,
            stage=self.stage,
            thumbs=self.thumbs,
        )
        sources.define(api.points)
        api.points.contribute(sources.POINT, BridgeSource(self._bridge, self._bridge_outdated))
        api.on_ready(self._ready)
        _current = self

    def _ready(self, booted: Any) -> None:
        self.booted = booted

    def _file_section(self) -> Any:
        if self.booted is None:
            return config.load(self.paths).section("plugins.documents")
        return self.booted.config.section("plugins.documents")

    def service(self, name: str, spec: str = "") -> Any | None:
        return None if self.booted is None else self.booted.services.get(name, spec)

    def _bridge(self) -> Any | None:
        # 1.1: a verb's own switches (`original`), `context_source` of `fetch` and `push`
        return self.service("command-bridge.client", ">=1.1,<2")

    def _bridge_outdated(self) -> bool:
        return self.service("command-bridge.client", "<1.1") is not None

    def backend(self) -> Any | None:
        return self.service("core.backend", ">=1,<2")

    def sources(self) -> tuple[Any, ...]:
        if self.booted is None:
            return ()
        return self.booted.points.items(sources.POINT)

    def journal(self, name: str, data: dict[str, Any], ref: str | None = None) -> None:
        """An event of the plugin. The data holds ids and numbers only."""
        event = Event(name=name, scope=ref, origin="plugin:documents", data=data)
        try:
            self._api.journal().append(event)
        except (OSError, ValueError) as error:
            # The change itself is done; losing the live update is not a failure of it.
            self.log.warning("could not record the event %s: %s", name, type(error).__name__)

    def links_changed(self, rev: int, ref: str) -> None:
        self.journal("documents.links", {"rev": rev, "refs": [ref]})
