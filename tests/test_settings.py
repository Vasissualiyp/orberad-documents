"""Defaults, bad values, and which settings the config files alone decide."""

from __future__ import annotations

import logging

from orberad_documents.settings import SCHEMA, Settings

WEB = {"thumb_cache_mb"}


def settings(view=None, files=None, log=None):
    return Settings(view or {}, lambda: files or {}, log)


def test_defaults():
    assert settings().values() == {
        "source": "",
        "out_dirs": [],
        "agent_tools": False,
        "attach_max_mb": 25,
        "send_max_mb": 50,
        "agent_text_chars": 12000,
        "thumb_cache_mb": 100,
    }


def test_file_only_settings_ignore_the_page(tmp_path):
    overlay = {
        "source": "bridge",
        "agent_tools": True,
        "out_dirs": ["/srv/x"],
        "send_max_mb": 200,
        "thumb_cache_mb": 5,
    }
    found = settings(view=overlay).values()
    assert found["source"] == "" and found["agent_tools"] is False
    assert found["out_dirs"] == [] and found["send_max_mb"] == 50
    assert found["thumb_cache_mb"] == 5
    assert settings(files={"agent_tools": True}).get("agent_tools") is True


def test_every_setting_but_the_cache_is_file_only():
    marked = {k for k, rule in SCHEMA["properties"].items() if rule.get("x-file-only")}
    assert marked == set(SCHEMA["properties"]) - WEB


def test_bad_values_use_the_default_and_are_logged_once_without_the_value(caplog):
    files = {"source": "Not An Id!", "agent_tools": "yes", "send_max_mb": 10_000, "out_dirs": "x"}
    found = settings(files=files, log=logging.getLogger("orberad.test"))
    with caplog.at_level(logging.WARNING):
        assert found.values()["agent_tools"] is False
        assert found.get("source") == "" and found.get("send_max_mb") == 50
        assert found.get("out_dirs") == [] and found.get("source") == ""
    assert len(caplog.records) == 4
    assert "Not An Id" not in caplog.text


def test_out_dirs_are_absolute_and_expanded(monkeypatch):
    monkeypatch.setenv("HOME", "/home/alice")
    files = {"out_dirs": ["~/exports", "relative", "/srv/out", "a\x00b"]}
    assert settings(files=files).get("out_dirs") == ["/home/alice/exports", "/srv/out"]
