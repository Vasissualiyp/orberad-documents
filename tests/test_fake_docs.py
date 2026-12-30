"""The fake area `docs`: what its uploads become."""

from __future__ import annotations

import pytest

from orberad_documents.testing import data, fake_docs


def run(tmp_path, verb, params, **request):
    upload = request.pop("upload", None)
    return fake_docs.handle(verb, {"params": params, **request}, upload, state=tmp_path)


def post(tmp_path, title):
    answer = run(tmp_path, "upload", {"title": title}, write=True, upload=b"x")
    return answer["task"]["id"]


def test_a_task_is_pending_then_done(tmp_path):
    first, second = post(tmp_path, "One"), post(tmp_path, "Two")
    assert run(tmp_path, "task", {"id": first})["task"]["status"] == "pending"
    assert run(tmp_path, "task", {"id": first})["task"]["document_id"] == "113"
    run(tmp_path, "task", {"id": second})
    assert run(tmp_path, "task", {"id": second})["task"]["document_id"] == "114"
    assert run(tmp_path, "show", {"id": "113"})["doc"]["title"] == "One"


def test_a_failing_title(tmp_path):
    ident = post(tmp_path, "FAIL please")
    run(tmp_path, "task", {"id": ident})
    got = run(tmp_path, "task", {"id": ident})["task"]
    assert got == {"id": ident, "status": "failure", "error": "duplicate document"}


def test_original_and_the_large_one(tmp_path):
    envelope, body = run(tmp_path, "file", {"id": "101", "original": True})
    assert envelope["name"] == "cleaning-agreement.pdf" and body.startswith(b"%PDF-")
    with pytest.raises(fake_docs.FakeError):
        run(tmp_path, "file", {"id": data.LARGE_ID})


def test_refusals(tmp_path):
    for verb, params in (("upload", {"title": "x"}), ("task", {"id": "no"}), ("show", {"id": "9"})):
        with pytest.raises(fake_docs.FakeError):
            run(tmp_path, verb, params)
