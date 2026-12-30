# orberad-documents

<img src="docs/orberad.svg" align="right" width="72" alt="The logo of Orberad">

A plugin of [Orberad](https://github.com/Vasissualiyp/orberad): find documents of your archive, give them to
agents, and file what agents made.

![The Documents page: search, filters and a grid of documents, one of them given to an agent](docs/screenshots/page.png)

## What it does

- A page "Documents" (keys `g D`): your archive with search, filters by tag, correspondent, type and
  date, a preview of each document, and which agents have it.
- **Give a document to an agent**: from its menu, by dragging it onto the agent (on a phone: hold
  it), from the message box ("From your archive…"), or by typing `@doc:ID` into a message. A sheet
  says what will be put into the agent's folder, and nothing is moved before you confirm.
- A tab "Documents" in an agent's chat: what the agent was given, with Withdraw, and its files, each
  with "Send…" to file it into your archive. A file can also be dragged onto the zone that appears.
- With the planner plugin: a tab "Docs" there, and documents pinned to groups.

## What you need

- Orberad 1.13 or newer (below 2).
- A document archive. The built-in source needs the plugin
  [command-bridge](https://github.com/Vasissualiyp/orberad-command-bridge) 0.2 or newer and a program of yours (your assistant) that
  offers the area `docs`, described in [docs/contract.md](docs/contract.md). The program connects whatever you use, for
  example Paperless. Another plugin can add a source of its own ([docs/sources.md](docs/sources.md)).
- Optional: the plugin [planner](https://github.com/Vasissualiyp/orberad-planner), for the "Docs" tab and documents pinned
  to groups.

Without a source the page says so and nothing runs.

## Install

1. Install [Orberad](https://github.com/Vasissualiyp/orberad).
2. Add the bridge, then this plugin:

   ```sh
   orberad plugin add https://github.com/Vasissualiyp/orberad-command-bridge
   orberad plugin add https://github.com/Vasissualiyp/orberad-documents
   ```

   A bridge installed before must be 0.2 or newer (`orberad plugin update command-bridge`); with an older one the page
   says so and shows no documents.

3. Name your program and the source in `~/.config/orberad/config.toml`
   ([how the bridge runs it](https://github.com/Vasissualiyp/orberad-command-bridge#configuration)):

   ```toml
   [plugins.command-bridge]
   command = ["my-assistant"]

   [plugins.documents]
   source = "bridge"
   ```

4. Run `orberad web restart`.
5. Open **Documents** (keys `g D`): your documents are listed.

On the other machines of your fleet, install the plugin too: files are written and read on the agent's own machine.

**From a checkout** instead of `orberad plugin add`, name the directories in `config.toml`, then restart:

```toml
[plugins]
paths = ["/home/alice/src/orberad-command-bridge", "/home/alice/src/orberad-documents"]
```

**Update, switch off, remove:**

```sh
orberad plugin update documents
orberad plugin disable documents       # and: orberad plugin enable documents
orberad plugin remove documents        # keeps its settings and state; --purge deletes them
orberad web restart                # after any of these
```

A directory named in `paths` cannot be removed with `remove`: take it out of the file. See
[Plugins](https://github.com/Vasissualiyp/orberad/blob/main/docs/plugins.md).

## Use it

On a document, open the menu (`⋯`), choose an agent, read what will be moved and confirm.

![The sheet that says which file goes into which folder before anything moves](docs/screenshots/attach.png)

To file a file of an agent into your archive, open its chat, tab **Documents**, and press **Send…**.

<p>
  <img src="docs/screenshots/send.png" width="45%" alt="Filing a report of an agent: title, tags, correspondent, type and date">
  <img src="docs/screenshots/phone.png" width="24%" alt="The documents as a list on a phone">
</p>

The pictures show made-up data from the test stand-in.

## Settings

In `[plugins.documents]` of `config.toml`.

**Config file only** (the web page shows them and cannot change them), because they pick where
documents come from, which folders may be read, what agents may do, or how much may leave a machine:

| setting | default | meaning |
|---|---|---|
| `source` | empty | the source to use, `bridge` for your assistant; empty: off |
| `out_dirs` | none | more folders of a machine from which agent files may be filed |
| `agent_tools` | `false` | let agents search and read every document |
| `attach_max_mb` | `25` | largest file given to an agent, 1 to 100 |
| `send_max_mb` | `50` | largest file filed into the archive, 1 to 200 |
| `agent_text_chars` | `12000` | characters of text one tool call of an agent answers, 500 to 60000 |

**Also from the web page** (a change counts from the next start of the server, `orberad web restart`):

| setting | default | meaning |
|---|---|---|
| `thumb_cache_mb` | `100` | room for cached thumbnails, 0 to 1000 |

`out_dirs` and `send_max_mb` are read on the machine where the file lies.

## Privacy and security

- Only the owner sees anything of the archive. A viewer device gets nothing, not even titles.
- Giving a document and filing a file take a click by a person, after a sheet that says what moves
  where.
- A document given to an agent becomes a file in `.orberad/uploads/` of its folder, named by its id
  (`document-101.txt`), so that no title reaches file names or event logs. Keep `.orberad/` out of your
  repositories.
- Text that reaches an agent is marked as data that must not be obeyed, and passed through core's
  redaction of secrets. Both lower a risk; neither removes it.
- A file of an agent can be filed only from its folder, its repository, its uploads and outbox, or
  `out_dirs`; only file types an archive takes; never a file whose name or content looks like a key.
- **This is not a sandbox.** An agent runs as you on its machine and can do what you can. These
  rules are about what the plugin itself hands to it and takes from it.
- Text from the archive is shown as text only, never as HTML.
- The plugin stores ids (which agent got which document), never titles or text. It caches thumbnails
  on the server's disk, and `command-bridge` caches answers of your assistant there.
- The plugin itself reaches no network and runs no program.

### What agents can read

An agent reads only the documents **you** gave it: from the page, from the message box, or with
`@doc:ID` typed by you into a message from the web page. A token written by an agent, or inside a
message or a document, gives nothing. The tool is `documents_read`; for anything else it answers one
constant sentence, which does not say whether such a document exists.

To let agents search and read the whole archive, put this into the config file:

```toml
[plugins.documents]
agent_tools = true
```

Withdrawing a document stops further reading through the tool. Files already put into the agent's
folder stay there.

## Command line

`orberad documents --help` lists the subcommands: `ls`, `show`, `attach`, `unlink`, `send` and `task`.
`attach` and `send` need `--yes`. Inside an agent the command is refused.

## Limits / not verified yet

- The tests use a stand-in for the archive. No real assistant and no real Paperless is part of them.
- Withdrawing a document does not remove files already in the agent's folder.
- Redaction of secrets and the "data, do not obey" mark lower a risk; neither removes it.

## For other plugins

Another source, the service `documents.archive`, the item `@doc:ID` and the events:
[docs/sources.md](docs/sources.md). The bridge area `docs`: [docs/contract.md](docs/contract.md).

## Development

A fresh clone needs `orberad` installed with its `dev` extra, and `orberad-command-bridge` cloned
beside this directory (or named by `ORBERAD_BRIDGE`). The browser tests of the planner's "Docs" tab
want `orberad-planner` there too (or `ORBERAD_PLANNER`). Tests that need a missing one are skipped. No
`PYTHONPATH` and no installation of this plugin.

```sh
uv pip install -e '../orberad[dev]'
npm ci                          # for the lint step
python -m pytest                # every test, the browser ones too
python -m pytest -m "not e2e"   # without the browser
scripts/check fast              # lint, unit and JavaScript tests; PYTHON names the interpreter
scripts/check e2e               # browser tests (Playwright); screenshots go to tests/e2e/shots
orberad plugin check .
```

The tests on a real server need `tmux`.

## Licence

AGPL-3.0-or-later. See [LICENSE](LICENSE).
