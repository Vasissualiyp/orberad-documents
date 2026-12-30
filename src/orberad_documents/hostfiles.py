"""The files of an agent, on this machine or another: what may be filed, and fetching it."""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from orberad.kernel.errors import OrberadError
from orberad.model.codec import to_dict

from . import nodeop, sendpolicy
from .model import DocError, plain

CHUNK = nodeop.CHUNK
_CHECK_S, _HASH_S = 30.0, 90.0
_SHA = re.compile(r"[0-9a-f]{64}")
_CHANGED = "the file changed, check again"
_SILENT = "the machine of this agent did not answer"
_OFFLINE = "the machine of this agent is offline"


def refuse_card(card: Any) -> None:
    """DocError for an agent that cannot take or give files."""
    if card.sub:
        raise DocError("refused", "a subagent cannot take files")
    if card.state == "dead":
        raise DocError("refused", "the agent has ended")
    if card.host_stale:
        raise DocError("refused", _OFFLINE)


def _policy(error: OrberadError) -> DocError:
    text = str(error)
    if text in sendpolicy.REFUSALS:
        return DocError("refused", text)
    return DocError("unavailable", _SILENT)


def _clean(info: Any, *, hashed: bool = False) -> dict:
    """What another machine answered about a file, with nothing taken on trust."""
    if not isinstance(info, dict):
        return {"ok": False, "why": sendpolicy.R_NOTREG}
    if info.get("ok") is not True:
        why = info.get("why")
        why = why if why in sendpolicy.REFUSALS else sendpolicy.R_NOTREG
        return {"ok": False, "why": why}
    size, mime, digest = info.get("bytes"), info.get("mime"), str(info.get("sha256") or "")
    bad = not isinstance(size, int) or size < 0 or mime not in sendpolicy.MIME_ALLOW
    if bad or (hashed and not _SHA.fullmatch(digest)):
        raise DocError("unavailable", _SILENT)
    out = {"ok": True, "name": plain(info.get("name"), 200), "bytes": size, "mime": mime}
    return {**out, "sha256": digest} if hashed else out


class AgentFiles:
    def __init__(
        self,
        *,
        own_host: str,
        paths: Any,
        settings: Any,
        node_call: Callable[..., dict],
    ) -> None:
        self._own, self._paths = own_host, paths
        self._settings, self._call = settings, node_call

    def _local(self, card: Any) -> bool:
        return card.host == self._own

    def _subject(self, card: Any) -> sendpolicy.Subject:
        try:
            return nodeop.subject(self._paths, self._own, card.ref)
        except OrberadError:  # a card without a record on this machine
            raise DocError("not_found", "no such agent") from None

    def _remote(self, card: Any, payload: dict, actor: Any, timeout: float) -> dict:
        sent = {**payload, "ref": card.ref, "actor": to_dict(actor)}
        try:
            return self._call(card.host, nodeop.OP, sent, timeout)
        except OrberadError as error:
            code = getattr(error, "code", "")
            if code == "host_down":
                raise DocError("refused", _OFFLINE) from None
            if code == "unsupported":
                text = f"the documents plugin is not installed on {plain(card.host, 40)}"
                raise DocError("refused", text) from None
            raise _policy(error) from None

    def check(self, card: Any, paths: list[str], actor: Any) -> dict[str, dict]:
        wanted = paths[: nodeop.MAX_PATHS]
        if not wanted:
            return {}
        if self._local(card):
            return nodeop.check_paths(self._subject(card), wanted, self._settings)
        got = self._remote(card, {"mode": "check", "paths": wanted}, actor, _CHECK_S)
        rows = got.get("paths") if isinstance(got.get("paths"), dict) else {}
        return {path: _clean(rows.get(path)) for path in wanted}

    def hash(self, card: Any, path: str, actor: Any) -> dict:
        """{"name", "bytes", "mime", "sha256"}; DocError("refused") when the policy says no."""
        if self._local(card):
            info = nodeop.hash_file(self._subject(card), path, self._settings)
        else:
            got = self._remote(card, {"mode": "hash", "path": path}, actor, _HASH_S)
            info = _clean(got.get("info"), hashed=True)
        if not info["ok"]:
            raise DocError("refused", info["why"])
        return {key: info[key] for key in ("name", "bytes", "mime", "sha256")}

    def pull(self, card: Any, path: str, dest: Path, *, expect_sha: str, actor: Any) -> dict:
        """The verified file into `dest` (0600). DocError("changed") when it is not the file
        whose sha256 the person saw; `dest` is removed on any failure."""
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                if self._local(card):
                    info = self._pull_local(card, path, out)
                else:
                    info = self._pull_remote(card, path, out, expect_sha, actor)
            if info["sha256"] != expect_sha:
                raise DocError("changed", _CHANGED)
        except BaseException:
            Path(dest).unlink(missing_ok=True)
            raise
        return info

    def _pull_local(self, card: Any, path: str, out: Any) -> dict:
        try:
            fd, info = nodeop.open_file(self._subject(card), path, self._settings)
        except OrberadError as error:
            raise _policy(error) from None
        digest, offset = hashlib.sha256(), 0
        try:
            while offset < info["bytes"]:
                piece = sendpolicy.read_at(fd, offset, CHUNK, info["bytes"])
                out.write(piece)
                digest.update(piece)
                offset += len(piece)
        except sendpolicy.Refused:
            raise DocError("changed", _CHANGED) from None
        finally:
            os.close(fd)
        return {key: info[key] for key in ("name", "bytes", "mime")} | {
            "sha256": digest.hexdigest()
        }

    def _pull_remote(self, card: Any, path: str, out: Any, expect_sha: str, actor: Any) -> dict:
        info = self.hash(card, path, actor)
        limit = self._settings.get("send_max_mb") * 1024 * 1024
        if info["sha256"] != expect_sha:
            raise DocError("changed", _CHANGED)
        if info["bytes"] > limit:
            raise DocError("refused", sendpolicy.R_BIG)
        digest, offset = hashlib.sha256(), 0
        while offset < info["bytes"]:
            payload = {
                "mode": "read",
                "path": path,
                "offset": offset,
                "length": CHUNK,
                "size": info["bytes"],
            }
            got = self._remote(card, payload, actor, _HASH_S)
            try:
                piece = base64.b64decode(got.get("data") or "", validate=True)
            except (binascii.Error, ValueError, TypeError):
                raise DocError("unavailable", _SILENT) from None
            if got.get("size") != info["bytes"] or not piece:
                raise DocError("changed", _CHANGED)
            if offset + len(piece) > info["bytes"]:
                raise DocError("changed", _CHANGED)
            out.write(piece)
            digest.update(piece)
            offset += len(piece)
        return info | {"sha256": digest.hexdigest()}
