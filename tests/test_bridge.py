"""The source `bridge`, over the stand-in and over the real command-bridge with its fake."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from orberad_documents import model, sources
from orberad_documents.bridge import BridgeSource, map_error
from orberad_documents.testing import data
from orberad_documents.testing.standin import Error


@pytest.fixture
def source(bridge_kind):
    return BridgeSource(lambda: bridge_kind.client)


def test_it_is_a_valid_source(source, bridge_kind):
    sources.validate(source, "documents")
    assert source.available()
    assert source.capabilities() == sources.CAPS


def test_every_verb(source, tmp_path):
    page = source.list(model.Query(q="cleaning"))
    assert [d.id for d in page.docs] == ["101"] and page.total == 1 and page.as_of == data.AS_OF
    assert source.show("101").content_len == len(data.TEXTS["101"])
    text = source.text("101", max_chars=50)
    assert text.text == data.TEXTS["101"][:50] and text.truncated
    assert source.meta().tags[0].name == "home"
    thumb = tmp_path / "t"
    assert source.thumb("101", thumb).mime == "image/png"
    assert thumb.read_bytes() == data.png_bytes()
    out = tmp_path / "f"
    info = source.file("101", out, original=True, max_bytes=1_000_000)
    assert info.bytes == out.stat().st_size and info.name.endswith(".pdf")
    path = tmp_path / "up.pdf"
    path.write_bytes(data.pdf_bytes())
    meta = model.postmeta_from({"title": "Report"}, name="up.pdf", mime="application/pdf")
    task = source.upload(path, meta)
    assert source.task(task).status == "pending"
    done = source.task(task)
    assert done.status == "success" and done.document_id == "113"


def test_filters(source):
    assert {d.id for d in source.list(model.Query(tags=("bills",))).docs} == {"102"}
    assert {d.id for d in source.list(model.Query(ids=("103", "104"))).docs} == {"103", "104"}
    first = source.list(model.Query(limit=5))
    assert len(first.docs) == 5 and first.next and first.total == 12


def test_unknown_document_and_too_large(source, tmp_path):
    with pytest.raises(model.DocError) as error:
        source.show("999")
    assert error.value.kind == "not_found"
    with pytest.raises(model.DocError) as error:
        source.file("109", tmp_path / "f", original=False, max_bytes=1000)
    assert error.value.kind == "too_large"


@pytest.mark.parametrize(
    ("kind", "ours"),
    [
        ("not_found", "not_found"),
        ("not_configured", "not_configured"),
        ("unsupported", "not_configured"),
        ("unavailable", "unavailable"),
        ("upstream", "unavailable"),
        ("lock", "unavailable"),
        ("forbidden", "refused"),
        ("usage", "archive"),
        ("surprise", "unavailable"),
    ],
)
def test_error_mapping_never_passes_the_message_on(kind, ours):
    mapped = map_error(Error(kind, "a message naming a title"))
    assert mapped.kind == ours and "title" not in mapped.message


def test_an_upload_refusal_shows_the_archive_reason(standin, tmp_path):
    standin.mode("docs.upload", "fail:usage")
    path = tmp_path / "a"
    path.write_bytes(b"x")
    meta = model.postmeta_from({"title": "t"}, name="a", mime="text/plain")
    with pytest.raises(model.DocError) as error:
        BridgeSource(lambda: standin).upload(path, meta)
    assert error.value.kind == "archive" and "stand-in failure" in error.value.message


def test_a_stale_answer_is_passed_on(standin):
    source = BridgeSource(lambda: standin)
    assert source.list(model.Query()).stale is None
    standin.mode("docs.list", "fail:upstream")
    assert source.list(model.Query()).stale["error"] == "upstream"


def test_the_original_is_downloaded(source, bridge_kind, tmp_path):
    original, archived = tmp_path / "original", tmp_path / "archived"
    got = source.file("101", original, original=True, max_bytes=10**7)
    assert got.name == data.DOCS[0]["original_name"] and original.read_bytes() == data.pdf_bytes(3)
    assert source.file("101", archived, original=False, max_bytes=10**7).name == "101-archived.pdf"


def test_a_download_names_the_plugin_in_the_bridges_log(bridge_tree, fake_bridge, tmp_path):
    fake_bridge.area("docs", "orberad_documents.testing.fake_docs")
    client = fake_bridge.client()
    BridgeSource(lambda: client).file("101", tmp_path / "f", original=True, max_bytes=10**7)
    lines = (fake_bridge.root / "audit.jsonl").read_text().splitlines()
    [line] = [x for x in map(json.loads, lines) if x["verb"] == "docs.file"]
    assert line["caller"] == "documents"


def test_an_upload_names_the_plugin_in_the_bridges_log(bridge_tree, fake_bridge, tmp_path):
    fake_bridge.area("docs", "orberad_documents.testing.fake_docs")
    client = fake_bridge.client()
    (tmp_path / "f.pdf").write_bytes(data.pdf_bytes(1))
    meta = model.PostMeta(title="Report", name="f.pdf", mime="application/pdf")
    BridgeSource(lambda: client).upload(tmp_path / "f.pdf", meta)
    lines = (fake_bridge.root / "audit.jsonl").read_text().splitlines()
    [line] = [x for x in map(json.loads, lines) if x["verb"] == "docs.upload"]
    assert line["caller"] == "documents"


def test_capabilities_follow_describe(standin):
    standin.hide("docs.upload", "docs.thumb", "docs.file")
    caps = BridgeSource(lambda: standin).capabilities()
    assert caps == {"list", "show", "text", "meta", "task"}


def test_without_a_client():
    source = BridgeSource(lambda: None)
    assert not source.available()
    with pytest.raises(model.DocError) as error:
        source.show("101")
    assert error.value.kind == "not_configured"


def test_every_call_names_the_plugin(standin):
    BridgeSource(lambda: standin).show("101")
    assert standin.calls[-1][2]["context_source"] == "documents"


def test_the_message_of_a_failed_task_is_one_short_line():
    answer = {"task": {"id": "t1", "status": "failure", "error": "duplicate\n\x07" + "x" * 500}}
    client = SimpleNamespace(call=lambda *a, **k: answer, Error=Error)
    got = BridgeSource(lambda: client).task("t1")
    assert got.status == "failure" and len(got.error) == 300
    assert "\n" not in got.error and "\x07" not in got.error
