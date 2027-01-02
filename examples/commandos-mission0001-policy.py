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


# The native mission diagnostic repeatedly captured CAMION at this rendezvous
# in about 23 seconds with 17 hostiles active. Keep CONDUC aboard the BALSA
# until the ferry reaches this point, then try the ordinary boarding input.
INTERCEPT = (1155.0, 1128.0, 0.0)
TRUCK_ROUTE_POINT = INTERCEPT
CONDUC_CLEAR_POINT = (1360.0, 1325.0, 0.0)
# Disembark promptly and start the next objective while the ferry heads back.
FERRY_CLEAR_DISTANCE = 45.0
SOUTH_BANK = (248.321, 2141.08, 0.0)
EXIT_POINT = (1863.0, 1193.0, 0.0)
FOOT_EXIT_POINT = (-30.0, 1933.0, 0.0)
# The bridge build recognizes X inside this exit marker even when the actor's
# direct move has already brought it into the same navmesh cell.
FOOT_EXIT_APPROACH_POINT = FOOT_EXIT_POINT
TRUCK_FERRY_DOCK = EXIT_POINT
# Native route diagnostics use this interior road point as the first verified
# truck order before sending CAMION toward the extraction approach.
TRUCK_SAFE_ROUTE_POINT = (960.0, 800.0, 0.0)
# Used by the alternate truck-dock fallback when the authored exit cannot be
# reached from the ferry's current side.
TRUCK_FERRY_CLEAR_POINT = (1575.0, 1193.0, 0.0)
BOARD_DISTANCE = 115.0
TRUCK_INTERCEPT_ACTIVATION_DISTANCE = 420.0
TRUCK_EXIT_RADIUS = 70.0
MOVE_REISSUE_SECONDS = 8.0
KEY_REISSUE_SECONDS = 2.0
STANCE_REISSUE_SECONDS = 8.0
VEHICLE_TOGGLE_REISSUE_SECONDS = 8.0
MENU_REISSUE_SECONDS = 1.5


def create_adapter():
    return _adapter_module.CommandosAdapter(
        os.environ["GAMEPILOT_COMMAND_DIR"],
        timeout_seconds=float(os.environ.get("GAMEPILOT_COMMAND_TIMEOUT_S", "30")),
        max_state_age_seconds=float(os.environ.get("GAMEPILOT_COMMAND_STATE_STALE_S", "12")),
    )


def _distance(a: dict, b: dict | tuple | list) -> float:
    if isinstance(b, dict):
        bx, by, bz = b["x"], b["y"], b.get("z", 0.0)
    else:
        bx, by, bz = b
    return math.hypot(a["x"] - bx,
                      (a["y"] - by) * 9.0 / 14.0 - (a["z"] - bz))


def _actors(observation: dict) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = {}
    for actor in observation.get("actors", []):
        grouped.setdefault(actor["token"].upper(), []).append(actor)
    actors = {token: candidates[0] for token, candidates in grouped.items()}
    lanchero = actors.get("LANCHERO")
    balsa_candidates = [actor for actor in grouped.get("BALSA", [])
                        if actor.get("vehicle")]
    if lanchero is not None and balsa_candidates:
        actors["BALSA"] = min(balsa_candidates, key=lambda boat: _distance(boat, lanchero))
    return actors


def _move(observation: dict, actor: dict, point: tuple[float, float, float],
          tag: str, memory: dict, tolerance: float = 90.0,
          retarget_while_moving: bool = False,
          fast: bool = False) -> dict | None:
    if actor.get("dead") or actor.get("extracted"):
        return None
    if _distance(actor, point) <= tolerance:
        memory.pop("move_order", None)
        return None
    if actor.get("moving") and not retarget_while_moving:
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
    action = {
        "type": "move_to", "actor": actor["index"],
        "x": point[0], "y": point[1], "z": point[2],
    }
    if fast:
        action["fast"] = True
    return action


def _menu_key(observation: dict, memory: dict, key: str,
              transition: str) -> dict | None:
    screen = observation.get("screen")
    reached = (
        (transition == "title_first_option" and screen == 0 and
         observation.get("title_selection", 0) == 0) or
        (transition == "mission_select" and screen == 1) or
        (transition == "mission_selected" and screen == 1 and
         observation.get("mission_selection") == 1) or
        (transition == "briefing" and screen == 5) or
        (transition == "mission" and screen == 6 and observation.get("mission") == 1)
    )
    pending = memory.get("menu_pending")
    if reached:
        if isinstance(pending, dict) and pending.get("transition") == transition:
            memory.pop("menu_pending", None)
        return None
    now = time.monotonic()
    if (isinstance(pending, dict) and pending.get("transition") == transition and
            now - float(pending.get("at", 0)) < MENU_REISSUE_SECONDS):
        return None
    memory["menu_pending"] = {"transition": transition, "at": now}
    return {"type": "key", "key": key}


def _key(observation: dict, actor: dict, key: str, context: str,
         memory: dict, force: bool = False) -> dict | None:
    now = time.monotonic()
    if key == "c":
        reissue_seconds = STANCE_REISSUE_SECONDS
    elif key == "x":
        # Boarding/disembarking is a toggle. Live bridge telemetry can lag
        # several seconds, so retrying X too quickly boards the actor again.
        reissue_seconds = VEHICLE_TOGGLE_REISSUE_SECONDS
    else:
        reissue_seconds = KEY_REISSUE_SECONDS
    if (not force and memory.get("last_key_context") == context and
            now - memory.get("last_key_time", 0.0) < reissue_seconds):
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


def _defensive_attack(observation: dict, actor: dict, memory: dict,
                     namespace: str = "") -> dict | None:
    if actor.get("dead") or actor.get("extracted"):
        return None
    suffix = f"_{namespace}" if namespace else ""
    attack_key = f"defensive_attack{suffix}"
    hold_key = f"defensive_hold{suffix}"
    hostiles = [item for item in observation.get("actors", [])
                if item.get("hostile") and not item.get("dead") and
                (item.get("attack_target") == actor["index"] or
                 (item.get("attacking") and
                  _distance(item, actor) <= 320.0) or
                 _distance(item, actor) <= 180.0)]
    if not hostiles:
        memory.pop(attack_key, None)
        memory.pop(hold_key, None)
        return None
    previous = memory.get(attack_key, {})

    def threat_priority(item: dict) -> tuple[int, int, int, float]:
        weapon = str(item.get("attack_weapon", "")).upper()
        if "METRALLETA" in weapon or "MACHINE" in weapon:
            weapon_rank = 3
        elif "FUSIL" in weapon or "RIFLE" in weapon or "GEWEHR" in weapon:
            weapon_rank = 2
        elif "PISTOLA" in weapon or "PISTOL" in weapon:
            weapon_rank = 1
        else:
            weapon_rank = 0
        explicit_target = int(item.get("attack_target", -1) == actor["index"])
        active = int(bool(item.get("attacking")))
        health = int(item.get("health", item.get("hp", 100)))
        return (weapon_rank, explicit_target, active, -health -
                _distance(actor, item) / 10000.0)

    target = max(hostiles, key=threat_priority)
    previous_target = next((item for item in hostiles
                            if item["index"] == previous.get("target")), None)
    if (previous_target is not None and
            threat_priority(previous_target)[0] >= threat_priority(target)[0]):
        target = previous_target
    firearms = [weapon for weapon in actor.get("weapons", [])
                if weapon not in ("CUCHILLO", "JERINGA", "GRANADA") and
                actor.get("ammo", {}).get(weapon, -1) != 0]
    if not firearms:
        return None
    weapon = next((candidate for candidate in
                   ("METRALLETA", "FUSIL", "RIFLE", "PISTOLA")
                   if candidate in firearms), firearms[0])
    if actor.get("current_weapon") != weapon:
        return {"type": "select_weapon", "actor": actor["index"],
                "weapon": weapon}
    now = time.monotonic()
    if (previous.get("target") == target["index"] and
            now - float(previous.get("at", 0.0)) < 0.75):
        memory[hold_key] = True
        return None
    memory[attack_key] = {"target": target["index"], "at": now}
    memory.pop(hold_key, None)
    return {"type": "attack", "actor": actor["index"],
            "target": target["index"]}


def _stand_candidates(center: tuple[float, float, float], radius: float,
                      map_size: list[int] | tuple[int, int] | dict | None = None) -> list[list[float]]:
    width = height = 0.0
    if isinstance(map_size, dict):
        width = float(map_size.get("width", 0) or 0)
        height = float(map_size.get("height", 0) or 0)
    elif isinstance(map_size, (list, tuple)) and len(map_size) >= 2:
        width, height = float(map_size[0]), float(map_size[1])

    def clamp_to_map(point: list[float]) -> list[float]:
        if width <= 0 or height <= 0:
            return point
        x, y, z = point
        x = min(max(x, 0.0), width)
        map_y = min(max(y * 9.0 / 14.0 - z, 0.0), height)
        return [x, (map_y + z) * 14.0 / 9.0, z]

    candidates = [clamp_to_map([center[0], center[1], center[2]])]
    for step in range(8):
        angle = step * math.tau / 8.0
        candidates.append(clamp_to_map([center[0] + math.cos(angle) * radius,
                                        center[1] + math.sin(angle) * radius,
                                        center[2]]))
    return candidates


def _same_target(a: list[float], b: list[float], tolerance: float = 1.5) -> bool:
    return len(a) == len(b) and all(abs(float(a[i]) - float(b[i])) <= tolerance
                                    for i in range(3))


def _probe_batch(observation: dict, actor: dict, candidates: list[list[float]],
                 after_sequence: int) -> list[dict] | None:
    probes = observation.get("path_probes", [])
    if len(probes) != len(candidates):
        return None
    ordered = sorted(probes, key=lambda item: item.get("candidate_index", -1))
    if [item.get("candidate_index") for item in ordered] != list(range(len(candidates))):
        return None
    sequence = ordered[0].get("sequence", -1)
    origin = ordered[0].get("origin")
    if sequence <= after_sequence or origin is None:
        return None
    for index, probe in enumerate(ordered):
        if (probe.get("actor") != actor["index"] or
                probe.get("sequence") != sequence or
                not _same_target(probe.get("target", []), candidates[index]) or
                probe.get("origin") is None or
                _distance({"x": probe["origin"][0], "y": probe["origin"][1],
                           "z": probe["origin"][2]},
                          {"x": origin[0], "y": origin[1], "z": origin[2]}) > 2.0):
            return None
    return ordered


def _route_safety_score(probe: dict, hostiles: list[dict]) -> float:
    route = [probe.get("origin", [])] + probe.get("route", [])
    length = float(probe.get("length", 0.0))
    if len(route) < 2 or not hostiles:
        return -length * 0.05
    minimum_clearance = float("inf")
    exposed_samples = 0
    for start, end in zip(route, route[1:]):
        segment_length = _distance(
            {"x": start[0], "y": start[1], "z": start[2]},
            {"x": end[0], "y": end[1], "z": end[2]})
        samples = max(1, int(math.ceil(segment_length / 64.0)))
        for sample in range(1, samples + 1):
            fraction = sample / samples
            point = {"x": start[0] + (end[0] - start[0]) * fraction,
                     "y": start[1] + (end[1] - start[1]) * fraction,
                     "z": start[2] + (end[2] - start[2]) * fraction}
            at_risk = False
            for hostile in hostiles:
                clearance = _distance(point, hostile)
                minimum_clearance = min(minimum_clearance, clearance)
                radius = 420.0 if hostile.get("alerted") or hostile.get("attacking") else 220.0
                if clearance < radius:
                    at_risk = True
            exposed_samples += int(at_risk)
    if minimum_clearance == float("inf"):
        minimum_clearance = 0.0
    return minimum_clearance - exposed_samples * 500.0 - length * 0.05


def _safe_move(observation: dict, actor: dict,
               center: tuple[float, float, float], tag: str, memory: dict,
               radius: float = 75.0,
               completion_distance: float = BOARD_DISTANCE) -> dict | None:
    """Probe nearby foot targets and move to the reachable route with least threat exposure."""
    if actor.get("dead") or actor.get("extracted"):
        return None
    if actor.get("boarded"):
        vehicle = next((item for item in observation.get("actors", [])
                        if item.get("index") == actor.get("boarded_vehicle") and
                        item.get("vehicle") and
                        item.get("vehicle_driver") == actor.get("index")), None)
        if vehicle is None:
            return None
    # Let an issued move finish before asking the bridge for another path batch.
    # If the actor's position stops changing while the engine still marks it
    # moving, treat the order as blocked and re-probe a safe route.
    motion = memory.get("safe_move_motion")
    now = time.monotonic()
    if actor.get("moving"):
        position = [actor["x"], actor["y"], actor.get("z", 0.0)]
        if (not isinstance(motion, dict) or motion.get("tag") != tag or
                _distance(actor, motion.get("position", position)) > 12.0):
            memory["safe_move_motion"] = {
                "tag": tag, "position": position, "at": now}
            return None
        if now - float(motion.get("at", now)) < 3.0:
            return None
    else:
        memory.pop("safe_move_motion", None)
    if _distance(actor, center) <= completion_distance:
        memory.pop("safe_move", None)
        return None
    candidates = _stand_candidates(center, radius, observation.get("map_size"))
    request = memory.get("safe_move")
    current_max = max((probe.get("sequence", -1)
                       for probe in observation.get("path_probes", [])), default=-1)
    if (not isinstance(request, dict) or request.get("tag") != tag or
            request.get("actor") != actor["index"] or
            not _same_target(request.get("center", []), list(center))):
        request = {"tag": tag, "actor": actor["index"], "center": list(center),
                   "candidates": candidates, "after": current_max,
                   "requested_at": time.monotonic()}
        memory["safe_move"] = request
        if observation.get("selected") != actor["index"]:
            return {"type": "select_actor", "actor": actor["index"]}
        request["probe_sent"] = True
        return {"type": "probe_paths", "actor": actor["index"], "targets": candidates}

    probes = _probe_batch(observation, actor, request["candidates"], request["after"])
    if probes is None:
        if (observation.get("selected") == actor["index"] and
                not request.get("probe_sent")):
            request["probe_sent"] = True
            return {"type": "probe_paths", "actor": actor["index"],
                    "targets": request["candidates"]}
        if time.monotonic() - request.get("requested_at", 0.0) > 12.0:
            request["after"] = current_max
            request["requested_at"] = time.monotonic()
            if observation.get("selected") != actor["index"]:
                return {"type": "select_actor", "actor": actor["index"]}
            request["probe_sent"] = True
            return {"type": "probe_paths", "actor": actor["index"],
                    "targets": request["candidates"]}
        return None
    reachable = [probe for probe in probes if probe.get("reachable")]
    if not reachable:
        request["after"] = max((item.get("sequence", -1) for item in probes), default=request["after"])
        request["requested_at"] = time.monotonic()
        request["probe_sent"] = True
        return None
    current_distance = _distance(actor, center)
    progressing = [probe for probe in reachable
                   if _distance({"x": probe["target"][0],
                                 "y": probe["target"][1],
                                 "z": probe["target"][2]}, center)
                   < current_distance - 8.0]
    if not progressing:
        request["after"] = max((item.get("sequence", -1) for item in probes),
                               default=request["after"])
        request["requested_at"] = time.monotonic()
        memory["safe_move"] = request
        return None
    reachable = progressing
    hostiles = [item for item in observation.get("actors", [])
                if item.get("hostile") and not item.get("dead")]
    best = max(reachable, key=lambda probe: _route_safety_score(probe, hostiles))
    memory.pop("safe_move", None)
    memory.pop("safe_move_motion", None)
    target = best["target"]
    return _move(observation, actor, (target[0], target[1], target[2]), tag, memory,
                 tolerance=8.0)


def _evasion_center(actor: dict, observation: dict,
                    distance: float = 320.0) -> tuple[float, float, float] | None:
    critical_health = int(actor.get("health", actor.get("hp", 100))) <= 70
    threats = [item for item in observation.get("actors", [])
               if item.get("hostile") and not item.get("dead") and
               (item.get("attacking") or
                item.get("attack_target") == actor["index"] or
                (critical_health and _distance(actor, item) <= 320.0))]
    if not threats:
        return None
    closest_threat = min(_distance(actor, item) for item in threats)
    # The adapter's live Commandos telemetry uses `hp`; synthetic policy
    # fixtures and some game adapters use `health`. Accept both so an injured
    # actor actually switches to evasive movement under direct fire.
    if closest_threat <= 280.0 and not critical_health:
        return None
    actor_map_y = actor["y"] * 9.0 / 14.0 - actor.get("z", 0.0)
    threat_x = sum(item["x"] for item in threats) / len(threats)
    threat_map_y = sum(item["y"] * 9.0 / 14.0 - item.get("z", 0.0)
                       for item in threats) / len(threats)
    dx = actor["x"] - threat_x
    dy = actor_map_y - threat_map_y
    magnitude = math.hypot(dx, dy)
    if magnitude < 1.0:
        dx, dy, magnitude = -1.0, 0.0, 1.0
    target = (actor["x"] + dx / magnitude * distance,
              (actor_map_y + dy / magnitude * distance +
               actor.get("z", 0.0)) * 14.0 / 9.0,
              actor.get("z", 0.0))
    clamped = _stand_candidates(target, 0.0, observation.get("map_size"))[0]
    return clamped[0], clamped[1], clamped[2]


def decide(observation: dict, memory: dict) -> dict:
    # The native runtime can set both flags in one frame when the objective
    # resolves as the last commandos die. Failure must win that race.
    if observation.get("failed"):
        return {"done": "failure", "summary": "mission 0001 failed", "memory": memory}
    if observation.get("complete"):
        return {"done": "success", "summary": "mission 0001 complete", "memory": memory}
    message = str(observation.get("message", "")).upper()
    if "OBJECTIVES COMPLETE" in message and "PRESS X" in message:
        team_all = [actor for actor in observation.get("actors", [])
                    if actor.get("controllable") and not actor.get("vehicle")]
        if any(actor.get("dead") for actor in team_all):
            return {"done": "failure",
                    "summary": "mission 0001 extraction blocked by a dead commando",
                    "memory": memory}
        team = [actor for actor in observation.get("actors", [])
                if actor.get("controllable") and not actor.get("vehicle") and
                not actor.get("dead")]
        if team and all(actor.get("extracted") for actor in team):
            return {"done": "success",
                    "summary": "mission 0001 objectives complete and team extracted",
                    "memory": memory}
        exit_actors = _actors(observation)
        exit_truck = exit_actors.get("CAMION")
        exit_driver = exit_actors.get("CONDUC")
        # CONDUC is still under fire at the truck exit in live run 096. Extract
        # him before sending the other squad members across the map on foot.
        exit_order = ("CONDUC", "COMANDO", "FRANCOT")
        if (exit_truck and exit_driver and
                _drive_vehicle(exit_driver, exit_truck, EXIT_POINT) and
                not exit_truck.get("extracted") and
                _distance(exit_truck, EXIT_POINT) > TRUCK_EXIT_RADIUS):
            action = _move(observation, exit_driver, EXIT_POINT,
                           "truck-final-exit", memory,
                           retarget_while_moving=True)
            return {"action": action,
                    "summary": "CAMION reaching the exact mission exit",
                    "memory": memory}
        moving_exit_actors = []
        for token in exit_order:
            command = exit_actors.get(token)
            if (not command or command.get("dead") or
                    command.get("extracted")):
                continue
            if command.get("boarded"):
                action = _key(observation, command, "x",
                              f"objective-exit-disembark-{command['token']}",
                              memory)
                return {"action": action,
                        "summary": f"{command['token']} leaving its vehicle at the exit",
                        "memory": memory}
            if command.get("moving") or command.get("extracting"):
                moving_exit_actors.append(command["token"])
                continue
            exit_point = (FOOT_EXIT_POINT if command["token"] in
                          ("COMANDO", "FRANCOT") else EXIT_POINT)
            command_distance = _distance(command, exit_point)
            if command_distance > 65.0:
                action = _move(observation, command, exit_point,
                               f"objective-exit-position-{command['token']}",
                               memory, tolerance=45.0,
                               retarget_while_moving=True)
                return {"action": action,
                        "summary": f"{command['token']} approaching the foot exit",
                        "memory": memory}
            action = _key(observation, command, "x",
                          f"objective-exit-confirm-{command['token']}", memory)
            return {"action": action,
                    "summary": f"{command['token']} entering the mission exit",
                    "memory": memory}
        if moving_exit_actors:
            memory["exit_actors_in_motion"] = moving_exit_actors
        # The truck exit is under heavy fire. Run 103 showed LANCHERO dying
        # while walking the last 45 units there, so bring the ferry team back
        # to the safer south bank and use the foot exit instead.
        artific = exit_actors.get("ARTIFIC")
        lanchero = exit_actors.get("LANCHERO")
        balsa = exit_actors.get("BALSA")
        if (artific and lanchero and balsa and
                not artific.get("dead") and not artific.get("extracted") and
                not lanchero.get("dead") and not lanchero.get("extracted")):
            if not _boarded(lanchero, balsa):
                if _distance(lanchero, balsa) > BOARD_DISTANCE:
                    if not lanchero.get("moving"):
                        action = _move(observation, lanchero,
                                       (balsa["x"], balsa["y"], balsa["z"]),
                                       "extract-lanchero-board-balsa", memory,
                                       BOARD_DISTANCE, fast=True)
                        return {"action": action,
                                "summary": "LANCHERO approaching BALSA for safe extraction",
                                "memory": memory}
                    return {"action": None,
                            "summary": "LANCHERO reaching BALSA for safe extraction",
                            "memory": memory}
                action = _key(observation, lanchero, "x",
                              "extract-lanchero-board-balsa", memory)
                return {"action": action,
                        "summary": "LANCHERO boarding BALSA for safe extraction",
                        "memory": memory}
            ferry_at_safe_bank = _distance(lanchero, SOUTH_BANK) <= BOARD_DISTANCE
            if not _boarded(artific, balsa) and not ferry_at_safe_bank:
                if _distance(lanchero, artific) > BOARD_DISTANCE:
                    if not lanchero.get("moving"):
                        action = _move(observation, lanchero,
                                       (artific["x"], artific["y"], artific["z"]),
                                       "extract-balsa-pickup-artific", memory,
                                       BOARD_DISTANCE, fast=True)
                        return {"action": action,
                                "summary": "BALSA approaching ARTIFIC for safe extraction",
                                "memory": memory}
                    return {"action": None,
                            "summary": "BALSA reaching ARTIFIC for safe extraction",
                            "memory": memory}
                action = _key(observation, artific, "x",
                              "extract-artific-board-balsa", memory)
                return {"action": action,
                        "summary": "ARTIFIC boarding BALSA for safe extraction",
                        "memory": memory}
            if _distance(lanchero, SOUTH_BANK) > BOARD_DISTANCE:
                if not lanchero.get("moving"):
                    action = _move(observation, lanchero, SOUTH_BANK,
                                   "extract-ferry-to-south-bank", memory,
                                   fast=True)
                    return {"action": action,
                            "summary": "BALSA carrying ARTIFIC to the safe south bank",
                            "memory": memory}
                return {"action": None,
                        "summary": "BALSA carrying ARTIFIC to the safe south bank",
                        "memory": memory}
            for command in (artific, lanchero):
                if command.get("boarded"):
                    action = _key(observation, command, "x",
                                  f"extract-{command['token'].lower()}-disembark-south-bank",
                                  memory)
                    return {"action": action,
                            "summary": f"{command['token']} disembarking at the safe south bank",
                            "memory": memory}
        for token in ("ARTIFIC", "LANCHERO"):
            command = exit_actors.get(token)
            if (not command or command.get("dead") or command.get("extracted") or
                    _distance(command, SOUTH_BANK) > 340.0):
                continue
            if command.get("moving") or command.get("extracting"):
                moving_exit_actors.append(token)
                continue
            if _distance(command, FOOT_EXIT_POINT) > 65.0:
                action = _move(observation, command, FOOT_EXIT_POINT,
                               f"safe-bank-foot-exit-{token.lower()}", memory,
                               tolerance=45.0, retarget_while_moving=True)
            else:
                action = _key(observation, command, "x",
                              f"safe-bank-foot-exit-confirm-{token.lower()}", memory)
            return {"action": action,
                    "summary": f"{token} entering the safe foot exit",
                    "memory": memory}
        if moving_exit_actors:
            return {"action": None,
                    "summary": "team members moving through mission exits: " +
                               ", ".join(moving_exit_actors),
                    "memory": memory}
        return {"action": None,
                "summary": "waiting for mission-complete confirmation",
                "memory": memory}
    screen = observation.get("screen")
    if screen == 0:
        if observation.get("title_selection", 0) != 0:
            action = _menu_key(observation, memory, "Up", "title_first_option")
            if action:
                return {"action": action,
                        "summary": "selecting mission menu after restart",
                        "memory": memory}
        action = _menu_key(observation, memory, "Return", "mission_select")
        if action:
            return {"action": action, "summary": "opening mission selection", "memory": memory}
    if screen == 1:
        if observation.get("mission_selection") != 1:
            action = _menu_key(observation, memory, "Down", "mission_selected")
            if action:
                return {"action": action, "summary": "selecting mission 0001", "memory": memory}
        else:
            action = _menu_key(observation, memory, "Return", "briefing")
            if action:
                return {"action": action, "summary": "opening mission 0001 briefing", "memory": memory}
    if screen == 5:
        if observation.get("mission") != 1:
            action = _menu_key(observation, memory, "Escape", "mission_select")
            if action:
                return {"action": action,
                        "summary": "returning to mission selection",
                        "memory": memory}
        else:
            action = _menu_key(observation, memory, "Return", "mission")
            if action:
                return {"action": action, "summary": "starting mission 0001", "memory": memory}
    if observation.get("mission") != 1 or screen != 6:
        return {"action": None, "summary": "waiting for mission 0001 gameplay", "memory": memory}
    if observation.get("paused") or observation.get("in_game_menu"):
        return {"action": None, "summary": "waiting while mission is paused or menu is open", "memory": memory}

    actors = _actors(observation)
    required = ("LANCHERO", "BALSA", "CONDUC", "CAMION", "ARTIFIC")
    missing = [token for token in required if token not in actors]
    if missing:
        return {"action": None, "summary": "waiting for mission actors: " + ", ".join(missing),
                "memory": memory}
    dead_required = [token for token in required if actors[token].get("dead")]
    if dead_required:
        attempts = int(memory.get("restart_attempts", 0))
        if attempts < 1:
            memory.clear()
            memory["restart_attempts"] = attempts + 1
            memory["restart_pending"] = True
            return {"action": {"type": "key", "key": "Escape"},
                    "summary": "restarting mission after required actor loss: " +
                               ", ".join(dead_required),
                    "memory": memory}
        return {"done": "failure",
                "summary": "mission failed: required actor down: " + ", ".join(dead_required),
                "memory": memory}
    if memory.get("restart_pending"):
        attempts = int(memory.get("restart_attempts", 0))
        memory.clear()
        memory["restart_attempts"] = attempts

    lanchero, balsa = actors["LANCHERO"], actors["BALSA"]
    conduc, camion, artific = actors["CONDUC"], actors["CAMION"], actors["ARTIFIC"]
    deposit = next((item for item in observation.get("objectives", [])
                    if item["token"].upper() == "DEPOSITO"), None)
    deposit_completed = bool(deposit and deposit.get("completed"))
    # Confirm the ferry transition before threat handling. Otherwise a hostile
    # response can consume the step after X already disembarked CONDUC, leaving
    # the ferry phase pending and causing the next step to press X again.
    if (memory.get("conduc_ferry_phase") == "disembarking" and
            not _boarded(conduc, balsa)):
        memory["conduc_ferried"] = True
        memory.pop("conduc_ferry_phase", None)
    seat = camion.get("seat0_entry") or camion
    if (memory.get("conduc_ferried") and
            not memory.get("conduc_captured_camion") and
            not conduc.get("boarded") and
            not _boarded(conduc, camion) and
            _distance(conduc, seat) <= 82.0):
        action = _key(observation, conduc, "x", "capture-camion", memory)
        return {"action": action, "summary": "CONDUC boarding CAMION",
                "memory": memory}
    # Finish ferry transitions before reacting to combat. While CONDUC is
    # aboard, he must disembark; after that, he must leave the boat's pickup
    # radius before LANCHERO starts the return leg.
    ferry_priority = (
        _boarded(conduc, balsa) or
        (memory.get("conduc_ferried") and
         not memory.get("conduc_clear_of_balsa")))
    # Infer vehicle control directly from telemetry as well as memory. A fresh
    # GamePilot process may attach to an already-running mission without a
    # checkpoint, and must not interrupt the driver's first route order.
    truck_capture_priority = (
        memory.get("conduc_ferried") and
        not memory.get("conduc_captured_camion"))
    truck_priority = (
        (_drive_vehicle(conduc, camion, EXIT_POINT) and
         _boarded(conduc, camion)) or
        (memory.get("conduc_captured_camion") and
         not memory.get("truck_exit_arrived")))
    vehicle_priority = ferry_priority or truck_capture_priority or truck_priority
    under_direct_foot_fire = (
        not conduc.get("boarded") and any(
            item.get("hostile") and not item.get("dead") and
            ((item.get("attack_target") == conduc["index"] or
              item.get("attacking")) and _distance(item, conduc) <= 180.0)
            for item in observation.get("actors", []))
    )
    critical_conduc_health = int(conduc.get("health", conduc.get("hp", 100))) <= 70
    critical_conduc_hp = int(conduc.get("health", conduc.get("hp", 100)))
    critical_evasion_count = int(memory.get("conduc_critical_evasion_count", 0))
    critical_evasion_limit = 3 if critical_conduc_hp <= 50 else 1
    critical_threat_close = any(
        item.get("hostile") and not item.get("dead") and
        (item.get("attacking") or item.get("attack_target") == conduc["index"]) and
        _distance(conduc, item) <= 180.0
        for item in observation.get("actors", []))
    critical_evasion_available = (
        vehicle_priority and critical_conduc_health and
        critical_threat_close and
        not conduc.get("boarded") and
        critical_evasion_count < critical_evasion_limit)
    if not vehicle_priority or critical_evasion_available:
        evasion_center = _evasion_center(
            conduc, observation,
            distance=(420.0 if critical_conduc_hp <= 50 else 240.0)
            if critical_evasion_available else 320.0)
    else:
        evasion_center = None
    if evasion_center is not None:
        previous_move = memory.get("move_order", {})
        safe_evasion_active = (
            isinstance(memory.get("safe_move"), dict) and
            memory["safe_move"].get("tag") == "conduc-active-fire-evasion"
        )
        if (conduc.get("moving") and
                previous_move.get("tag") == "conduc-active-fire-evasion"):
            evasion_action = None
        elif critical_evasion_available or safe_evasion_active:
            evasion_action = _safe_move(
                observation, conduc, evasion_center,
                "conduc-active-fire-evasion", memory,
                radius=260.0 if critical_conduc_hp <= 50 else 160.0,
                completion_distance=110.0)
        else:
            evasion_action = _move(
                observation, conduc, evasion_center,
                "conduc-active-fire-evasion", memory, tolerance=80.0,
                retarget_while_moving=True)
        if (evasion_action or conduc.get("moving") or
                memory.get("move_order", {}).get("tag") ==
                "conduc-active-fire-evasion" or
                safe_evasion_active or
                (critical_evasion_available and
                 isinstance(memory.get("safe_move"), dict) and
                 memory["safe_move"].get("tag") ==
                 "conduc-active-fire-evasion")):
            if critical_evasion_available and evasion_action:
                memory["conduc_critical_evasion_used"] = True
                if evasion_action.get("type") == "move_to":
                    memory["conduc_critical_evasion_count"] = critical_evasion_count + 1
            return {"action": evasion_action,
                    "summary": "CONDUC evading active hostile fire",
                    "memory": memory}
    defensive_action = (None if vehicle_priority and not under_direct_foot_fire else
                        _defensive_attack(observation, conduc, memory))
    if defensive_action:
        return {"action": defensive_action,
                "summary": "CONDUC defending against nearby hostile fire",
                "memory": memory}
    if vehicle_priority:
        memory.pop("defensive_hold", None)
    elif memory.pop("defensive_hold", False):
        return {"action": None,
                "summary": "CONDUC holding position to finish defensive fire",
                "memory": memory}
    if memory.get("truck_exit_started") and "truck_exit_order_time" not in memory:
        # Older checkpoints used this flag only after an exit order had been
        # issued; treat those sessions as past the new route-confirmation gate.
        memory["truck_exit_arrived"] = True
    if _drive_vehicle(conduc, camion, EXIT_POINT) and _boarded(conduc, camion):
        memory["conduc_captured_camion"] = True
        memory["conduc_capture_confirmations"] = (
            int(memory.get("conduc_capture_confirmations", 0)) + 1)
    elif not memory.get("truck_exit_started"):
        memory["conduc_capture_confirmations"] = 0
    conduc_captured = memory.get("conduc_captured_camion", False)
    if conduc_captured and not memory.get("truck_exit_started"):
        if not conduc.get("boarded"):
            memory["conduc_capture_confirmations"] = 0
            memory["truck_drive_route_started"] = False
            memory["truck_drive_route_order_sent"] = False
            memory.pop("truck_drive_start_position", None)
            memory.pop("move_order", None)
            seat = camion.get("seat0_entry") or camion
            if _distance(conduc, seat) <= 82.0:
                action = _key(observation, conduc, "x", "recapture-camion",
                              memory, force=True)
                return {"action": action,
                        "summary": "CONDUC reboarding CAMION after missed order",
                        "memory": memory}
            seat_point = (tuple(seat) if isinstance(seat, (list, tuple)) else
                          (seat["x"], seat["y"], seat.get("z", 0.0)))
            action = _move(observation, conduc, seat_point,
                           "recapture-camion", memory,
                           tolerance=82.0, retarget_while_moving=True)
            return {"action": action,
                    "summary": "CONDUC returning to CAMION",
                    "memory": memory}
        if memory.get("conduc_capture_confirmations", 0) < 2:
            return {"action": None,
                    "summary": "confirming CONDUC is seated in CAMION",
                    "memory": memory}
        if not memory.get("truck_drive_route_started"):
            memory["truck_drive_start_position"] = [
                camion["x"], camion["y"], camion["z"]]
            memory["truck_drive_route_started"] = True
            memory["move_order"] = None
        start = memory.get("truck_drive_start_position")
        driven = _distance(camion, start) if start else 0.0
        if (driven >= 60.0 or
                _distance(camion, TRUCK_SAFE_ROUTE_POINT) <= 90.0 or
                _distance(camion, EXIT_POINT) <= 180.0):
            memory["truck_drive_route_ready"] = True
        if not memory.get("truck_drive_route_ready"):
            if not memory.get("truck_drive_route_order_sent"):
                # Start with the interior road waypoint used by the native
                # truck-route diagnostic. The ferry dock is not a safe first
                # vehicle order and caused CONDUC to be dropped from CAMION.
                action = _move(observation, conduc, TRUCK_SAFE_ROUTE_POINT,
                               "truck-route-warmup", memory,
                               retarget_while_moving=True, fast=True)
                if action and action.get("type") == "move_to":
                    memory["truck_drive_route_order_sent"] = True
                    memory["truck_drive_route_order_time"] = time.monotonic()
                if action:
                    return {"action": action,
                            "summary": "CAMION taking the verified first route leg",
                            "memory": memory}
            if camion.get("moving"):
                return {"action": None,
                        "summary": "waiting for CAMION to clear the first route leg",
                        "memory": memory}
            if (memory.get("truck_drive_route_order_sent") and
                    time.monotonic() - memory.get("truck_drive_route_order_time", 0.0)
                    >= MOVE_REISSUE_SECONDS):
                memory["truck_drive_route_order_sent"] = False
                memory.pop("move_order", None)
            return {"action": None,
                    "summary": "waiting for CAMION to move before retargeting",
                    "memory": memory}

        if deposit_completed:
            if camion.get("extracted") or _distance(camion, EXIT_POINT) <= TRUCK_EXIT_RADIUS:
                memory["truck_exit_started"] = True
                memory["truck_exit_arrived"] = True
            else:
                action = _move(observation, conduc, EXIT_POINT,
                               "truck-to-exit", memory,
                               retarget_while_moving=True, fast=True)
                if action and action.get("type") == "move_to":
                    memory["truck_exit_started"] = True
                    memory["truck_exit_order_time"] = time.monotonic()
                if action:
                    return {"action": action,
                            "summary": "CAMION driving toward extraction after capture",
                            "memory": memory}
        else:
            memory.pop("truck_exit_started", None)
            memory.pop("truck_exit_order_time", None)
    if conduc_captured and memory.get("truck_exit_started") and not memory.get("truck_exit_arrived"):
        if camion.get("extracted") or _distance(camion, EXIT_POINT) <= TRUCK_EXIT_RADIUS:
            memory["truck_exit_arrived"] = True
        elif camion.get("moving"):
            return {"action": None,
                    "summary": "waiting for CAMION to reach extraction",
                    "memory": memory}
        elif _drive_vehicle(conduc, camion, EXIT_POINT) and _boarded(conduc, camion):
            if time.monotonic() - memory.get("truck_exit_order_time", 0.0) >= MOVE_REISSUE_SECONDS:
                memory["truck_exit_started"] = False
                memory.pop("move_order", None)
            else:
                return {"action": None,
                        "summary": "waiting for CAMION exit route to begin",
                        "memory": memory}
        elif not conduc.get("boarded") and _distance(conduc, camion.get("seat0_entry") or camion) <= 82.0:
            memory["truck_exit_started"] = False
            memory["conduc_capture_confirmations"] = 0
            memory["truck_drive_route_started"] = False
            memory["truck_drive_route_order_sent"] = False
            memory.pop("truck_drive_start_position", None)
            memory.pop("move_order", None)
            action = _key(observation, conduc, "x", "recapture-camion", memory, force=True)
            return {"action": action,
                    "summary": "CONDUC reboarding CAMION after missed drive order",
                    "memory": memory}
        else:
            return {"action": None,
                    "summary": "waiting for CAMION extraction state",
                    "memory": memory}
    if deposit is None:
        return {"action": None, "summary": "waiting for DEPOSITO objective telemetry", "memory": memory}

    # A stopped/restarted GamePilot process may not have a checkpoint. Infer
    # this completed ferry leg from the two distinct bank positions.
    if (not memory.get("conduc_ferried") and not _boarded(conduc, balsa) and
            _distance(conduc, SOUTH_BANK) > 900.0 and
            _distance(conduc, INTERCEPT) <= 250.0):
        memory["conduc_ferried"] = True

    # Capture the truck at the authored CAMION patrol waypoint. The boat and
    # CONDUC approach independently, matching the route validated by the port.
    if not conduc_captured:
        if (not memory.get("conduc_ferried") and
                not _boarded(lanchero, balsa)):
            if _distance(lanchero, balsa) > BOARD_DISTANCE:
                action = _move(observation, lanchero,
                               (balsa["x"], balsa["y"], balsa["z"]),
                               "board-balsa", memory, BOARD_DISTANCE)
                return {"action": action, "summary": "LANCHERO approaching BALSA", "memory": memory}
            action = _key(observation, lanchero, "x", "board-balsa", memory)
            return {"action": action, "summary": "LANCHERO boarding BALSA", "memory": memory}
        if not memory.get("conduc_ferried"):
            if not _boarded(conduc, balsa):
                if _distance(lanchero, SOUTH_BANK) > BOARD_DISTANCE and not lanchero.get("moving"):
                    action = _move(observation, lanchero, SOUTH_BANK,
                                   "boat-to-conduc", memory, fast=True)
                    return {"action": action, "summary": "BALSA returning to ferry CONDUC", "memory": memory}
                if _distance(conduc, balsa) > BOARD_DISTANCE and not conduc.get("moving"):
                    action = _move(observation, conduc,
                                   (balsa["x"], balsa["y"], balsa["z"]),
                                   "conduc-to-balsa", memory, BOARD_DISTANCE)
                    return {"action": action, "summary": "CONDUC approaching BALSA", "memory": memory}
                action = _key(observation, conduc, "x", "board-conduc-balsa", memory)
                return {"action": action, "summary": "CONDUC boarding BALSA", "memory": memory}
            if _distance(lanchero, INTERCEPT) > BOARD_DISTANCE:
                action = _move(observation, lanchero, INTERCEPT,
                               "boat-to-truck-rendezvous", memory,
                               tolerance=BOARD_DISTANCE,
                               retarget_while_moving=True, fast=True)
                if action:
                    return {"action": action,
                            "summary": "BALSA crossing to the CAMION rendezvous",
                            "memory": memory}
            if _distance(lanchero, INTERCEPT) > BOARD_DISTANCE or lanchero.get("moving"):
                return {"action": None, "summary": "waiting for BALSA to reach the north bank", "memory": memory}
            memory["conduc_ferry_phase"] = "disembarking"
            action = _key(observation, conduc, "x", "leave-balsa-conduc", memory)
            return {"action": action, "summary": "CONDUC disembarking near the truck route", "memory": memory}
        if memory.get("conduc_ferried"):
            if not memory.get("conduc_clear_of_balsa"):
                if (not _boarded(conduc, balsa) and
                        _distance(conduc, balsa) >= FERRY_CLEAR_DISTANCE):
                    memory["conduc_clear_of_balsa"] = True
                else:
                    if _boarded(conduc, balsa):
                        action = _key(observation, conduc, "x",
                                      "clear-balsa-disembark", memory)
                        return {"action": action,
                                "summary": "CONDUC disembarking again to clear BALSA",
                                "memory": memory}
                    action = _safe_move(
                        observation, conduc, CONDUC_CLEAR_POINT,
                        "conduc-clearing-balsa", memory, radius=85.0)
                    if action:
                        return {"action": action,
                                "summary": "CONDUC moving clear of BALSA before its return",
                                "memory": memory}
                    return {"action": None,
                            "summary": "waiting for CONDUC to clear BALSA",
                            "memory": memory}
            # Keep BALSA parked on the north bank while CONDUC walks to the
            # truck. Returning it early crossed CONDUC's route and re-boarded
            # him before he could reach CAMION. Once the driver seat is
            # confirmed, BALSA can return for ARTIFIC.
            if (memory.get("conduc_captured_camion") and
                    not memory.get("balsa_return_started")):
                return_distance = _distance(lanchero, SOUTH_BANK)
                previous_order = memory.get("move_order", {})
                if return_distance <= BOARD_DISTANCE:
                    memory["balsa_return_started"] = True
                elif previous_order.get("tag") == "balsa-return-after-conduc":
                    memory["balsa_return_started"] = True
                elif not lanchero.get("moving"):
                    action = _move(observation, lanchero, SOUTH_BANK,
                                   "balsa-return-after-conduc", memory,
                                   fast=True)
                    if action and action.get("type") == "move_to":
                        memory["balsa_return_started"] = True
                    if action:
                        return {"action": action,
                                "summary": "BALSA returning south after CONDUC disembarks",
                                "memory": memory}

            map_size = observation.get("map_size") or (0, 0)
            if isinstance(map_size, dict):
                width, height = map_size.get("width", 0), map_size.get("height", 0)
            else:
                width, height = (map_size[0], map_size[1]) if len(map_size) >= 2 else (0, 0)
            truck_in_bounds = (width > 0 and height > 0 and
                               0 <= camion["x"] < width and 0 <= camion["y"] < height)
            seat = camion.get("seat0_entry")
            seat_target = (tuple(seat) if seat is not None else
                           (camion["x"], camion["y"], camion["z"]))
            seat_distance = _distance(conduc, seat_target)
            truck_stationary_too_long = False
            if camion.get("moving"):
                memory.pop("camion_stationary_since", None)
            else:
                stationary_since = memory.setdefault(
                    "camion_stationary_since", time.monotonic())
                truck_stationary_too_long = (
                    time.monotonic() - stationary_since >= 3.0)
                if truck_stationary_too_long:
                    # A static CAMION cannot meet a waypoint intercept. Let
                    # CONDUC approach its live driver-seat position instead
                    # of waiting exposed at the predicted route crossing.
                    memory["conduc_approach_done"] = True
                    memory["truck_intercept_active"] = True

            # Stage at the truck's next authored waypoint while it is still
            # approaching. If the truck reaches the staging radius before the
            # waypoint order settles, switch directly to the live seat target.
            if not memory.get("conduc_approach_done"):
                if truck_in_bounds and seat_distance <= TRUCK_INTERCEPT_ACTIVATION_DISTANCE:
                    memory["conduc_approach_done"] = True
                    memory["truck_intercept_active"] = True
                elif _distance(conduc, TRUCK_ROUTE_POINT) <= 45.0:
                    memory["conduc_approach_done"] = True
                elif not conduc.get("moving"):
                    action = _safe_move(
                        observation, conduc, TRUCK_ROUTE_POINT,
                        "conduc-to-next-camion-route-point", memory,
                        radius=90.0, completion_distance=45.0)
                    return {"action": action,
                            "summary": "CONDUC routing safely to the next CAMION waypoint",
                            "memory": memory}
                else:
                    return {"action": None,
                            "summary": "CONDUC following the next CAMION route point",
                            "memory": memory}

            if truck_in_bounds and seat_distance <= TRUCK_INTERCEPT_ACTIVATION_DISTANCE:
                memory["truck_intercept_active"] = True
            if not truck_in_bounds:
                return {"action": None,
                        "summary": "waiting for CAMION to enter loaded map bounds",
                        "memory": memory}
            if not memory.get("truck_intercept_active"):
                return {"action": None,
                        "summary": "waiting for CAMION to enter interception radius",
                        "memory": memory}
            if seat_distance <= 82.0:
                action = _key(observation, conduc, "x", "capture-camion", memory)
                return {"action": action, "summary": "CONDUC boarding CAMION", "memory": memory}
            if truck_stationary_too_long:
                action = _safe_move(observation, conduc, seat_target,
                                    "conduc-to-stationary-camion", memory,
                                    radius=90.0)
                return {"action": action,
                        "summary": "CONDUC routing safely to stationary CAMION",
                        "memory": memory}
            action = _move(observation, conduc, seat_target,
                           "conduc-dynamic-camion-intercept", memory,
                           tolerance=82.0, retarget_while_moving=True)
            return {"action": action,
                    "summary": f"CONDUC approaching CAMION driver seat ({seat_distance:.1f})",
                    "memory": memory}

    # Return the ferry for ARTIFIC, carry him to the authored deposit zone,
    # and plant the charge with the normal B input.
    if not deposit.get("completed"):
        landing = (deposit["x"], deposit["y"] - 100.0, deposit["z"])
        if not _boarded(artific, balsa) and _distance(artific, deposit) <= 250.0:
            if (not memory.get("bomb_started") and
                    not artific.get("planting_bomb", False) and
                    not artific.get("crawling", False)):
                action = _key(observation, artific, "c",
                              "artific-crawl-at-deposito", memory)
                # Wait for crawling telemetry before cursor or bomb actions.
                return {"action": action,
                        "summary": "ARTIFIC crawling at DEPOSITO",
                        "memory": memory}
            if artific.get("planting_bomb"):
                memory["bomb_started"] = True
            artific_health = int(artific.get("health", artific.get("hp", 100)))
            if (not memory.get("bomb_started") and artific_health <= 70 and
                    not memory.get("artific_critical_evasion_used")):
                evasion_center = _evasion_center(
                    artific, observation, distance=140.0)
                if evasion_center is not None:
                    action = _move(observation, artific, evasion_center,
                                   "artific-critical-evasion", memory,
                                   tolerance=35.0, retarget_while_moving=True)
                    if action and action.get("type") == "move_to":
                        memory["artific_critical_evasion_used"] = True
                    return {"action": action,
                            "summary": "ARTIFIC escaping immediate danger before the bomb",
                            "memory": memory}
            if not memory.get("bomb_started") and not memory.get("bomb_cursor_positioned"):
                action = _move(observation, artific,
                               (artific["x"], artific["y"], artific.get("z", 0.0)),
                               "position-cursor-on-artific-for-bomb", memory,
                               tolerance=-1.0)
                if action and action.get("type") == "move_to":
                    memory["bomb_cursor_positioned"] = True
                if action:
                    return {"action": action,
                            "summary": "placing bomb cursor on ARTIFIC",
                            "memory": memory}
                if not memory.get("bomb_cursor_positioned"):
                    return {"action": None,
                            "summary": "waiting to position bomb cursor on ARTIFIC",
                            "memory": memory}
            if not memory.get("bomb_started"):
                action = _key(observation, artific, "b", "plant-deposito", memory)
                return {"action": action, "summary": "ARTIFIC placing the time bomb", "memory": memory}
            if artific.get("planting_bomb"):
                return {"action": None,
                        "summary": "ARTIFIC planting the DEPOSITO charge",
                        "memory": memory}
            if not _boarded(artific, balsa):
                action = _key(observation, artific, "x", "board-balsa-after-bomb", memory)
                return {"action": action,
                        "summary": "ARTIFIC boarding BALSA after planting the bomb",
                        "memory": memory}
        if not memory.get("bomb_started"):
            if not _boarded(artific, balsa):
                if _distance(lanchero, SOUTH_BANK) > BOARD_DISTANCE and not lanchero.get("moving"):
                    action = _move(observation, lanchero, SOUTH_BANK,
                                   "boat-to-artific", memory, fast=True)
                    return {"action": action, "summary": "BALSA returning for ARTIFIC", "memory": memory}
                if _distance(lanchero, artific) > BOARD_DISTANCE:
                    action = _move(observation, lanchero,
                                   (artific["x"], artific["y"], artific["z"]),
                                   "boat-pickup-artific", memory, BOARD_DISTANCE,
                                   fast=True)
                    return {"action": action, "summary": "BALSA approaching ARTIFIC", "memory": memory}
                action = _key(observation, artific, "x", "board-artific", memory)
                return {"action": action, "summary": "ARTIFIC boarding BALSA", "memory": memory}
            if _distance(lanchero, landing) > BOARD_DISTANCE and not lanchero.get("moving"):
                action = _move(observation, lanchero, landing,
                               "boat-to-deposito", memory, fast=True)
                return {"action": action, "summary": "BALSA carrying ARTIFIC to DEPOSITO", "memory": memory}
            if _boarded(artific, balsa):
                if _distance(artific, landing) <= BOARD_DISTANCE:
                    action = _key(observation, artific, "x", "leave-balsa", memory)
                    return {"action": action, "summary": "ARTIFIC disembarking near DEPOSITO", "memory": memory}
                return {"action": None, "summary": "waiting for BALSA to reach the landing", "memory": memory}
            if _distance(artific, deposit) > 250.0:
                action = _move(observation, artific, landing, "artific-to-deposito", memory)
                return {"action": action, "summary": "ARTIFIC approaching the DEPOSITO objective", "memory": memory}

    # Get ARTIFIC back into the captured truck before sending it to the
    # authored extraction point. The ferry retrieves the two commandos on the
    # southern bank and carries them to the same exit.
    if not _boarded(artific, camion) and not artific.get("extracted"):
        if camion.get("extracted"):
            for command in (artific, lanchero):
                if command.get("dead") or command.get("extracted"):
                    continue
                if _boarded(command, balsa):
                    if (_distance(lanchero, EXIT_POINT) > TRUCK_EXIT_RADIUS and
                            not lanchero.get("moving")):
                        action = _move(observation, lanchero, EXIT_POINT,
                                       "ferry-passengers-to-exit", memory,
                                       fast=True)
                        return {"action": action,
                                "summary": "BALSA carrying survivors to the exact exit",
                                "memory": memory}
                    if lanchero.get("moving"):
                        return {"action": None,
                                "summary": "BALSA carrying survivors to the exact exit",
                                "memory": memory}
                    action = _key(observation, command, "x",
                                  "ferry-exit-disembark-" + command["token"].lower(),
                                  memory)
                    return {"action": action,
                            "summary": command["token"] + " disembarking at the mission exit",
                            "memory": memory}
                if _distance(command, EXIT_POINT) <= TRUCK_EXIT_RADIUS:
                    action = _key(observation, command, "x",
                                  "ferry-exit-confirm-" + command["token"].lower(),
                                  memory)
                    return {"action": action,
                            "summary": command["token"] + " entering the mission exit",
                            "memory": memory}
        # After DEPOSITO, use BALSA for the long return from the north bank.
        # Live run032 showed ARTIFIC aboard BALSA at the south bank while the
        # truck waited at the exit; probing a foot route there made no progress.
        if _boarded(artific, balsa):
            if _distance(lanchero, TRUCK_FERRY_DOCK) > BOARD_DISTANCE:
                if not lanchero.get("moving"):
                    action = _move(observation, lanchero, TRUCK_FERRY_DOCK,
                                   "balsa-to-truck-dock", memory, fast=True)
                    return {"action": action,
                            "summary": "BALSA carrying ARTIFIC to CAMION",
                            "memory": memory}
                return {"action": None,
                        "summary": "BALSA carrying ARTIFIC to CAMION",
                        "memory": memory}
            memory["artific_truck_dock_disembark_started"] = True
            action = _key(observation, artific, "x",
                          "artific-disembark-truck-dock", memory)
            return {"action": action,
                    "summary": "ARTIFIC disembarking beside CAMION",
                    "memory": memory}

        if memory.get("artific_truck_dock_disembark_started"):
            memory["artific_truck_dock_disembarked"] = True
        if (memory.get("artific_truck_dock_disembarked") and
                _distance(artific, camion) <= BOARD_DISTANCE and
                not memory.get("balsa_retreat_after_artific_dock_started")):
            if _distance(lanchero, SOUTH_BANK) <= BOARD_DISTANCE:
                memory["balsa_retreat_after_artific_dock_started"] = True
            elif not lanchero.get("moving"):
                action = _move(observation, lanchero, TRUCK_FERRY_CLEAR_POINT,
                               "balsa-retreat-from-truck-dock", memory,
                               fast=True)
                if action and action.get("type") == "move_to":
                    memory["balsa_retreat_after_artific_dock_started"] = True
                if action:
                    return {"action": action,
                            "summary": "BALSA clearing CAMION for ARTIFIC",
                            "memory": memory}
            else:
                return {"action": None,
                        "summary": "BALSA clearing CAMION for ARTIFIC",
                        "memory": memory}
        if (memory.get("artific_truck_dock_disembarked") and
                memory.get("balsa_retreat_after_artific_dock_started") and
                _distance(artific, camion) <= BOARD_DISTANCE and
                _distance(lanchero, artific) > BOARD_DISTANCE):
            action = _key(observation, artific, "x",
                          "board-camion-after-ferry", memory)
            return {"action": action,
                    "summary": "ARTIFIC boarding CAMION after ferry transfer",
                    "memory": memory}
        if _distance(artific, camion) <= BOARD_DISTANCE and artific.get("moving"):
            return {"action": None, "summary": "ARTIFIC finishing approach to CAMION", "memory": memory}
        if _distance(artific, camion) > BOARD_DISTANCE and not artific.get("moving"):
            action = _safe_move(observation, artific,
                                (camion["x"], camion["y"], camion["z"]),
                                "artific-to-camion", memory, radius=70.0)
            return {"action": action, "summary": "ARTIFIC probing a safer escape to CAMION", "memory": memory}
        action = _key(observation, artific, "x", "board-artific-camion", memory)
        return {"action": action, "summary": "ARTIFIC boarding captured CAMION", "memory": memory}

    if (camion.get("extracted") and not lanchero.get("dead") and
            not lanchero.get("extracted")):
        if _boarded(lanchero, balsa):
            if (_distance(lanchero, EXIT_POINT) > TRUCK_EXIT_RADIUS and
                    not lanchero.get("moving")):
                action = _move(observation, lanchero, EXIT_POINT,
                               "lanchero-to-exit", memory, fast=True)
                return {"action": action,
                        "summary": "LANCHERO driving BALSA to the mission exit",
                        "memory": memory}
            if lanchero.get("moving"):
                return {"action": None,
                        "summary": "LANCHERO driving BALSA to the mission exit",
                        "memory": memory}
            action = _key(observation, lanchero, "x",
                          "lanchero-ferry-exit-disembark", memory)
            return {"action": action,
                    "summary": "LANCHERO disembarking at the mission exit",
                    "memory": memory}
        if _distance(lanchero, EXIT_POINT) <= TRUCK_EXIT_RADIUS:
            action = _key(observation, lanchero, "x",
                          "lanchero-ferry-exit-confirm", memory)
            return {"action": action,
                    "summary": "LANCHERO entering the mission exit",
                    "memory": memory}

    if _drive_vehicle(conduc, camion, EXIT_POINT):
        if (_distance(camion, EXIT_POINT) > TRUCK_EXIT_RADIUS and
                not camion.get("extracted") and not camion.get("moving")):
            action = _move(observation, conduc, EXIT_POINT,
                           "truck-to-exit", memory, fast=True)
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
                               "raft-pickup-" + commando["token"], memory,
                               BOARD_DISTANCE, fast=True)
                return {"action": action, "summary": "BALSA collecting " + commando["token"], "memory": memory}
            action = _key(observation, commando, "x", "board-raft-" + commando["token"], memory)
            return {"action": action, "summary": commando["token"] + " boarding BALSA", "memory": memory}
        if _distance(lanchero, EXIT_POINT) > BOARD_DISTANCE and not lanchero.get("moving"):
            action = _move(observation, lanchero, EXIT_POINT,
                           "raft-to-exit", memory, fast=True)
            return {"action": action, "summary": "BALSA carrying the squad to the authored extraction point", "memory": memory}

    return {"action": None, "summary": "waiting for the extraction triggers to finish", "memory": memory}


