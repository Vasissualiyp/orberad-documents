"""What `actl mcp` and `actl node call` load: the node operation, the source and the fleet tool.

Core loads the node entry instead of the main one in both, so the fleet tool has to be here."""

from __future__ import annotations

from typing import Any

from agentctl_core.kernel.contrib import NodeOp


def contribute_node(api: Any, rt: Any) -> None:
    """What every process of the plugin has: settings, the node operation and the fleet tool."""
    from agentctl_core.hosts import inventory

    from . import mcptool, nodeop, settings

    api.points.contribute("core.settings", settings.contribution())

    def handle(payload: dict) -> dict:
        return nodeop.handle(payload, paths=rt.paths, own=inventory.own(), settings=rt.settings)

    api.points.contribute("core.node_ops", NodeOp(nodeop.OP, handle))
    mcptool.contribute(api, rt)


class Node:
    id = "documents"
    owner = "documents"
    requires: tuple[str, ...] = ()
    optional = ("command-bridge",)

    def register(self, api: Any) -> None:
        from .runtime import Runtime

        contribute_node(api, Runtime(api))


contributor = Node()
