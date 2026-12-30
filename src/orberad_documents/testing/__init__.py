"""Synthetic documents and fakes for tests, screenshots and plugins that build on this one."""

from __future__ import annotations

from pathlib import Path

AREA_TARGET = "orberad_documents.testing.fake_docs"


def fake_command_env(tmp: Path) -> dict[str, str]:
    """The ORBERAD_FAKE_BRIDGE_* values that make the bridge's fake program serve the area
    `docs`."""
    state = Path(tmp) / "fake-bridge-state"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    return {
        "ORBERAD_FAKE_BRIDGE_AREAS": f"docs={AREA_TARGET}",
        "ORBERAD_FAKE_BRIDGE_STATE": str(state),
        "ORBERAD_FAKE_BRIDGE_LOG": str(Path(tmp) / "fake-bridge-calls.jsonl"),
    }
