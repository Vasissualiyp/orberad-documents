"""`orberad documents`, run as a person and inside an agent."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from orberad.kernel.paths import Paths
from orberad.testing import plugins

from helpers import record
from orberad_documents.testing import data
from process_helpers import orberad

ROOT = Path(__file__).resolve().parents[1]
STANDIN = "orberad_documents.testing.standin:STANDIN"
REF = "box1/fake-0a1b2c3d4e5f"


@pytest.fixture
def run(tmp_path):
    home = plugins.home_with(ROOT, tmp_path / "cli")
    (home / "config" / "config.toml").write_text('[plugins.documents]\nsource = "bridge"\n')
    work = tmp_path / "work"
    work.mkdir()
    (work / "report.pdf").write_bytes(data.pdf_bytes(2))
    env = {
        "ORBERAD_HOME": str(home),
        "ORBERAD_CONTRIB": STANDIN,
        "ORBERAD_HOST_NAME": "box1",
        "ORBERAD_DOCUMENTS_STANDIN_STATE": str(tmp_path / "standin"),
    }
    record(Paths.from_env(env), REF, work)

    def command(*args: str, code: int = 0, **extra: str):
        done = orberad({**env, **extra}, "documents", *args)
        assert done.returncode == code, (args, done.returncode, done.stdout, done.stderr)
        return done

    command.work = work
    return command


def test_ls_and_show(run):
    text = run("ls", "--q", "cleaning").stdout
    assert "Cleaning agreement" in text and "(1 documents)" in text and "#services" in text
    found = json.loads(run("ls", "--tag", "bills", "--json").stdout)
    assert [d["id"] for d in found["docs"]] == ["102"]
    assert "Three visits a week" in run("show", "101", "--text", "--max-chars", "60").stdout
    assert json.loads(run("show", "101", "--json").stdout)["doc"]["pages"] == 3
    assert "no such document" in run("show", "999", code=4).stderr
    run("ls", "--limit", "0", code=2)


def test_attach_unlink(run):
    assert "add --yes" in run("attach", "101", REF, code=2).stderr
    rel = run("attach", "101", REF, "--yes").stdout.strip()
    assert (run.work / rel).read_text().startswith("Document 101 from your archive")
    assert "Cleaning agreement" in run("ls", "--linked").stdout
    run("unlink", "101", REF)
    assert "(0 documents)" in run("ls", "--linked").stdout


def test_send(run):
    assert "add --yes" in run("send", REF, "report.pdf", code=2).stderr
    done = json.loads(run("send", REF, "report.pdf", "--yes", "--json").stdout)
    assert done["status"] == "pending"
    assert "pending" in run("task", done["task_id"]).stdout
    assert "secret-looking" not in run("send", REF, "../x.pdf", "--yes", code=3).stderr
    run("send", REF, "gone.pdf", "--yes", code=3)


def test_every_verb_is_refused_inside_an_agent(run):
    for args in (("ls",), ("show", "101"), ("attach", "101", REF, "--yes")):
        done = run(*args, code=3, ORBERAD_AGENT="fake-somebody")
        assert "Cleaning agreement" not in done.stdout + done.stderr


def test_text_of_the_archive_cannot_drive_the_terminal():
    from orberad_documents.cli import terminal_text

    hostile = "Dear bob,\r\n\x1b]52;c;cm0gLXJmIH4=\x07\x1b[2Jpay \x9b31m now\tplease\n"
    shown = terminal_text(hostile)
    assert "\x1b" not in shown and "\x07" not in shown and "\x9b" not in shown
    assert "\r" not in shown
    assert shown.startswith("Dear bob,\n") and "now\tplease\n" in shown
