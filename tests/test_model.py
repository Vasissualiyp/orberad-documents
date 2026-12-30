"""Ids, tokens, and the parsers of what sources and people send."""

from __future__ import annotations

import pytest

from orberad_documents import model
from orberad_documents.testing import data


def kind(call) -> str:
    with pytest.raises(model.DocError) as error:
        call()
    return error.value.kind


def test_ids():
    assert model.doc_id(101) == "101"
    assert model.doc_id("a.b-c_1") == "a.b-c_1"
    for bad in (True, None, 1.5, "", "a/b", "x" * 65, "a b"):
        assert kind(lambda bad=bad: model.doc_id(bad)) == "bad_request"


def test_refs():
    for text in ("@doc:101", "@docs:101", "doc:101", "101"):
        assert model.parse_ref(text) == "101"
    for text in ("@task:101", "a/b", "", None, "https://archive.example.com/documents/1/"):
        assert model.parse_ref(text) is None


def test_tokens():
    text = "see @doc:101 and @docs:102, not mail@doc:103 or x@doc:104. Again @doc:101."
    assert model.tokens(text) == ["101", "102"]
    assert model.tokens("@doc:" + "a" * 65) == []
    assert model.tokens(" ".join(f"@doc:{i}" for i in range(30))) == [str(i) for i in range(10)]
    assert model.token("101") == "@doc:101"


def test_plain():
    assert model.plain("  a\x00\nb\x7f  ", 10) == "a b"
    assert model.plain(None, 5) == ""
    assert model.plain("abcdef", 3) == "abc"


def test_row_and_full_caps():
    row = model.full_from(
        {
            "id": 5,
            "title": "t" * 500,
            "tags": [{"name": f"n{i}"} for i in range(30)],
            "url": "javascript:alert(1)",
            "created": "yesterday",
            "pages": True,
            "content_len": 3,
            "custom_fields": [{"name": "a", "value": "b"}],
        }
    )
    assert row.id == "5" and len(row.title) == 200 and len(row.tags) == 20
    assert row.url == "" and row.created == "" and row.pages is None
    assert row.content_len == 3 and row.custom_fields == (("a", "b"),)


@pytest.mark.parametrize(
    "bad", [None, {}, {"id": "1"}, {"title": "x"}, {"id": "a/b", "title": "x"}]
)
def test_malformed_rows(bad):
    assert kind(lambda: model.row_from(bad)) == "archive"


def test_the_fixture_data_parses():
    assert [model.full_from(d).id for d in data.DOCS] == [str(i) for i in range(101, 113)]


def test_query():
    q = model.query_from({"q": ["billing"], "tag": ["home", "home", "bills"], "ids": "101,102,101"})
    assert q.q == "billing" and q.tags == ("home", "bills") and q.ids == ("101", "102")
    assert model.query_from({"from": "2030-01-01", "limit": "7"}).limit == 7
    for bad in (
        {"limit": "0"},
        {"limit": "101"},
        {"from": "2030-13-01"},
        {"q": "x" * 201},
        {"tag": ["a"] * 11},
        {"ids": ",".join(str(i) for i in range(101))},
    ):
        assert kind(lambda bad=bad: model.query_from(bad)) == "bad_request"


def test_postmeta():
    meta = model.postmeta_from(
        {"title": " Report ", "tags": ["agent"], "created": "2030-01-02"},
        name="../a/report.pdf",
        mime="application/pdf",
    )
    assert meta.title == "Report" and meta.name == "report.pdf" and meta.created == "2030-01-02"
    for bad in (
        {},
        {"title": ""},
        {"title": 5},
        {"title": "x" * 201},
        {"title": "x", "tags": [""]},
        {"title": "x", "tags": ["a"] * 21},
        {"title": "x", "created": "2030-1-2"},
        {"title": "x", "create_missing_tags": "yes"},
    ):
        assert kind(lambda bad=bad: model.postmeta_from(bad, name="a", mime="b")) == "bad_request"


def test_unknown_error_kind():
    with pytest.raises(ValueError):
        model.DocError("odd", "x")
