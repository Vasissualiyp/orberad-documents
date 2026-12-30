"""The plugin's settings: their schema and a reader that falls back to the defaults.

Everything that picks a source or a folder, widens what agents get, or raises how much may leave
the machine is read from the config files alone; the web page shows it read only and refuses it.
"""

from __future__ import annotations

import copy
import logging
import os
import re
from collections.abc import Callable, Mapping
from typing import Any

from agentctl_core.kernel.contrib import SettingsSchema

MB = 1024 * 1024


def _file_only(rule: dict[str, Any]) -> dict[str, Any]:
    return {**rule, "x-file-only": True}


def _integer(low: int, high: int, default: int, description: str) -> dict[str, Any]:
    return {
        "type": "integer",
        "minimum": low,
        "maximum": high,
        "default": default,
        "description": description,
    }


SCHEMA: dict[str, Any] = {
    "type": "object",
    "title": "Documents",
    "additionalProperties": False,
    "properties": {
        "source": _file_only(
            {
                "type": "string",
                "default": "",
                "pattern": "^([a-z][a-z0-9-]{0,39})?$",
                "description": "Document source to use: 'bridge' for your assistant. Empty: off.",
            }
        ),
        "out_dirs": _file_only(
            {
                "type": "array",
                "items": {"type": "string"},
                "default": [],
                "maxItems": 20,
                "description": "Extra folders of this machine from which agent files may be filed.",
            }
        ),
        "agent_tools": _file_only(
            {
                "type": "boolean",
                "default": False,
                "description": "Let agents search and read every document.",
            }
        ),
        "attach_max_mb": _file_only(_integer(1, 100, 25, "Largest file given to an agent, in MB.")),
        "send_max_mb": _file_only(
            _integer(1, 200, 50, "Largest file filed into the archive, in MB.")
        ),
        "agent_text_chars": _file_only(
            _integer(500, 60000, 12000, "Characters of text one tool call answers.")
        ),
        "thumb_cache_mb": {
            **_integer(0, 1000, 100, "Room for cached thumbnails, in MB."),
            "x-restart": True,
        },
    },
}


def contribution() -> SettingsSchema:
    return SettingsSchema(owner="documents", scope="server", schema=SCHEMA)


def _valid(value: Any, rule: Mapping[str, Any]) -> bool:
    kind = rule["type"]
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return False
        return rule["minimum"] <= value <= rule["maximum"]
    if kind == "string":
        return isinstance(value, str) and re.fullmatch(rule["pattern"], value) is not None
    return (
        isinstance(value, list)
        and len(value) <= rule["maxItems"]
        and all(isinstance(item, str) for item in value)
    )


def _folders(values: list[str]) -> list[str]:
    expanded = (os.path.expanduser(v) for v in values if "\0" not in v)
    return [path for path in expanded if os.path.isabs(path)]


class Settings:
    """`files` gives the plugin's section of the config files (not the page's overlay)."""

    def __init__(
        self,
        view: Any,
        files: Callable[[], Mapping[str, Any]],
        log: logging.Logger | None = None,
    ) -> None:
        self._view, self._files = view, files
        self._log = log or logging.getLogger("actl.documents")
        self._warned: set[str] = set()

    def get(self, key: str) -> Any:
        rule = SCHEMA["properties"][key]
        source = self._files() if rule.get("x-file-only") else self._view
        value = source.get(key)
        if value is None:
            return copy.deepcopy(rule["default"])
        if not _valid(value, rule):
            if key not in self._warned:
                self._warned.add(key)
                self._log.warning("setting %s has the wrong form, using the default", key)
            return copy.deepcopy(rule["default"])
        return _folders(value) if key == "out_dirs" else value

    def values(self) -> dict[str, Any]:
        return {key: self.get(key) for key in SCHEMA["properties"]}
