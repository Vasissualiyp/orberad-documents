"""The service `documents.archive` over the stand-in."""

from __future__ import annotations

import pytest

from orberad_documents import archive as module
from orberad_documents.model import DocError, Query
from orberad_documents.testing import data

A = "box1/fake-0a1b2c3d4e5f"
MB = 1024 * 1024


def kind(call) -> DocError:
    with pytest.raises(DocError) as error:
        call()
    return error.value


@pytest.mark.parametrize(
    ("source", "why"),
    [
        ("", "no document source is set"),
        ("other", "the document source 'other' is not installed"),
    ],
)
def test_not_configured(world, source, why):
    world.settings["source"] = source
    assert world.archive.source() is None
    assert world.archive.status() == {"source": None, "why": why, "caps": []}
    assert kind(lambda: world.archive.list(Query())).kind == "not_configured"
    assert world.client.calls == []


def test_the_bridge_without_documents(world):
    world.client.mode("describe", "fail:unavailable")
    assert world.archive.status()["why"] == "your assistant does not offer documents"


def test_status(world):
    status = world.archive.status()
    assert status["source"] == "bridge" and "upload" in status["caps"]


def test_list_shows_who_has_a_document(world):
    world.links.add(A, "bridge", "101", by="web")
    got = world.archive.list(Query(q="cleaning"))
    assert got["docs"][0]["agents"] == [A] and got["docs"][0]["title"] == "Cleaning agreement"


def test_linked_without_links_asks_nothing(world):
    assert world.archive.list(Query(), linked=True)["docs"] == []
    assert world.client.calls == []


def test_linked_lists_newest_links_only(world):
    world.links.add(A, "bridge", "101", by="web")
    world.links.add(A, "bridge", "102", by="web")
    got = world.archive.list(Query(), linked=True)
    assert {d["id"] for d in got["docs"]} == {"101", "102"}
    assert world.client.calls[-1][1]["ids"] == ["102", "101"]
    assert world.archive.list(Query(ids=("103",)), linked=True)["docs"] == []


def test_a_source_cannot_widen_an_id_filter(world, monkeypatch):
    from orberad_documents.testing import fake_docs

    monkeypatch.setattr(fake_docs, "_matches", lambda doc, params: True)
    got = world.archive.list(Query(ids=("101",)))
    assert [d["id"] for d in got["docs"]] == ["101"]


def test_show_and_a_source_that_answers_another_document(world, monkeypatch):
    assert world.archive.show("101")["doc"]["content_len"] == 2000
    from orberad_documents.testing import fake_docs

    monkeypatch.setattr(fake_docs, "_find", lambda params, store: data.DOCS[1])
    world.client.invalidate()
    assert kind(lambda: world.archive.show("103")).kind == "archive"


def test_text_paging(world):
    first = world.archive.text_page("108", 0, 100)
    second = world.archive.text_page("108", 100, 100)
    assert first["text"] + second["text"] == data.TEXTS["108"][:200]
    assert first["total"] == 150_000 and second["offset"] == 100


def test_thumb_is_cached_and_the_stage_left_empty(world):
    body, mime = world.archive.thumb("101")
    assert mime == "image/png" and body == data.png_bytes()
    calls = len([c for c in world.client.calls if c[0] == "docs.thumb"])
    assert world.archive.thumb("101") == (body, mime)
    assert len([c for c in world.client.calls if c[0] == "docs.thumb"]) == calls
    assert list(world.stage.root.iterdir()) == []


def test_an_unusable_thumbnail(world, monkeypatch):
    monkeypatch.setattr(data, "png_bytes", lambda: b"x" * (module.THUMB_MAX + 1))
    assert kind(lambda: world.archive.thumb("101")).kind == "archive"
    assert list(world.stage.root.iterdir()) == []


def test_attach_text_has_the_header(world):
    staged, forced = world.archive.stage_for_attach(
        "101", with_file=False, original=False, max_bytes=25 * MB
    )
    assert not forced and [s.kind for s in staged] == ["text"]
    assert staged[0].name == "document-101.txt"
    lines = staged[0].path.read_text().split("\n")
    assert lines[0] == (
        "Document 101 from your archive · Cleaning agreement · Example Cleaning · "
        "2030-01-22 · tags: services"
    )
    assert lines[1] == f"({module.ATTACH_FILE_NOTE})" and lines[2] == ""
    assert staged[0].bytes == staged[0].path.stat().st_size


def test_attach_with_file_and_the_original(world):
    staged, _ = world.archive.stage_for_attach(
        "101", with_file=True, original=False, max_bytes=25 * MB
    )
    assert [s.name for s in staged] == [
        "document-101.txt",
        "document-101.pdf",
    ]
    staged, _ = world.archive.stage_for_attach(
        "101", with_file=False, original=True, max_bytes=25 * MB
    )
    assert [s.kind for s in staged] == ["text", "file"]


def test_a_text_file_of_an_original_text_does_not_collide(world, monkeypatch):
    monkeypatch.setattr(module, "_extension", lambda mime, name, original: ".txt")
    staged, _ = world.archive.stage_for_attach(
        "101", with_file=True, original=False, max_bytes=25 * MB
    )
    assert staged[1].name == "document-101-file.txt"


def test_a_document_without_text_is_the_file(world):
    staged, forced = world.archive.stage_for_attach(
        "106", with_file=False, original=False, max_bytes=25 * MB
    )
    assert forced and [s.name for s in staged] == ["document-106.jpg"]


def test_the_text_is_cut_on_a_character(world, monkeypatch):
    monkeypatch.setitem(data.TEXTS, "101", "é" * 2000)
    staged, _ = world.archive.stage_for_attach(
        "101", with_file=False, original=False, max_bytes=301
    )
    assert staged[0].bytes <= 301
    staged[0].path.read_text("utf-8")


def test_too_large_leaves_nothing(world):
    error = kind(
        lambda: world.archive.stage_for_attach(
            "109", with_file=True, original=False, max_bytes=2 * MB
        )
    )
    assert error.kind == "too_large"
    assert error.message == "document too large to attach (limit 2 MB)"
    assert list(world.stage.root.iterdir()) == []


def test_original_needs_the_capability(world):
    source = world.archive.source()
    world.archive.require = lambda cap: (
        source if cap != "original" else (_ for _ in ()).throw(DocError("unsupported", "no"))
    )
    error = kind(
        lambda: world.archive.stage_for_attach("101", with_file=False, original=True, max_bytes=MB)
    )
    assert error.kind == "unsupported"


def test_duplicate_and_tags(world):
    assert world.archive.duplicate("status report draft") == {
        "id": "104",
        "title": "Status report draft",
    }
    assert world.archive.duplicate("Nothing like it") is None
    assert world.archive.suggest_tags("Demo-Project") == ["demo-project", "agent"]
    assert world.archive.suggest_tags("unknown") == ["agent"]
    assert world.archive.suggest_tags("") == ["agent"]
    world.client.mode("*", "fail:unavailable")
    world.client.invalidate()
    assert world.archive.duplicate("Status report draft") is None
    assert world.archive.suggest_tags("home") == ["agent"]


@pytest.mark.parametrize("bad", ["", "../x", "a" * 81, None])
def test_bad_task_ids(world, bad):
    assert kind(lambda: world.archive.task(bad)).kind == "bad_request"


def test_no_word_of_a_title_in_a_file_name(world, monkeypatch):
    staged, _ = world.archive.stage_for_attach(
        "101", with_file=True, original=False, max_bytes=25 * MB
    )
    assert not any("cleaning" in s.name.lower() for s in staged)
    assert module._extension("application/x-odd", "Notes.Kept", False) == ".bin"
    assert module._extension("application/x-odd", "scan.DOCX", False) == ".docx"


def test_the_end_of_a_text_the_source_cut_is_left_out_when_cleaning(world, monkeypatch):
    monkeypatch.setattr(module, "TEXT_MAX", 10_000)
    got = world.archive.text_page("108", 0, 100_000, clean=lambda text: text)
    assert got["truncated"] and got["total"] == 10_000 - module.CUT_TAIL
