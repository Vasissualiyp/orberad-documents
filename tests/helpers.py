"""What several tests share and import by name (a conftest.py cannot be imported that way once
tests/e2e has its own)."""

from __future__ import annotations

import io
import json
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
    from orberad.model.agent import Agent
    from orberad.model.records import RecordStore

    host, key = ref.split("/")
    store = RecordStore(paths, host=host)
    store.create(Agent(key=key, host=host, kind="fake", cwd=str(cwd)))


# a made-up key header, composed so that the repository holds no text that looks like a key
KEY_HEADER = b" ".join([b"-----BEGIN", b"OPENSSH", b"PRIVATE", b"KEY-----"])
UPLOAD = ".orberad/uploads/20300101-120000-abcdef/document-101.txt"

HOSTILE = """
import json
from pathlib import Path

from orberad_documents.testing import fake_docs

VERBS = fake_docs.VERBS


def handle(verb, request, upload):
    answer = fake_docs.handle(verb, request, upload)
    if verb != "file":
        return answer
    case = json.loads(Path(__file__).with_name("case.json").read_text())
    body = b"x" * case.pop("size", 10)
    return {**answer[0], **case}, body
"""


def hostile_area(fake, tmp_path: Path, monkeypatch):
    """The area `docs` with files as a hostile program sends them. The function it returns sets
    the next answer: fields of the envelope, and `size`, the bytes that really follow."""
    area = tmp_path / "area"
    area.mkdir()
    (area / "hostile_docs.py").write_text(HOSTILE)
    monkeypatch.syspath_prepend(str(area))
    fake.area("docs", "hostile_docs")
    return lambda case: (area / "case.json").write_text(json.dumps(case))
