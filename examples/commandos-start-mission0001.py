"""Move a freshly launched Commandos session into mission 0001 briefing/play."""
from __future__ import annotations

import importlib.util
import os
import time
from pathlib import Path

_adapter_path = Path(__file__).with_name("commandos-sdmc-adapter.py")
_spec = importlib.util.spec_from_file_location("commandos_sdmc_adapter", _adapter_path)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load Commandos adapter at {_adapter_path}")
_adapter_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_adapter_module)


def create_adapter():
    return _adapter_module.CommandosAdapter(
        os.environ["GAMEPILOT_COMMAND_DIR"],
        timeout_seconds=float(os.environ.get("GAMEPILOT_COMMAND_TIMEOUT_S", "30")),
        max_state_age_seconds=float(os.environ.get("GAMEPILOT_COMMAND_STATE_STALE_S", "30")),
    )


def _menu_key(observation: dict, memory: dict, key: str,
              transition: str, reached: bool) -> dict | None:
    pending = memory.get("menu_pending")
    if reached:
        if isinstance(pending, dict) and pending.get("transition") == transition:
            memory.pop("menu_pending", None)
        return None
    now = time.monotonic()
    if (isinstance(pending, dict) and pending.get("transition") == transition and
            now - float(pending.get("at", 0.0)) < 1.5):
        return None
    memory["menu_pending"] = {"transition": transition, "at": now}
    return {"action": {"type": "key", "key": key},
            "summary": f"{transition}: sending {key}", "memory": memory}


def decide(observation: dict, memory: dict) -> dict:
    screen = observation.get("screen")
    if observation.get("paused") or observation.get("in_game_menu"):
        now = time.monotonic()
        if now - float(memory.get("pause_escape_at", 0.0)) >= 1.5:
            memory["pause_escape_at"] = now
            return {"action": {"type": "key", "key": "Escape"},
                    "summary": "closing the paused game menu", "memory": memory}
        return {"action": None, "summary": "waiting for the pause menu to close",
                "memory": memory}
    memory.pop("pause_escape_at", None)
    alive_required = {actor.get("token") for actor in observation.get("actors", [])
                      if not actor.get("dead")}
    if (screen == 6 and observation.get("mission") == 1 and
            {"LANCHERO", "BALSA", "CONDUC", "CAMION", "ARTIFIC"} <= alive_required):
        return {"done": "success", "summary": "mission 0001 is ready", "memory": memory}
    if screen == 0:
        action = _menu_key(observation, memory, "Return", "mission_select",
                           reached=(screen == 1))
        if action:
            return action
    if screen == 1:
        if observation.get("mission_selection") != 1:
            action = _menu_key(observation, memory, "Down", "mission_selected",
                               reached=observation.get("mission_selection") == 1)
        else:
            action = _menu_key(observation, memory, "Return", "briefing",
                               reached=(screen == 5))
        if action:
            return action
    if screen == 5:
        action = _menu_key(observation, memory, "Return", "mission",
                           reached=(screen == 6 and observation.get("mission") == 1))
        if action:
            return action
    return {"action": None,
            "summary": f"waiting at screen {screen}, mission selection {observation.get('mission_selection')}",
            "memory": memory}

