"""Lazy agent registry. Agents are imported on first use, so the API still starts, and the other agents
still run, when one of them is missing or broken. Tests inject fakes through `overrides`."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Mapping

log = logging.getLogger("kavach.registry")

DEFAULT_PATHS: dict[str, str] = {
    "chameleon": "agents.chameleon.agent:ChameleonAgent",
    "librarian": "agents.librarian.agent:LibrarianAgent",
    "locksmith": "agents.locksmith.agent:LocksmithAgent",
    "translator": "agents.translator.agent:TranslatorAgent",
    "hunter": "agents.hunter.agent:HunterAgent",
    "twin_hunter": "agents.twin_hunter.agent:TwinHunterAgent",
    "victim_sim": "agents.victim_sim.agent:VictimSimAgent",
    "sweeper": "agents.sweeper.agent:SweeperAgent",
    "pathfinder": "agents.pathfinder.agent:PathfinderAgent",
}


class Registry:
    def __init__(
        self,
        paths: Mapping[str, str] | None = None,
        overrides: Mapping[str, type] | None = None,
    ) -> None:
        self._paths = dict(DEFAULT_PATHS if paths is None else paths)
        self._overrides = dict(overrides or {})
        self.errors: dict[str, str] = {}  # agent name -> exception type name (never the message)

    def get(self, name: str) -> type | None:
        """The agent class, or None when it is not importable. Never raises."""
        if name in self._overrides:
            return self._overrides[name]
        spec = self._paths.get(name)
        if spec is None:
            return None
        module_name, _, attr = spec.partition(":")
        try:
            cls = getattr(importlib.import_module(module_name), attr)
        except Exception as e:  # noqa: BLE001 - a broken agent must not take the API down
            self.errors[name] = type(e).__name__
            log.warning("agent %s is unavailable (%s)", name, type(e).__name__)
            return None
        self.errors.pop(name, None)
        return cls

    def available(self) -> dict[str, bool]:
        names = {*self._paths, *self._overrides}
        return {name: self.get(name) is not None for name in sorted(names)}


default_registry = Registry()
