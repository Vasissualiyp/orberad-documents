"""What several tests share and import by name (a conftest.py cannot be imported that way once
tests/e2e has its own)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path


def zip_bytes(entries: dict[str, bytes], *, compress: int = zipfile.ZIP_STORED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=compress) as archive:
        for name, body in entries.items():
            # a fixed date: a build shell may set SOURCE_DATE_EPOCH to before 1980
            info = zipfile.ZipInfo(name, date_time=(2030, 1, 1, 0, 0, 0))
            info.compress_type = compress
            archive.writestr(info, body)
    return out.getvalue()


ODT = "application/vnd.oasis.opendocument.text"


def _put(path: Path, body: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return path


def record(paths, ref: str, cwd: Path | str) -> None:
    """A record of an agent of this machine, as core keeps one."""
    from agentctl_core.model.agent import Agent
    from agentctl_core.model.records import RecordStore

    host, key = ref.split("/")
    store = RecordStore(paths, host=host)
    store.create(Agent(key=key, host=host, kind="fake", cwd=str(cwd)))


# a made-up key header, composed so that the repository holds no text that looks like a key
KEY_HEADER = b" ".join([b"-----BEGIN", b"OPENSSH", b"PRIVATE", b"KEY-----"])
UPLOAD = ".actl/uploads/20300101-120000-abcdef/document-101.txt"
