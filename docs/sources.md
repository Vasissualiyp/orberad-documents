# For other plugins

A plugin that uses these declares `documents = ">=0.1,<1"` under `[requires]` in its `plugin.toml`.

## Another source of documents: `documents.sources`

A source is a provider of documents: an object with an `id` (`[a-z][a-z0-9-]{0,39}`), a `label`
and the methods of `orberad_documents.sources.DocumentSource`.

```python
api.points.contribute("documents.sources", MySource())
```

| Method | What it does |
|---|---|
| `available()` | cheap; `False` behaves as "no source" |
| `capabilities()` | a set out of `list show text thumb file original meta upload task`; `list`, `show` and `text` are required |
| `list(query)` | a `model.DocPage`; `query.ids` narrows the answer |
| `show(doc)` | a `model.DocFull` |
| `text(doc, max_chars=n)` | a `model.DocText` |
| `thumb(doc, out)` | writes a PNG, JPEG or WebP of at most 512 KiB to `out` |
| `file(doc, out, original=…, max_bytes=…)` | writes the file to `out`; raises `too_large` over `max_bytes` |
| `meta()` | the tags, correspondents and types |
| `upload(path, meta)` | files the file at `path`, returns a task id |
| `task(task_id)` | a `model.TaskState` |

A method raises `model.DocError` with a kind of `model.ERROR_KINDS`, nothing else. A method for a
capability the source lacks raises `DocError("unsupported", "not offered by this source")`. The
shapes and their limits are those of `model.py` and of [contract.md](contract.md).

The person chooses the source in the config file:

```toml
[plugins.documents]
source = "mysource"
```

## The service `documents.archive` 1.0

`api.services.require("documents.archive", ">=1,<2")` gives the object that does everything with the
active source.

| Method | What it gives |
|---|---|
| `source()` | the active source, or `None` |
| `status()` | `{"source", "label"?, "why"?, "caps"}` |
| `list(query, linked=False)` | the page as JSON, each row with `agents` (who was given it) |
| `show(doc)` | `{"doc", "agents"}` |
| `meta()` | tags, correspondents, types |
| `text_page(doc, offset, limit, clean=None)` | a piece of the text; `clean` (a redaction) is applied to the whole text before the piece is cut |
| `thumb(doc)` | `(bytes, mime)` |
| `task(task_id)` | a `TaskState` |

It serves the person's side. It is not an agent's way in: what an agent may read is decided by the
tool `documents_read`, and nothing else should hand document text to an agent.

## The item `@doc:ID`

- In the browser the drag kind `doc` (payload `{id, label}`) puts `@doc:<id>` into a message box.
- A `@doc:` token in a message a person types in the web gives that agent the document.
- With the planner installed, documents are its item kind `doc`: pinned to groups, with a tab
  "Docs" in its page.

## Events

| Event | Where | Data |
|---|---|---|
| `documents.links` | journal `{"rev", "refs"}`; the browser gets `x.documents.links` | `{"rev"}` |
| `documents.attached` | journal | `{"ref", "id"}` |
| `documents.sent` | journal | `{"ref", "task"}` |

No event carries a title, a file name, a tag or text.
