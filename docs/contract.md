# The bridge area `docs`, version 1.0

The source `bridge` reaches an archive through the plugin `command-bridge`: your program ("your
assistant") answers the verbs below. The process contract (one request object on stdin, one envelope
on stdout, exit codes, how bytes travel) is that of command-bridge's own `docs/contract.md`; this
page only says what the area `docs` takes and answers. `src/orberad_documents/testing/fake_docs.py` is
a complete example over made-up data.

## Verbs

`list`, `show`, `text` and `meta` are needed. The others are optional: a verb your program does not
list in `describe` turns its part of the page off.

| Verb | Kind | Params | Answer |
|---|---|---|---|
| `docs.list` | read, ttl 60 | any of `q`, `tags`, `correspondent`, `type`, `date_from`, `date_to`, `ids`, `cursor`, `limit` (1 to 100) | `{"ok", "as_of", "docs": [row], "next": cursor or null, "total": n or null}` |
| `docs.show` | read, ttl 300 | `{"id"}` | `{"ok", "as_of"?, "doc": full}` |
| `docs.text` | read, ttl 300 | `{"id", "max_chars"}` | `{"ok", "id", "text", "truncated": bool}` |
| `docs.meta` | read, ttl 600 | `{}` | `{"ok", "tags": [named], "correspondents": [named], "types": [named]}` |
| `docs.thumb` | bytes | `{"id"}` | envelope `{"ok", "mime", "bytes"}`, then a PNG, JPEG or WebP of at most 512 KiB |
| `docs.file` | bytes | `{"id", "original": bool}` | envelope `{"ok", "mime", "name", "bytes"}`, then the file |
| `docs.upload` | write, bytes in | `{"title", "name", "mime", "tags", "correspondent", "document_type", "created", "create_missing_tags"}` | `{"ok", "task": {"id", "status"}}` |
| `docs.task` | read | `{"id"}` | `{"ok", "task": {"id", "status", "document_id"?, "error"?}}` |

`ids` of `list` narrows the answer to those documents. The plugin asks with up to 100 of them.

`q` is the archive's own full-text search. `tags`, `correspondent` and `type` carry names (an id of
the archive must work too). `date_from` and `date_to` are `YYYY-MM-DD` and include both days.

`original: true` asks for the file as it was filed, not the archive's converted copy. It is only
asked when `describe` says `"original": true` in `verbs["docs.file"]`. A file the archive will not
deliver because of its size answers the error `upstream` with the message `file too large`.

`status` of a task is `pending`, `started`, `success` or `failure`; a success names `document_id`, a
failure says why in `error`.

## Shapes

`named`: `{"id": string, "name": string, "colour": "#rrggbb" or ""}`.

A `row`:

```json
{
  "id": "101",
  "title": "Cleaning agreement",
  "correspondent": {"id": "c1", "name": "Example Cleaning"},
  "document_type": {"id": "y1", "name": "Contract"},
  "tags": [{"id": "t9", "name": "services", "colour": "#e91e63"}],
  "created": "2030-01-22",
  "added": "2030-01-22T09:00:00+00:00",
  "modified": "2030-01-22T10:00:00+00:00",
  "pages": 3,
  "mime": "application/pdf",
  "original_name": "cleaning-agreement.pdf",
  "size": 48213,
  "url": "https://archive.example.com/documents/101/"
}
```

A `full` document is a row with `content_len` (characters of text; 0 when there is none),
`notes_n`, `custom_fields` (`[[name, value]]` or `[{"name", "value"}]`) and `has_archive`.

Ids are strings of `A-Z a-z 0-9 _ . -`, at most 64. `id` and `title` are required; everything else
may be left out. `url` is shown as a link only when it starts with `http://` or `https://`.
`modified` keys the thumbnail cache.

`text` is plain text (OCR text is fine). The plugin asks for up to 2 000 000 characters.

## Errors

| Error kind | What the person sees |
|---|---|
| `not_found` | "no such document" |
| `not_configured`, `unsupported` | "your assistant does not offer documents" |
| `unavailable`, `upstream`, `lock` | "your archive cannot be reached right now" (an older answer is shown with "out of date") |
| `forbidden` | "your assistant refused this" |
| `usage` | "the archive refused the request" |

The program's own message is shown only when it refuses an upload (`usage`, `forbidden`,
`not_found`), cut to 300 characters.

## A fragment of a program

```python
def handle(verb, params):
    if verb == "docs.list":
        docs = search(params.get("q", ""), params.get("limit", 25))
        return {"ok": True, "as_of": now(), "docs": docs, "next": None, "total": len(docs)}
    if verb == "docs.text":
        text = text_of(params["id"])
        limit = params["max_chars"]
        return {"ok": True, "id": params["id"], "text": text[:limit],
                "truncated": len(text) > limit}
```
