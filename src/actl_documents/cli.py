"""The command `actl documents`. Core refuses all of it inside an agent."""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, TextIO

from agentctl_core.agents import rails
from agentctl_core.model.codec import to_dict

from . import actions, runtime
from .model import DocError, plain, query_from

# Control characters but tab and newline: the text of a scanned letter must not be able to
# drive the terminal (escape sequences).
_UNPRINTABLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

_EXIT = {
    "bad_request": 2,
    "not_found": 4,
    "changed": 5,
    "refused": 3,
    "not_configured": 3,
    "unsupported": 3,
}


def terminal_text(text: str) -> str:
    """Text of the archive as it may be printed: no control characters but tab and newline."""
    return _UNPRINTABLE.sub(" ", text.replace("\r\n", "\n"))


def _line(doc: dict) -> str:
    correspondent = (doc.get("correspondent") or {}).get("name", "")
    tags = " ".join("#" + tag["name"] for tag in doc.get("tags") or ())
    return (
        f"▤ {doc['id']:<6} {plain(doc['title'], 40):<40} {plain(correspondent, 20):<20} "
        f"{doc.get('created') or '':<10} {plain(tags, 40)}"
    ).rstrip()


class Command:
    def configure(self, parser: argparse.ArgumentParser) -> None:
        subs = parser.add_subparsers(dest="action", required=True)

        def add(name: str, help: str) -> argparse.ArgumentParser:
            found = subs.add_parser(name, help=help)
            found.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
            return found

        found = add("ls", "search the archive")
        for flag, dest in (("--q", "q"), ("--correspondent", "correspondent"), ("--type", "type")):
            found.add_argument(flag, dest=dest)
        found.add_argument("--tag", action="append", dest="tag")
        found.add_argument("--from", dest="date_from")
        found.add_argument("--to", dest="date_to")
        found.add_argument("--linked", action="store_true")
        found.add_argument("--limit", type=int)
        found = add("show", "one document")
        found.add_argument("id")
        found.add_argument("--text", action="store_true")
        found.add_argument("--max-chars", type=int, default=12000)
        for name, help in (("attach", "give a document to an agent"), ("unlink", "withdraw it")):
            found = add(name, help)
            found.add_argument("id")
            found.add_argument("agent")
            if name == "attach":
                found.add_argument("--file", action="store_true", help="also the file")
                found.add_argument("--yes", action="store_true")
        found = add("send", "file a file of an agent into the archive")
        found.add_argument("agent")
        found.add_argument("path")
        for flag, dest in (
            ("--title", "title"),
            ("--correspondent", "correspondent"),
            ("--type", "document_type"),
            ("--date", "created"),
        ):
            found.add_argument(flag, dest=dest)
        found.add_argument("--tag", action="append", dest="tag")
        found.add_argument("--create-missing-tags", action="store_true")
        found.add_argument("--yes", action="store_true")
        add("task", "what became of a filed file").add_argument("task_id")

    def run(self, args: argparse.Namespace, out: TextIO) -> int:
        try:
            answer, text = _run(runtime.current(), args)
        except DocError as error:
            return _fail(args, error.message, error.kind, _EXIT.get(error.kind, 1))
        # core's own errors pass through: core words them and picks the exit status
        if getattr(args, "json", False):
            print(json.dumps(answer, ensure_ascii=False), file=out)
        else:
            print(text, file=out)
        return 0


def _fail(args: argparse.Namespace, message: str, code: str, status: int) -> int:
    if getattr(args, "json", False):
        print(json.dumps({"error": message, "code": code}), file=sys.stderr)
    else:
        print(f"actl documents: {message}", file=sys.stderr)
    return status


def _ls(rt: Any, args: argparse.Namespace) -> tuple[dict, str]:
    params = {
        key: getattr(args, key)
        for key in ("q", "tag", "correspondent", "type", "date_from", "date_to", "limit")
        if getattr(args, key) is not None
    }
    found = rt.archive.list(query_from(params), linked=args.linked)
    total = found["total"] if found["total"] is not None else len(found["docs"])
    stale = ", out of date" if found.get("stale") else ""
    lines = [_line(d) for d in found["docs"]]
    return found, "\n".join([*lines, f"({total} documents{stale})"])


def _show(rt: Any, args: argparse.Namespace) -> tuple[dict, str]:
    found = rt.archive.show(args.id)
    doc = found["doc"]
    lines = [_line(doc), f"  {doc.get('pages') or '?'} pages, {doc.get('mime') or '?'}"]
    if doc.get("url"):
        lines.append(f"  {doc['url']}")
    if args.text:
        page = rt.archive.text_page(args.id, 0, max(1, min(args.max_chars, 100_000)))
        found = {**found, "text": page["text"], "truncated": page["truncated"]}
        lines += ["", terminal_text(page["text"])]
    return found, "\n".join(lines)


def _run(rt: Any, args: argparse.Namespace) -> tuple[Any, str]:
    if args.action == "ls":
        return _ls(rt, args)
    if args.action == "show":
        return _show(rt, args)
    if args.action == "task":
        state = to_dict(rt.archive.task(args.task_id))
        return state, " ".join(f"{k}={v}" for k, v in state.items() if v)
    actor = rails.cli_actor()
    backend = rt.backend()
    if args.action == "unlink":
        card = actions.card_of(backend, args.agent)
        rev = actions.unlink(rt, card.ref, args.id)
        return {"links_rev": rev}, f"withdrawn from {card.ref}"
    if args.action == "attach":
        if not args.yes:
            text = f"attach puts document {args.id} into the folder of {args.agent}: add --yes"
            raise DocError("bad_request", text)
        done = actions.attach(
            rt, backend, args.agent, args.id, with_file=args.file, original=False, actor=actor
        )
        return done, "\n".join(f["rel"] for f in done["files"])
    if not args.yes:
        raise DocError("bad_request", f"send files {args.path} into your archive: add --yes")
    shown = actions.preview(rt, backend, args.agent, args.path, actor=actor)
    body = {
        "path": args.path,
        "sha256": shown["sha256"],
        "title": args.title or shown["suggestion"]["title"],
        "tags": args.tag or shown["suggestion"]["tags"],
        "correspondent": args.correspondent,
        "document_type": args.document_type,
        "created": args.created,
        "create_missing_tags": args.create_missing_tags,
    }
    done = actions.send(rt, backend, args.agent, body, actor=actor)
    return done, f"{done['status']}: task {done['task_id']}"


COMMAND = Command()
