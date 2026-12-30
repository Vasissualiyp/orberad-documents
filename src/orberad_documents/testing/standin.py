"""An in-process stand-in for the service `command-bridge.client` 1.0, over `fake_docs`.

For use until the bridge plugin ships its testing helpers. Freshness is not emulated: every call
reaches the fake, and a failed call with a `ttl` serves the last good answer as stale.
ORBERAD_CONTRIB entry: `orberad_documents.testing.standin:STANDIN`.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

STATE_ENV = "ORBERAD_DOCUMENTS_STANDIN_STATE"
AREA = "docs"
_NO_STALE = ("forbidden", "not_found", "usage", "unsupported")


class FakeError(Exception):
    """What the fake area raises for an error answer."""

    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message)
        self.kind, self.message = kind, message


class Error(Exception):
    """The shape of the bridge's client error."""

    def __init__(self, kind: str, message: str = "", *, stale: dict | None = None) -> None:
        super().__init__(message)
        self.kind, self.message, self.stale = kind, message, stale


class StandinClient:
    Error = Error

    def __init__(self, state_dir: Path | str | None = None) -> None:
        self._state = Path(state_dir) if state_dir else None
        self._modes: dict[str, str] = {}
        self._hidden: set[str] = set()
        self._cache: dict[str, tuple[str, dict]] = {}
        self.calls: list[tuple[str, dict, dict]] = []  # (verb, params, keyword arguments)

    @property
    def state_dir(self) -> Path:
        if self._state is None:
            self._state = Path(os.environ.get(STATE_ENV) or tempfile.mkdtemp())
        return self._state

    def mode(self, verb: str, mode: str) -> None:
        """`ok`, `fail:<kind>` or `slow:<seconds>`; the verb "*" means every verb."""
        self._modes[verb] = mode

    def hide(self, *verbs: str) -> None:
        """Verbs that `describe` no longer lists."""
        self._hidden.update(verbs)

    def _apply_mode(self, verb: str) -> None:
        kind, _, arg = self._modes.get(verb, self._modes.get("*", "ok")).partition(":")
        if kind == "fail":
            raise Error(arg, f"stand-in failure: {arg}")
        if kind == "slow":
            time.sleep(float(arg))

    def _run(self, verb: str, request: dict, upload: bytes | None = None) -> Any:
        from . import fake_docs  # here: fake_docs takes FakeError from this module

        if not self.supports(verb):
            self._apply_mode("describe")
            raise Error("unsupported", "not offered")
        self._apply_mode(verb)
        try:
            return fake_docs.handle(verb.partition(".")[2], request, upload, state=self.state_dir)
        except fake_docs.FakeError as error:
            raise Error(error.kind, getattr(error, "message", str(error))) from None

    def call(self, verb: str, params: dict | None = None, **kwargs: Any) -> dict:
        params = params or {}
        self.calls.append((verb, params, kwargs))
        key = f"{verb} {json.dumps(params, sort_keys=True, separators=(',', ':'))}"
        ttl = kwargs.get("ttl")
        try:
            answer = self._run(verb, {"params": params, "write": bool(kwargs.get("write"))})
        except Error as error:
            if not ttl or key not in self._cache or error.kind in _NO_STALE:
                raise
            since, old = self._cache[key]
            return {**old, "stale": {"since": since, "error": error.kind}}
        if ttl:
            self._cache[key] = (str(answer.get("as_of", "")), answer)
        return answer

    def fetch(
        self, verb: str, params: dict | None, *, out: Path, max_bytes: int, **kwargs: Any
    ) -> dict:
        params = params or {}
        self.calls.append((verb, params, {"max_bytes": max_bytes, **kwargs}))
        envelope, body = self._run(verb, {"params": params})
        if len(body) > max_bytes:
            raise Error("upstream", "file too large")
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
        return {**envelope, "bytes": len(body)}

    def push(self, verb: str, params: dict | None, path: Path, **kwargs: Any) -> dict:
        params = params or {}
        self.calls.append((verb, params, kwargs))
        body = Path(path).read_bytes()
        return self._run(verb, {"params": params, "write": True, "bytes": len(body)}, body)

    def describe(self, *, refresh: bool = False) -> dict:
        from . import fake_docs

        self._apply_mode("describe")
        verbs = {
            f"{AREA}.{name}": entry
            for name, entry in fake_docs.VERBS.items()
            if f"{AREA}.{name}" not in self._hidden
        }
        return {"ok": True, "contract": "1.0", "verbs": verbs, "areas": {AREA: "1.0"}}

    def available(self, area: str | None = None) -> bool:
        try:
            areas = self.describe()["areas"]
        except Error:
            return False
        return area is None or area in areas

    def supports(self, verb: str) -> bool:
        return self.available() and verb in self.describe()["verbs"]

    def invalidate(self, area: str | None = None) -> None:
        for key in list(self._cache):
            if area is None or key.startswith(f"{area}."):
                del self._cache[key]

    def cached(self, prefix: str) -> list[tuple[str, dict]]:
        return [(k, v[1]) for k, v in reversed(self._cache.items()) if k.startswith(prefix)]

    def status(self) -> dict:
        ok = self.available()
        return {"configured": True, "ok": ok, "areas": {AREA: "1.0"} if ok else {}, "error": ""}


class StandinBridge:
    """Contributor that provides the stand-in as `command-bridge.client`."""

    id = "command-bridge-standin"
    owner = "command-bridge"
    requires: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    def register(self, api: Any) -> None:
        api.services.provide("command-bridge.client", StandinClient(), version="1.0")


STANDIN = StandinBridge()
