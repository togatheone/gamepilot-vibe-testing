"""Experimental, state-driven GamePilot policy for Commandos mission 0001.

It uses normal SDL orders through the opt-in bridge. The route skeleton is
anchored to MAPA.MIS and the existing mission 0001 runtime diagnostics. It is
not a verified full-mission solution yet; active-hostile play in Ruzu remains
the acceptance run.
"""

from __future__ import annotations

import importlib.util
import math
import os
import time
from pathlib import Path


_adapter_path = Path(__file__).with_name("commandos-sdmc-adapter.py")
_adapter_spec = importlib.util.spec_from_file_location("commandos_sdmc_adapter", _adapter_path)
if _adapter_spec is None or _adapter_spec.loader is None:
    raise ImportError(f"Cannot load Commandos adapter at {_adapter_path}")
_adapter_module = importlib.util.module_from_spec(_adapter_spec)
_adapter_spec.loader.exec_module(_adapter_module)


INTERCEPT = (1155.0, 1152.0, 0.0)
SOUTH_BANK = (248.321, 2141.08, 0.0)
EXIT_POINT = (1863.0, 1193.0, 0.0)
BOARD_DISTANCE = 115.0
MOVE_REISSUE_SECONDS = 8.0
KEY_REISSUE_SECONDS = 2.0


def create_adapter():
    return _adapter_module.CommandosAdapter(
        os.environ["GAMEPILOT_COMMAND_DIR"],
        timeout_seconds=float(os.environ.get("GAMEPILOT_COMMAND_TIMEOUT_S", "30")),
    )


def _distance(a: dict, b: dict | tuple | list) -> float:
    if isinstance(b, dict):
        bx, by, bz = b["x"], b["y"], b.get("z", 0.0)
    else:
        bx, by, bz = b
    return math.hypot(a["x"] - bx,
                      (a["y"] - by) * 9.0 / 14.0 - (a["z"] - bz))


def _actors(observation: dict) -> dict[str, dict]:
    return {actor["token"].upper(): actor for actor in observation.get("actors", [])}


def _move(observation: dict, actor: dict, point: tuple[float, float, float],
          tag: str, memory: dict, tolerance: float = 90.0) -> dict | None:
    if actor.get("dead") or actor.get("extracted"):
        return None
    if _distance(actor, point) <= tolerance:
        memory.pop("move_order", None)
        return None
    if actor.get("moving"):
        return None
    if observation.get("selected") != actor["index"]:
        return {"type": "select_actor", "actor": actor["index"]}
    order = {"tag": tag, "actor": actor["index"], "point": list(point)}
    previous = memory.get("move_order")
    now = time.monotonic()
    if previous == order and now - memory.get("move_order_time", now) < MOVE_REISSUE_SECONDS:
        return None
    memory["move_order"] = order
    memory["move_order_time"] = now
    return {
        "type": "move_to", "actor": actor["index"],
        "x": point[0], "y": point[1], "z": point[2],
    }


def _key(observation: dict, actor: dict, key: str, context: str,
         memory: dict, force: bool = False) -> dict | None:
    now = time.monotonic()
    if (not force and memory.get("last_key_context") == context and
            now - memory.get("last_key_time", 0.0) < KEY_REISSUE_SECONDS):
        return None
    if observation.get("selected") != actor["index"]:
        return {"type": "select_actor", "actor": actor["index"]}
    memory["last_key_context"] = context
    memory["last_key_time"] = now
    return {"type": "key", "key": key}


def _boarded(actor: dict, vehicle: dict) -> bool:
    return actor.get("boarded_vehicle") == vehicle["index"]


def _drive_vehicle(actor: dict, vehicle: dict, point: tuple[float, float, float]) -> bool:
    return vehicle.get("vehicle_driver") == actor["index"]


def decide(observation: dict, memory: dict) -> dict:
    if observation.get("complete"):
        return {"done": "success", "summary": "mission 0001 complete", "memory": memory}
    if observation.get("failed"):
        return {"done": "failure", "summary": "mission 0001 failed", "memory": memory}
    if observation.get("mission") != 1 or observation.get("screen") != 6:
        return {"action": None, "summary": "waiting for mission 0001 gameplay", "memory": memory}
    if observation.get("paused") or observation.get("in_game_menu"):
        return {"action": None, "summary": "waiting while mission is paused or menu is open", "memory": memory}

    actors = _actors(observation)
    required = ("LANCHERO", "BALSA", "CONDUC", "CAMION", "ARTIFIC")
    missing = [token for token in required if token not in actors]
    if missing:
        return {"action": None, "summary": "waiting for mission actors: " + ", ".join(missing),
                "memory": memory}

    lanchero, balsa = actors["LANCHERO"], actors["BALSA"]
    conduc, camion, artific = actors["CONDUC"], actors["CAMION"], actors["ARTIFIC"]
    deposit = next((item for item in observation.get("objectives", [])
                    if item["token"].upper() == "DEPOSITO"), None)
    if deposit is None:
        return {"action": None, "summary": "waiting for DEPOSITO objective telemetry", "memory": memory}

    # Capture the truck at the authored CAMION patrol waypoint. The boat and
    # CONDUC approach independently, matching the route validated by the port.
    if not _drive_vehicle(conduc, camion, INTERCEPT):
        if not _boarded(lanchero, balsa):
            if _distance(lanchero, balsa) > BOARD_DISTANCE:
                action = _move(observation, lanchero,
                               (balsa["x"], balsa["y"], balsa["z"]),
                               "board-balsa", memory, BOARD_DISTANCE)
                return {"action": action, "summary": "LANCHERO approaching BALSA", "memory": memory}
            action = _key(observation, lanchero, "x", "board-balsa", memory)
            return {"action": action, "summary": "LANCHERO boarding BALSA", "memory": memory}
        if _distance(lanchero, INTERCEPT) > BOARD_DISTANCE and not lanchero.get("moving"):
            action = _move(observation, lanchero, INTERCEPT, "boat-to-intercept", memory)
            return {"action": action, "summary": "BALSA moving to the authored truck intercept", "memory": memory}
        if _distance(conduc, INTERCEPT) > BOARD_DISTANCE and not conduc.get("moving"):
            action = _move(observation, conduc, INTERCEPT, "conduc-to-intercept", memory)
            return {"action": action, "summary": "CONDUC approaching CAMION patrol route", "memory": memory}
        if _distance(conduc, camion) <= BOARD_DISTANCE:
            action = _key(observation, conduc, "x", "capture-camion", memory)
            return {"action": action, "summary": "CONDUC boarding CAMION", "memory": memory}
        return {"action": None, "summary": "waiting for CAMION to reach the intercept", "memory": memory}

    # Return the ferry for ARTIFIC, carry him to the authored deposit zone,
    # and plant the charge with the normal B input.
    if not deposit.get("completed") and not memory.get("bomb_started"):
        landing = (deposit["x"], deposit["y"] - 100.0, deposit["z"])
        if not _boarded(artific, balsa) and _distance(artific, deposit) <= 250.0:
            if artific.get("planting_bomb"):
                memory["bomb_started"] = True
                return {"action": None, "summary": "ARTIFIC planting the DEPOSITO charge", "memory": memory}
            action = _key(observation, artific, "b", "plant-deposito", memory)
            return {"action": action, "summary": "ARTIFIC placing the time bomb", "memory": memory}
        if not _boarded(artific, balsa):
            if _distance(lanchero, SOUTH_BANK) > BOARD_DISTANCE and not lanchero.get("moving"):
                action = _move(observation, lanchero, SOUTH_BANK, "boat-to-artific", memory)
                return {"action": action, "summary": "BALSA returning for ARTIFIC", "memory": memory}
            if _distance(lanchero, artific) > BOARD_DISTANCE:
                action = _move(observation, lanchero,
                               (artific["x"], artific["y"], artific["z"]),
                               "boat-pickup-artific", memory, BOARD_DISTANCE)
                return {"action": action, "summary": "BALSA approaching ARTIFIC", "memory": memory}
            action = _key(observation, artific, "x", "board-artific", memory)
            return {"action": action, "summary": "ARTIFIC boarding BALSA", "memory": memory}
        if _distance(lanchero, landing) > BOARD_DISTANCE and not lanchero.get("moving"):
            action = _move(observation, lanchero, landing, "boat-to-deposito", memory)
            return {"action": action, "summary": "BALSA carrying ARTIFIC to DEPOSITO", "memory": memory}
        if _boarded(artific, balsa):
            if _distance(artific, landing) <= BOARD_DISTANCE:
                action = _key(observation, artific, "x", "leave-balsa", memory)
                return {"action": action, "summary": "ARTIFIC disembarking near DEPOSITO", "memory": memory}
            return {"action": None, "summary": "waiting for BALSA to reach the landing", "memory": memory}
        if _distance(artific, deposit) > 250.0:
            action = _move(observation, artific, landing, "artific-to-deposito", memory)
            return {"action": action, "summary": "ARTIFIC approaching the DEPOSITO objective", "memory": memory}
        if artific.get("planting_bomb"):
            memory["bomb_started"] = True
            return {"action": None, "summary": "ARTIFIC planting the DEPOSITO charge", "memory": memory}
        action = _key(observation, artific, "b", "plant-deposito", memory)
        return {"action": action, "summary": "ARTIFIC placing the time bomb", "memory": memory}

    # Get ARTIFIC back into the captured truck before sending it to the
    # authored extraction point. The ferry retrieves the two commandos on the
    # southern bank and carries them to the same exit.
    if not _boarded(artific, camion) and not artific.get("extracted"):
        if _distance(artific, camion) > BOARD_DISTANCE and not artific.get("moving"):
            action = _move(observation, artific,
                           (camion["x"], camion["y"], camion["z"]),
                           "artific-to-camion", memory, BOARD_DISTANCE)
            return {"action": action, "summary": "ARTIFIC escaping to captured CAMION", "memory": memory}
        action = _key(observation, artific, "x", "board-artific-camion", memory)
        return {"action": action, "summary": "ARTIFIC boarding captured CAMION", "memory": memory}

    if _drive_vehicle(conduc, camion, EXIT_POINT):
        if _distance(camion, EXIT_POINT) > 180.0 and not camion.get("moving"):
            action = _move(observation, conduc, EXIT_POINT, "truck-to-exit", memory)
            return {"action": action, "summary": "CAMION driving to the authored extraction point", "memory": memory}

    remaining = [actors[token] for token in ("COMANDO", "FRANCOT")
                 if token in actors and not actors[token].get("dead") and
                 not actors[token].get("extracted")]
    if remaining:
        # The raft has room for LANCHERO plus the two commandos. Once the
        # truck leaves, return to their authored starting bank and ferry them.
        if not _boarded(lanchero, balsa):
            if _distance(lanchero, balsa) > BOARD_DISTANCE:
                action = _move(observation, lanchero,
                               (balsa["x"], balsa["y"], balsa["z"]),
                               "lanchero-to-balsa", memory, BOARD_DISTANCE)
                return {"action": action, "summary": "LANCHERO approaching BALSA for squad pickup", "memory": memory}
            action = _key(observation, lanchero, "x", "lanchero-board-balsa", memory)
            return {"action": action, "summary": "LANCHERO boarding BALSA for squad pickup", "memory": memory}
        for commando in remaining:
            if _boarded(commando, balsa):
                continue
            if _distance(commando, balsa) > BOARD_DISTANCE:
                action = _move(observation, lanchero,
                               (commando["x"], commando["y"], commando["z"]),
                               "raft-pickup-" + commando["token"], memory, BOARD_DISTANCE)
                return {"action": action, "summary": "BALSA collecting " + commando["token"], "memory": memory}
            action = _key(observation, commando, "x", "board-raft-" + commando["token"], memory)
            return {"action": action, "summary": commando["token"] + " boarding BALSA", "memory": memory}
        if _distance(lanchero, EXIT_POINT) > BOARD_DISTANCE and not lanchero.get("moving"):
            action = _move(observation, lanchero, EXIT_POINT, "raft-to-exit", memory)
            return {"action": action, "summary": "BALSA carrying the squad to the authored extraction point", "memory": memory}

    return {"action": None, "summary": "waiting for the extraction triggers to finish", "memory": memory}

