"""The send policy: what may leave an agent's machine. One test per case."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from helpers import ODT, UPLOAD, zip_bytes
from orberad_documents import sendpolicy as sp
from orberad_documents.testing import data

MB = 1024 * 1024
OOXML = "application/vnd.openxmlformats-officedocument."


def check(folder, path, *, max_bytes=50 * MB, out_dirs=(), cwd=None):
    return sp.check(folder.subject(cwd), str(path), max_bytes=max_bytes, out_dirs=out_dirs)


def why(folder, path, **kwargs):
    found = check(folder, path, **kwargs)
    assert found["ok"] is False, found
    assert found["why"] in sp.REFUSALS
    assert set(found) == {"ok", "why"}
    return found["why"]


@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("report.pdf", "application/pdf"),
        ("notes.md", "text/markdown"),
        ("table.csv", "text/csv"),
        ("photo.png", "image/png"),
        ("slides.pptx", OOXML + "presentationml.presentation"),
        ("doc.odt", ODT),
        ("renamed.txt", "application/pdf"),
        (UPLOAD, "text/plain"),
        (".orberad/outbox/summary.pdf", "application/pdf"),
    ],
)
def test_accepted(agent_folder, name, mime):
    size = (agent_folder.work / name).stat().st_size
    assert check(agent_folder, name) == {
        "ok": True,
        "name": Path(name).name,
        "bytes": size,
        "mime": mime,
    }


def test_absolute_and_dot_relative_paths(agent_folder):
    assert check(agent_folder, agent_folder.work / "report.pdf")["ok"]
    assert check(agent_folder, "./report.pdf")["ok"]


@pytest.mark.parametrize(
    ("name", "content", "mime"),
    [
        ("a.jpg", b"\xff\xd8\xff\xe0" + b"0" * 20, "image/jpeg"),
        ("a.gif", b"GIF89a" + b"0" * 20, "image/gif"),
        ("a.webp", b"RIFF\x1a\x00\x00\x00WEBPVP8 ", "image/webp"),
        ("a.tif", b"II*\x00" + b"0" * 20, "image/tiff"),
        ("b.tif", b"MM\x00*" + b"0" * 20, "image/tiff"),
        ("a.txt", "héllo\n".encode(), "text/plain"),
        ("a.eml", b"From: alice@example.com\n\nhi\n", "message/rfc822"),
        ("plainfile", b"plain\n", "text/plain"),
        (
            "a.docx",
            zip_bytes({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<x/>"}),
            OOXML + "wordprocessingml.document",
        ),
        (
            "a.xlsx",
            zip_bytes({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<x/>"}),
            OOXML + "spreadsheetml.sheet",
        ),
        (
            "a.ods",
            zip_bytes({"mimetype": b"application/vnd.oasis.opendocument.spreadsheet"}),
            "application/vnd.oasis.opendocument.spreadsheet",
        ),
    ],
)
def test_every_type_is_recognised_by_content(agent_folder, name, content, mime):
    (agent_folder.work / name).write_bytes(content)
    assert check(agent_folder, name)["mime"] == mime


def test_a_text_cut_inside_a_character_is_still_text(agent_folder):
    (agent_folder.work / "long.txt").write_bytes(b"a" * (sp.SNIFF - 1) + "é".encode() * 3)
    assert check(agent_folder, "long.txt")["mime"] == "text/plain"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("evil.pdf", b"\x7fELF\x02\x01\x01" + b"\x00" * 40),
        ("script.sh", b"#!/bin/sh\necho hi\n"),
        ("fake.png", b"just text pretending\n"),
        ("bin.txt", b"abc\x00def"),
        ("latin.txt", "caf\xe9 au lait and more text here\n".encode("latin-1")),
        ("x.docx", zip_bytes({"readme.txt": b"hi"})),
        ("notzip.docx", b"PK\x03\x04garbage"),
        ("odd.odt", zip_bytes({"mimetype": b"application/zip"})),
    ],
)
def test_types_not_accepted(agent_folder, name, content):
    (agent_folder.work / name).write_bytes(content)
    assert why(agent_folder, name) == sp.R_TYPE


@pytest.mark.parametrize("name", ["fake.pdf", "empty.pdf", "bomb.odt"])
def test_refused_by_type(agent_folder, name):
    assert why(agent_folder, name) == sp.R_TYPE


def test_the_huge_zip_member_is_never_read(agent_folder, monkeypatch):
    import zipfile

    opened = []
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: opened.append(a))
    assert why(agent_folder, "bomb.odt") == sp.R_TYPE
    assert opened == []


def test_too_many_zip_members(agent_folder):
    entries = {f"f{i}": b"x" for i in range(sp.ZIP_MAX_MEMBERS)}
    entries["mimetype"] = ODT.encode()
    (agent_folder.work / "many.odt").write_bytes(zip_bytes(entries))
    assert why(agent_folder, "many.odt") == sp.R_TYPE


@pytest.mark.parametrize("name", [".env", "id_ed25519", "server.key", "notes_secret.txt"])
def test_secret_names(agent_folder, name):
    assert why(agent_folder, name) == sp.R_SECRET


@pytest.mark.parametrize(
    "name",
    [".env.local", "id_rsa.pub", "cert.pem", "api-secret.pdf", "vault.age", "token.json",
     "token_x.json", ".netrc", "db.kdbx", ".git-credentials", ".npmrc", ".pypirc", ".pgpass",
     ".htpasswd", "credentials", "credentials.json", ".bash_history", "kubeconfig", "vpn.ovpn",
     "a.p12", "a.pfx", "a.jks", "a.gpg", ".hidden.txt", ".profile", "SERVER.KEY", "My_Secrets.txt"],
)  # fmt: skip
def test_credential_and_dot_names(agent_folder, name):
    (agent_folder.work / name).write_bytes(b"token=abc\n")
    assert why(agent_folder, name) == sp.R_SECRET


def test_a_private_key_inside_a_text_file(agent_folder):
    assert why(agent_folder, "key.txt") == sp.R_SECRET
    (agent_folder.work / "public.txt").write_bytes(b"-----BEGIN PUBLIC KEY-----\n")
    assert check(agent_folder, "public.txt")["ok"]


def test_the_size_limit(agent_folder):
    assert why(agent_folder, "big.pdf") == sp.R_BIG
    assert why(agent_folder, "report.pdf", max_bytes=10) == sp.R_BIG


@pytest.mark.parametrize("name", ["fifo", "dir", "link-out.pdf", "inside-link.pdf", "hard.pdf"])
def test_not_a_regular_file(agent_folder, name):
    assert why(agent_folder, name) == sp.R_NOTREG


def test_a_linked_folder_that_leads_outside(agent_folder):
    assert why(agent_folder, "linkdir/secret.pdf") == sp.R_OUTSIDE
    assert why(agent_folder, agent_folder.work / "linkdir" / "secret.pdf") == sp.R_OUTSIDE


def test_a_linked_folder_that_stays_inside(agent_folder):
    (agent_folder.work / "alias").symlink_to(agent_folder.work / "dir", target_is_directory=True)
    (agent_folder.work / "dir" / "a.pdf").write_bytes(data.pdf_bytes())
    assert check(agent_folder, "alias/a.pdf")["ok"]


@pytest.mark.parametrize(
    "path",
    ["../outside/secret.pdf", "../../etc/hostname", "/etc/hostname", "", "a\x00.pdf", "x" * 2000,
     "dir/../report.pdf"],
)  # fmt: skip
def test_outside(agent_folder, path):
    assert why(agent_folder, path) == sp.R_OUTSIDE


def test_the_absolute_path_of_an_outside_file(agent_folder):
    assert why(agent_folder, agent_folder.outside / "secret.pdf") == sp.R_OUTSIDE


@pytest.mark.parametrize(
    "path",
    [".git/config", ".ssh/x.pdf", ".orberad/other/x.pdf", ".config/a/x.txt", "a/.git/HEAD",
     ".orberad/x.pdf", ".orberad/uploads/.git/x.txt", ".env.txt/x.txt"],
)  # fmt: skip
def test_hidden_folders(agent_folder, path):
    found = agent_folder.work / path
    found.parent.mkdir(parents=True, exist_ok=True)
    if not found.exists():
        found.write_bytes(b"text\n")
    assert why(agent_folder, path) == sp.R_OUTSIDE


def test_missing(agent_folder):
    assert why(agent_folder, "gone.pdf") == sp.R_MISSING
    assert why(agent_folder, "no/such/dir.pdf") in (sp.R_MISSING, sp.R_OUTSIDE)


def test_listed_folders_are_the_machine_settings(agent_folder):
    letter = agent_folder.exports / "letter.pdf"
    assert why(agent_folder, letter) == sp.R_OUTSIDE
    assert check(agent_folder, letter, out_dirs=[str(agent_folder.exports)])["ok"]
    assert why(agent_folder, letter, out_dirs=["exports", "/", "/tmp"]) == sp.R_OUTSIDE


def test_the_git_top_is_a_root(agent_folder):
    sub = agent_folder.work / "dir"
    assert check(agent_folder, agent_folder.work / "report.pdf", cwd=sub)["ok"]
    (agent_folder.work / "dir" / "x.pdf").write_bytes(data.pdf_bytes())
    assert check(agent_folder, "x.pdf", cwd=sub)["ok"]


def test_cores_upload_folder_in_the_state_dir(agent_folder, monkeypatch):
    # The state dir usually lies in a hidden folder of the home folder.
    home = agent_folder.work.parent / "home"
    state = home / ".local" / "state" / "orberad"
    mine = state / "uploads" / agent_folder.key
    mine.mkdir(parents=True)
    (mine / "a.pdf").write_bytes(data.pdf_bytes())
    monkeypatch.setenv("HOME", str(home))
    agent_folder.state = state
    assert check(agent_folder, mine / "a.pdf", cwd="")["ok"]
    other = state / "uploads" / "fake-ffffffffffff"
    other.mkdir()
    (other / "a.pdf").write_bytes(data.pdf_bytes())
    assert why(agent_folder, other / "a.pdf", cwd="") == sp.R_OUTSIDE


def test_an_upload_folder_that_is_a_link_elsewhere(agent_folder):
    mine = agent_folder.state / "uploads"
    mine.mkdir(parents=True)
    (mine / agent_folder.key).symlink_to(agent_folder.outside, target_is_directory=True)
    assert why(agent_folder, mine / agent_folder.key / "secret.pdf", cwd="") == sp.R_OUTSIDE


def test_an_outbox_that_is_a_link_elsewhere(agent_folder, tmp_path):
    work = tmp_path / "other"
    (work / ".orberad").mkdir(parents=True)
    (work / ".orberad" / "outbox").symlink_to(agent_folder.outside, target_is_directory=True)
    assert why(agent_folder, ".orberad/outbox/secret.pdf", cwd=work) == sp.R_OUTSIDE


def test_without_a_folder_nothing_relative_is_sent(agent_folder):
    assert why(agent_folder, "report.pdf", cwd="") == sp.R_OUTSIDE


def test_the_home_folder_is_never_a_root(tmp_path, monkeypatch, agent_folder):
    home = tmp_path / "home"
    (home / "docs").mkdir(parents=True)
    (home / "top.pdf").write_bytes(data.pdf_bytes())
    (home / "docs" / "x.pdf").write_bytes(data.pdf_bytes())
    monkeypatch.setenv("HOME", str(home))
    assert why(agent_folder, "top.pdf", cwd=home) == sp.R_OUTSIDE
    assert sp.allowed_roots(agent_folder.subject(home), [str(home), str(tmp_path)]) == []
    assert check(agent_folder, "x.pdf", cwd=home / "docs")["ok"]


def test_a_folder_in_a_hidden_folder_of_home_is_no_root(tmp_path, monkeypatch, agent_folder):
    home = tmp_path / "home"
    ssh = home / ".ssh"
    ssh.mkdir(parents=True)
    (ssh / "notes.txt").write_bytes(b"plain\n")
    monkeypatch.setenv("HOME", str(home))
    assert sp.allowed_roots(agent_folder.subject(ssh), []) == []
    assert why(agent_folder, "notes.txt", cwd=ssh) == sp.R_OUTSIDE


def test_a_folder_in_a_hidden_orberad_folder_of_home_is_no_root(
    tmp_path, monkeypatch, agent_folder
):
    """Only .orberad/uploads and .orberad/outbox may lie on the way, as below a root: core's other
    folders there (handoff packages) are private."""
    home = tmp_path / "home"
    handoff = home / "demo-project" / ".orberad" / "handoff" / "h1"
    handoff.mkdir(parents=True)
    (handoff / "notes.txt").write_bytes(b"plain\n")
    (home / ".orberad").mkdir()
    monkeypatch.setenv("HOME", str(home))
    assert sp.allowed_roots(agent_folder.subject(handoff), []) == []
    assert why(agent_folder, "notes.txt", cwd=handoff) == sp.R_OUTSIDE
    assert sp.allowed_roots(agent_folder.subject(home / ".orberad"), []) == []
    uploads = home / "demo-project" / ".orberad" / "uploads" / "b1"
    uploads.mkdir(parents=True)
    assert sp.allowed_roots(agent_folder.subject(uploads), []) == [str(uploads.resolve())]


def test_tmp_and_system_folders_are_never_roots(agent_folder):
    assert sp.allowed_roots(agent_folder.subject("/tmp"), ["/tmp", "/", "/etc", "/home"]) == []
    for folder in (*sp.BROAD, f"/run/user/{os.getuid()}"):
        assert sp.too_broad(folder, "/home/alice"), folder
    assert not sp.too_broad("/home/alice/demo-project", "/home/alice")


def test_swapped_between_check_and_open(agent_folder, monkeypatch):
    real_open = os.open
    other = agent_folder.work / "other.pdf"
    other.write_bytes(data.pdf_bytes(3))

    def swap(path, flags, *a, **k):
        if str(path).endswith("/report.pdf"):
            os.replace(other, path)
        return real_open(path, flags, *a, **k)

    monkeypatch.setattr(sp.os, "open", swap)
    assert why(agent_folder, "report.pdf") == sp.R_NOTREG


def test_a_symlink_planted_at_open_time(agent_folder, monkeypatch):
    real_open = os.open

    def plant(path, flags, *a, **k):
        if str(path).endswith("/report.pdf"):
            os.unlink(path)
            os.symlink(agent_folder.outside / "secret.pdf", path)
        return real_open(path, flags, *a, **k)

    monkeypatch.setattr(sp.os, "open", plant)
    assert why(agent_folder, "report.pdf") == sp.R_NOTREG


def test_the_opened_file_must_be_the_checked_path(agent_folder, monkeypatch):
    monkeypatch.setattr(sp.os, "readlink", lambda p: str(agent_folder.outside / "secret.pdf"))
    assert why(agent_folder, "report.pdf") == sp.R_OUTSIDE


def test_refusals_never_name_the_path(agent_folder):
    for path in ("server.key", "../x", "gone.pdf", "link-out.pdf", "fake.pdf"):
        text = json.dumps(check(agent_folder, path))
        assert str(agent_folder.work) not in text and "server" not in text and path not in text


def test_open_checked_hands_over_the_very_file(agent_folder):
    body = (agent_folder.work / "report.pdf").read_bytes()
    fd, info = sp.open_checked(agent_folder.subject(), "report.pdf", max_bytes=MB, out_dirs=())
    try:
        import hashlib

        assert sp.sha256_fd(fd) == hashlib.sha256(body).hexdigest()
        assert sp.read_at(fd, 0, MB, info["bytes"]) == body
        assert sp.read_at(fd, 5, 4, info["bytes"]) == body[5:9]
        assert sp.read_at(fd, info["bytes"], 4, info["bytes"]) == b""
        with pytest.raises(sp.Refused):  # it has become shorter than it was
            sp.read_at(fd, 0, info["bytes"] + 10, info["bytes"] + 10)
        with pytest.raises(sp.Refused):
            sp.read_at(fd, -1, 4, info["bytes"])
    finally:
        os.close(fd)
