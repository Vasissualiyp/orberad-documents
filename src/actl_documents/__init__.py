"""The Documents plugin of agentctl-core."""

from __future__ import annotations

from pathlib import Path
from typing import Any

__version__ = "0.1.0"

_SWEEP_ID = "documents.sweep"


class _Contributor:
    id = "documents"
    owner = "documents"
    requires: tuple[str, ...] = ()
    optional = ("command-bridge", "planner")

    def register(self, api: Any) -> None:
        from agentctl_core.kernel.contrib import AssetBundle, CliCommand, Worker

        from . import mcptool, plannerkind, sentlink, web
        from .node import contribute_node
        from .runtime import Runtime

        rt = Runtime(api)
        contribute_node(api, rt)
        web.contribute(api, rt)
        typed = sentlink.Typed()
        api.points.contribute("core.refs", mcptool.resolver(typed))
        api.bus.subscribe("agent.sent", lambda event: sentlink.link_message(rt, typed, event))
        api.services.provide("documents.archive", rt.archive, version="1.0")
        # leftovers of a crash; core runs workers in the web server only
        api.points.contribute("core.workers", Worker(_SWEEP_ID, lambda stop: rt.stage.sweep()))
        api.points.contribute(
            "core.cli",
            CliCommand(
                name="documents",
                help="find documents of your archive and give them to agents",
                target="actl_documents.cli:COMMAND",
                # an agent reads through the fleet tool, which gives it only what it was given
                inside_agent="refuse",
            ),
        )
        static = Path(__file__).parent / "static"
        if (static / "entry.js").is_file():  # the pages of the plugin
            bundle = AssetBundle("documents", str(static), entries=("entry.js",), css=("docs.css",))
            api.points.contribute("core.assets", bundle)
        kind = plannerkind.item_kind(rt.archive)
        if kind is not None:
            api.points.contribute("planner.item_kinds", kind)


contributor = _Contributor()
