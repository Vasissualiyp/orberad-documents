"""The node operation `documents.file`: what the machine of an agent does with a file of it.

Everything is decided here, against this machine's record of the agent and this machine's
settings; the request only names the agent and the path.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Mapping
from typing import Any

from agentctl_core.hosts import protocol
from agentctl_core.kernel.errors import Refused
from agentctl_core.model import ids
from agentctl_core.model.records import RecordStore

from . import sendpolicy
from .settings import MB

OP = "documents.file"
CHUNK = 3 * MB  # one read; its base64 fits core's answer limit
MAX_PATHS = 20


def subject(paths: Any, own: str, ref: str) -> sendpolicy.Subject:
    """The agent as this machine knows it; Refused when it does not."""
    host, key = ids.parse_ref(ref) if isinstance(ref, str) else (None, "")
    record = None
    if host == own and ids.valid_key(key):
        record = RecordStore(paths, host=own).get(key)
    if record is None:
        raise Refused("not_found", "no such agent")
    return sendpolicy.Subject(key, record.cwd or "", str(paths.state_dir))


def limits(settings: Any) -> dict[str, Any]:
    """What the send policy takes from the settings of this machine."""
    return {"max_bytes": settings.get("send_max_mb") * MB, "out_dirs": settings.get("out_dirs")}


def check_paths(who: sendpolicy.Subject, paths: list[str], settings: Any) -> dict[str, dict]:
    found = limits(settings)
    return {path: sendpolicy.check(who, path, **found) for path in paths[:MAX_PATHS]}


def open_file(who: sendpolicy.Subject, path: str, settings: Any) -> tuple[int, dict]:
    """(descriptor, info) of an accepted file; Refused("bad_request", <constant text>)."""
    try:
        return sendpolicy.open_checked(who, path, **limits(settings))
    except sendpolicy.Refused as refusal:
        raise Refused("bad_request", refusal.args[0]) from None
    except OSError:
        raise Refused("bad_request", sendpolicy.R_NOTREG) from None


def hash_file(who: sendpolicy.Subject, path: str, settings: Any) -> dict:
    try:
        fd, info = open_file(who, path, settings)
    except Refused as refusal:
        return {"ok": False, "why": str(refusal)}
    try:
        return {
            "ok": True,
            "name": info["name"],
            "bytes": info["bytes"],
            "mime": info["mime"],
            "sha256": sendpolicy.sha256_fd(fd),
        }
    finally:
        os.close(fd)


def read_piece(  # noqa: PLR0917 - the fields of one read request
    who: sendpolicy.Subject, path: str, offset: int, length: int, size: int, settings: Any
) -> bytes:
    fd, info = open_file(who, path, settings)
    try:
        if info["bytes"] != size:
            raise Refused("bad_request", sendpolicy.R_NOTREG)
        return sendpolicy.read_at(fd, offset, length, size)
    except sendpolicy.Refused as refusal:
        raise Refused("bad_request", refusal.args[0]) from None
    finally:
        os.close(fd)


def _integer(payload: Mapping[str, Any], key: str, low: int, high: int) -> int:
    value = payload.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise Refused("bad_request", f"bad {key}")
    return value


def _path(value: Any) -> str:
    if not isinstance(value, str):
        raise Refused("bad_request", "bad path")
    return value


def handle(payload: dict, *, paths: Any, own: str, settings: Any) -> dict:
    actor = protocol.actor_from(payload)
    mode = payload.get("mode")
    if mode not in ("check", "hash", "read"):
        raise Refused("bad_request", "bad mode")
    if mode == "check" and actor.role != "owner":
        raise Refused("denied", "only the owner can look at files")
    if mode != "check" and not actor.human:
        raise Refused("denied", "only a person can file documents")
    who = subject(paths, own, payload.get("ref"))
    if mode == "check":
        wanted = payload.get("paths")
        if not isinstance(wanted, list) or not 0 < len(wanted) <= MAX_PATHS:
            raise Refused("bad_request", "bad paths")
        return {"paths": check_paths(who, [_path(p) for p in wanted], settings)}
    path = _path(payload.get("path"))
    if mode == "hash":
        return {"info": hash_file(who, path, settings)}
    size = _integer(payload, "size", 0, settings.get("send_max_mb") * MB)
    offset = _integer(payload, "offset", 0, size)
    length = _integer(payload, "length", 1, CHUNK)
    data = read_piece(who, path, offset, length, size, settings)
    return {"data": base64.b64encode(data).decode("ascii"), "size": size}
