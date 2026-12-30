"""What the web server gets: routes, rate limits, the live event and the card badge."""

from __future__ import annotations

from typing import Any

from agentctl_core.kernel.contrib import CardField, Policy, RateCategory, Route, SseEvent
from agentctl_core.kernel.lazy import lazy

_BASE = "/api/x/documents/"
_RATES = (
    ("documents", 240),
    ("documents-attach", 10),
    ("documents-send", 6),
    ("documents-check", 60),
)


def _get() -> Policy:
    return Policy(role="owner")


def _post(**extra: Any) -> Policy:
    # audit is None: the handlers write their own line, with numbers and ids only
    return Policy(role="owner", max_body=16384, **extra)


ROUTES = (
    ("GET", "status", "routes_read:get_status", _get()),
    ("GET", "docs", "routes_read:get_docs", _get()),
    ("GET", "meta", "routes_read:get_meta", _get()),
    ("GET", "docs/{id}", "routes_read:get_doc", _get()),
    ("GET", "docs/{id}/text", "routes_read:get_text", _get()),
    ("GET", "docs/{id}/thumb", "routes_read:get_thumb", _get()),
    ("GET", "links", "routes_read:get_links", _get()),
    ("GET", "agents/files", "routes_read:get_agent_files", _get()),
    ("GET", "tasks/{task_id}", "routes_read:get_task", _get()),
    (
        "POST",
        "docs/{id}/attach",
        "routes_write:post_attach",
        _post(human=True, rate="documents-attach"),
    ),
    ("POST", "unlink", "routes_write:post_unlink", _post(human=True)),
    (
        "POST",
        "agents/check",
        "routes_write:post_check",
        _post(rate="documents-check", own_rate=True),
    ),
    (
        "POST",
        "agents/preview",
        "routes_write:post_preview",
        _post(human=True, rate="documents-check"),
    ),
    ("POST", "agents/send", "routes_write:post_send", _post(human=True, rate="documents-send")),
)


def badge(rt: Any, record: Any) -> dict | None:
    """card.x.documents = {"n": how many documents this agent was given}. Reads the links only:
    asking the source whether it is there could start a process for every card."""
    wanted = rt.settings.get("source")
    if not wanted:
        return None
    n = len(rt.links.of(f"{record.host}/{record.key}", wanted))
    return {"n": n} if n else None


def contribute(api: Any, rt: Any) -> None:
    for name, per_minute in _RATES:
        api.points.contribute("core.rate_limits", RateCategory(name, per_minute))
    for method, path, target, policy in ROUTES:
        handler = lazy(f"actl_documents.{target}")
        api.points.contribute("core.routes", Route(method, _BASE + path, handler, policy))
    api.points.contribute(
        "core.sse_events",
        SseEvent(
            name="documents.links",
            scope="all",
            role="owner",
            project=lambda event: {"rev": event.data.get("rev")},
        ),
    )
    api.points.contribute(
        "core.card_fields",
        CardField("documents", lambda record: badge(rt, record), refresh="documents.links"),
    )
