"""Short-lived files on their way to an agent or the archive, and the thumbnail cache.

Constructing either object touches nothing: folders are made when the first file is written.
`Stage.sweep` is for a background worker of the web server, never for `register` or `on_ready`.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from agentctl_core.kernel.store import ensure_dir

_SUFFIX = re.compile(r"\.[a-z0-9]{1,8}")


def _private_dir(path: Path) -> None:
    ensure_dir(path)
    os.chmod(path, 0o700)


class Stage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def new(self, suffix: str) -> Path:
        """A fresh path inside the stage; the file is not created."""
        if not _SUFFIX.fullmatch(suffix):
            raise ValueError("bad suffix")
        _private_dir(self.root)
        return self.root / f"{uuid.uuid4().hex}{suffix}"

    def write(self, data: bytes, suffix: str) -> Path:
        path = self.new(suffix)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(path, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        except BaseException:
            self.remove(path)
            raise
        return path

    def remove(self, path: Path) -> None:
        with contextlib.suppress(OSError, ValueError):
            os.unlink(path)

    def sweep(self) -> int:
        """Removes everything in the stage (leftovers of a crash); returns how many."""
        try:
            entries = list(os.scandir(self.root))
        except OSError:
            return 0
        removed = 0
        for entry in entries:
            with contextlib.suppress(OSError):
                if entry.is_dir(follow_symlinks=False):
                    shutil.rmtree(entry.path)
                else:
                    os.unlink(entry.path)
                removed += 1
        return removed

    @contextmanager
    def scope(self) -> Iterator[list[Path]]:
        """Every path appended to the list is removed on the way out."""
        paths: list[Path] = []
        try:
            yield paths
        finally:
            for path in paths:
                self.remove(path)


class ThumbCache:
    """Thumbnails on disk, the least recently used dropped above `max_bytes`."""

    def __init__(self, root: Path, max_bytes: int) -> None:
        self.root, self.max_bytes = Path(root), max_bytes

    def _path(self, source: str, doc: str, modified: str) -> Path:
        key = f"{source}\0{doc}\0{modified}".encode("utf-8", "surrogatepass")
        return self.root / f"{hashlib.sha256(key).hexdigest()[:32]}.img"

    def get(self, source: str, doc: str, modified: str) -> tuple[bytes, str] | None:
        path = self._path(source, doc, modified)
        try:
            data = path.read_bytes()
            mime = path.with_suffix(".mime").read_text("ascii")
        except (OSError, UnicodeError):
            return None
        with contextlib.suppress(OSError):
            os.utime(path)
        return data, mime

    def put(self, source: str, doc: str, modified: str, data: bytes, mime: str) -> None:
        if self.max_bytes <= 0 or len(data) > self.max_bytes:
            return
        path = self._path(source, doc, modified)
        with contextlib.suppress(OSError):  # a cache that cannot be written is just empty
            _private_dir(self.root)
            self._save(path.with_suffix(".mime"), mime.encode("ascii"))
            self._save(path, data)
            self._trim()

    def _save(self, path: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")  # created 0600
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def _trim(self) -> None:
        kept = []
        for path in self.root.glob("*.img"):
            with contextlib.suppress(OSError):
                info = path.stat()
                kept.append((info.st_mtime_ns, info.st_size, path))
        total = sum(size for _, size, _ in kept)
        for _, size, path in sorted(kept):
            if total <= self.max_bytes:
                return
            path.unlink(missing_ok=True)
            path.with_suffix(".mime").unlink(missing_ok=True)
            total -= size
