"""Whether a file of an agent may leave its machine. Security-critical.

Runs on the agent's own machine, against that machine's record and settings. Apart from reading the
file system it is pure. Every refusal is one of the constant texts of `REFUSALS`.
"""

from __future__ import annotations

import codecs
import fnmatch
import hashlib
import os
import re
import stat
import sys
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass

from orberad.model.ids import valid_key

REFUSALS = (
    "only files inside the agent's folder can be sent",
    "not a regular file",
    "too large",
    "type not accepted by the archive",
    "secret-looking name",
    "file not found",
)
R_OUTSIDE, R_NOTREG, R_BIG, R_TYPE, R_SECRET, R_MISSING = REFUSALS
ALLOWED_DOT_DIRS = (".orberad",)
SECRET_NAMES = (
    "*.key", "*.pem", "id_*", "*secret*", "*.age", "token*.json", ".netrc", "*.kdbx", ".env*",
    ".git-credentials", ".npmrc", ".pypirc", ".pgpass", ".htpasswd", "credentials*", "*_history",
    "kubeconfig", "*.ovpn", "*.p12", "*.pfx", "*.jks", "*.gpg",
)  # fmt: skip
MIME_ALLOW = (
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/tiff",
    "image/gif",
    "image/webp",
    "text/plain",
    "text/markdown",
    "text/csv",
    "message/rfc822",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.oasis.opendocument.presentation",
)
# Folders too wide to ever be a root.
BROAD = (
    "/", "/tmp", "/var", "/var/tmp", "/dev/shm", "/usr", "/etc", "/opt", "/srv", "/mnt",  # noqa: S108
    "/media", "/home", "/root", "/run", "/nix", "/private", "/private/tmp", "/private/var",
    "/private/etc", "/Volumes", "/Users", "/Library", "/System", "/Applications", "/var/folders",
    "/private/var/folders",
)  # fmt: skip
SNIFF = 8192
PATH_MAX = 1024
ZIP_MAX_MEMBERS = 2000

_CHUNK = 1024 * 1024
_PRIVATE_KEY = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----")
_MAGIC = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)
_TEXT_TYPES = {
    "": "text/plain",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".eml": "message/rfc822",
}
_ODF = frozenset(m for m in MIME_ALLOW if m.startswith("application/vnd.oasis."))
_OOXML = "application/vnd.openxmlformats-officedocument."
_OOXML_PARTS = (
    ("word/", _OOXML + "wordprocessingml.document"),
    ("xl/", _OOXML + "spreadsheetml.sheet"),
    ("ppt/", _OOXML + "presentationml.presentation"),
)


class Refused(ValueError):
    """args[0] is always one of REFUSALS: never a path, a name or content."""


@dataclass(frozen=True)
class Subject:
    key: str
    cwd: str  # absolute or ""
    state_dir: str


def secret_name(name: str) -> bool:
    """Every dot-file, and names that usually hold keys or passwords."""
    low = name.casefold()
    return name.startswith(".") or any(fnmatch.fnmatchcase(low, p.casefold()) for p in SECRET_NAMES)


def git_top(cwd: str) -> str | None:
    """The folder at or above `cwd` that holds a `.git` entry."""
    if not os.path.isabs(cwd):
        return None
    folder = os.path.normpath(cwd)
    while True:
        if os.path.lexists(os.path.join(folder, ".git")):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def _below(path: str, root: str) -> bool:
    return path.startswith(root.rstrip("/") + "/")


def too_broad(root: str, home: str | None) -> bool:
    """System folders, the home folder and everything above it."""
    real = os.path.realpath(root)
    broad = {*BROAD, *map(os.path.realpath, BROAD), f"/run/user/{os.getuid()}"}
    if real in broad:
        return True
    if home and os.path.isabs(home):
        home = os.path.realpath(home)
        return real == home or _below(home, real)
    return False


def _hidden_below_home(root: str, home: str) -> bool:
    if not os.path.isabs(home):
        return False
    home = os.path.realpath(home)
    if not _below(root, home):
        return False
    parts = os.path.relpath(root, home).split(os.sep)
    # as below a root: .orberad only when uploads or outbox follow it (core keeps private
    # things such as handoff packages in its other folders)
    for index, part in enumerate(parts):
        if part.startswith(".") and (
            part not in ALLOWED_DOT_DIRS
            or parts[index + 1 : index + 2] not in (["uploads"], ["outbox"])
        ):
            return True
    return False


def _derived(subject: Subject) -> list[tuple[str, str | None, bool]]:
    """(folder, the only real path it may have or None, may lie in a hidden folder)."""
    found: list[tuple[str, str | None, bool]] = []
    if os.path.isabs(subject.cwd):
        found.append((subject.cwd, None, False))
        top = git_top(subject.cwd)
        if top:
            found.append((top, None, False))
        for name in ("uploads", "outbox"):
            pinned = os.path.join(os.path.realpath(subject.cwd), ".orberad", name)
            found.append((os.path.join(subject.cwd, ".orberad", name), pinned, False))
    if os.path.isabs(subject.state_dir) and valid_key(subject.key):
        # Core's own upload folder for this agent. It usually lies under ~/.local, so it is
        # exempt from the hidden-folder rule, but only as itself and not as a link elsewhere.
        state = os.path.realpath(subject.state_dir)
        pinned = os.path.join(state, "uploads", subject.key)
        found.append((os.path.join(subject.state_dir, "uploads", subject.key), pinned, True))
    return found


def allowed_roots(subject: Subject, out_dirs: Sequence[str]) -> list[str]:
    """The real folders files may be sent from."""
    home = os.path.expanduser("~")
    listed = [(path, None, True) for path in out_dirs if os.path.isabs(path)]
    roots: list[str] = []
    for path, pinned, hidden_ok in [*_derived(subject), *listed]:
        if "\0" in path:
            continue
        real = os.path.realpath(path)
        if (pinned and real != pinned) or not os.path.isdir(real) or too_broad(real, home):
            continue
        if (hidden_ok or not _hidden_below_home(real, home)) and real not in roots:
            roots.append(real)
    return roots


def _check_dot_dirs(folders: list[str]) -> None:
    """Below a root, the only hidden folders are .orberad/uploads and .orberad/outbox."""
    for index, part in enumerate(folders):
        if not part.startswith("."):
            continue
        if part != ".orberad" or folders[index + 1 : index + 2] not in (["uploads"], ["outbox"]):
            raise Refused(R_OUTSIDE)


def _absolute(subject: Subject, path: str) -> str:
    if not isinstance(path, str) or not 0 < len(path) <= PATH_MAX or "\0" in path:
        raise Refused(R_OUTSIDE)
    try:
        os.fsencode(path)
    except UnicodeError:
        raise Refused(R_MISSING) from None
    if not os.path.isabs(path):
        if not os.path.isabs(subject.cwd):
            raise Refused(R_OUTSIDE)
        path = os.path.join(subject.cwd, path)
    if ".." in path.split("/"):
        raise Refused(R_OUTSIDE)
    return path


def resolve(subject: Subject, path: str, roots: Sequence[str]) -> tuple[str, os.stat_result]:
    """The real path and lstat of an acceptable file. Symlinks are never followed at the end."""
    parent, name = os.path.split(_absolute(subject, path))
    if name in ("", "."):
        raise Refused(R_NOTREG)
    full = os.path.join(os.path.realpath(parent), name)
    inside = [root for root in roots if _below(full, root)]
    if not inside:
        raise Refused(R_OUTSIDE)
    root = max(inside, key=len)
    _check_dot_dirs(full[len(root.rstrip("/")) + 1 :].split("/")[:-1])
    if secret_name(name):
        raise Refused(R_SECRET)
    try:
        info = os.lstat(full)
    except (FileNotFoundError, NotADirectoryError):
        raise Refused(R_MISSING) from None
    except OSError:
        raise Refused(R_NOTREG) from None
    if not stat.S_ISREG(info.st_mode):
        raise Refused(R_NOTREG)
    return full, info


def open_checked(
    subject: Subject, path: str, *, max_bytes: int, out_dirs: Sequence[str]
) -> tuple[int, dict]:
    """An open descriptor of an accepted file and what it is. The caller closes it."""
    real, before = resolve(subject, path, allowed_roots(subject, out_dirs))
    try:
        fd = os.open(real, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        raise Refused(R_MISSING) from None
    except OSError:
        raise Refused(R_NOTREG) from None
    try:
        return fd, _inspect(fd, real, before, max_bytes)
    except BaseException:
        os.close(fd)
        raise


def _inspect(fd: int, real: str, before: os.stat_result, max_bytes: int) -> dict:
    """What can only be checked on the open file."""
    info = os.fstat(fd)
    same = (info.st_dev, info.st_ino) == (before.st_dev, before.st_ino)
    # A second hard link may name a file outside the roots.
    if not stat.S_ISREG(info.st_mode) or not same or info.st_nlink != 1:
        raise Refused(R_NOTREG)
    # A folder on the way may have been swapped for a link since the path was resolved.
    if sys.platform.startswith("linux") and os.readlink(f"/proc/self/fd/{fd}") != real:
        raise Refused(R_OUTSIDE)
    if info.st_size == 0:
        raise Refused(R_TYPE)
    if info.st_size > max_bytes:
        raise Refused(R_BIG)
    name = os.path.basename(real)
    head = os.pread(fd, SNIFF, 0)
    mime = sniff(fd, name, head)
    if mime not in MIME_ALLOW:
        raise Refused(R_TYPE)
    if mime in _TEXT_TYPES.values() and _PRIVATE_KEY.search(head):
        raise Refused(R_SECRET)
    return {
        "ok": True,
        "name": name,
        "bytes": info.st_size,
        "mime": mime,
        "dev": info.st_dev,
        "ino": info.st_ino,
        "mtime_ns": info.st_mtime_ns,
    }


def sniff(fd: int, name: str, head: bytes) -> str:
    """The type by content; only plain text is told apart by its extension. "" if unknown."""
    for magic, mime in _MAGIC:
        if head.startswith(magic):
            return mime
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"PK\x03\x04"):
        return _zip_type(fd)
    if b"\x00" in head:
        return ""
    try:  # a character cut in half at the end of a full head is fine
        codecs.getincrementaldecoder("utf-8")().decode(head, final=len(head) < SNIFF)
    except UnicodeDecodeError:
        return ""
    return _TEXT_TYPES.get(os.path.splitext(name)[1].lower(), "")


def _zip_type(fd: int) -> str:
    """OpenDocument or Office Open XML, without unpacking anything large."""
    try:
        with os.fdopen(os.dup(fd), "rb") as handle, zipfile.ZipFile(handle) as archive:
            members = archive.infolist()
            if len(members) > ZIP_MAX_MEMBERS:
                return ""
            names = {member.filename for member in members}
            if "mimetype" in names:
                entry = archive.getinfo("mimetype")
                if entry.file_size > 100:
                    return ""
                with archive.open(entry) as member:
                    mime = member.read(101).decode("ascii")
                return mime if mime in _ODF else ""
            if "[Content_Types].xml" in names:
                for prefix, mime in _OOXML_PARTS:
                    if any(n.startswith(prefix) for n in names):
                        return mime
    except Exception:  # a hostile or broken archive can raise almost anything
        return ""
    return ""


def check(subject: Subject, path: str, *, max_bytes: int, out_dirs: Sequence[str]) -> dict:
    """The verdict without keeping the file open; a refusal is an answer, not an error."""
    try:
        fd, info = open_checked(subject, path, max_bytes=max_bytes, out_dirs=out_dirs)
    except Refused as refusal:
        return {"ok": False, "why": refusal.args[0]}
    except OSError:
        return {"ok": False, "why": R_NOTREG}
    os.close(fd)
    return {key: info[key] for key in ("ok", "name", "bytes", "mime")}


def sha256_fd(fd: int) -> str:
    digest, offset = hashlib.sha256(), 0
    while chunk := os.pread(fd, _CHUNK, offset):
        digest.update(chunk)
        offset += len(chunk)
    return digest.hexdigest()


def read_at(fd: int, offset: int, length: int, size: int) -> bytes:
    """Bytes of a file whose size was `size`; refuses when it has become shorter."""
    if offset < 0 or length < 0:
        raise Refused(R_NOTREG)
    wanted = min(length, max(size - offset, 0))
    parts, got = [], 0
    while got < wanted:
        chunk = os.pread(fd, wanted - got, offset + got)
        if not chunk:
            raise Refused(R_NOTREG)
        parts.append(chunk)
        got += len(chunk)
    return b"".join(parts)
