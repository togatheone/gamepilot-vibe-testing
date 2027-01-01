"""Deterministic first-objective policy for the Commandos 0000 bridge.

The policy uses only the bridge's structured state and ordinary SDL orders.
It handles the ferry and first explosive objective in mission 0000. Tactical
combat planning and predictive visibility routing remain outside this prototype.
"""

from __future__ import annotations

import math
import os
import time
import importlib.util
from pathlib import Path

ESCAPE_ALERT_COOLDOWN_FRAMES = 90_000

_adapter_path = Path(__file__).with_name("commandos-sdmc-adapter.py")
_adapter_spec = importlib.util.spec_from_file_location("commandos_sdmc_adapter", _adapter_path)
if _adapter_spec is None or _adapter_spec.loader is None:
    raise ImportError(f"Cannot load Commandos adapter at {_adapter_path}")
_adapter_module = importlib.util.module_from_spec(_adapter_spec)
_adapter_spec.loader.exec_module(_adapter_module)


def create_adapter():
    return _adapter_module.CommandosAdapter(
        os.environ["GAMEPILOT_COMMAND_DIR"],
        timeout_seconds=float(os.environ.get("GAMEPILOT_COMMAND_TIMEOUT_S", "30")),
    )


def _distance(a, b):
    return math.hypot(a["x"] - b["x"], (a["y"] - b["y"]) * 9 / 14 - (a["z"] - b["z"]))


def _same_point(a, b, tolerance=1.0):
    return (a is not None and b is not None and
            all(abs(float(a[i]) - float(b[i])) <= tolerance for i in range(3)))


def _probe_batch_matches(probes, actor_index, candidates, after_sequence=-1):
    """Accept one complete batch even if the actor moved while it was evaluated."""
    if len(probes) != len(candidates) or not probes:
        return False
    sequence = probes[0].get("sequence")
    origin = probes[0].get("origin")
    if origin is None or sequence is None or sequence <= after_sequence:
        return False
    return all(
        probe.get("actor") == actor_index and
        probe.get("candidate_index") == index and
        _same_point(probe.get("target"), candidates[index]) and
        _same_point(probe.get("origin"), origin, 2.0) and
        (sequence is None or probe.get("sequence") == sequence)
        for index, probe in enumerate(probes)
    )


def _latest_probe_sequence(observation):
    return max((probe.get("sequence", -1)
                for probe in observation.get("path_probes", [])), default=-1)


def _route_safety_score(probe, hostiles, carrying=False, direct_fire=None):
    """Prefer navmesh routes that keep their sampled path away from guards."""
    route = probe.get("route", [])
    points = [probe.get("origin", [])] + route
    if len(points) < 2 or not hostiles:
        return -float(probe.get("length", 0)) * 0.05
    endpoint = points[-1]
    endpoint_clearance = min((_distance(
        {"x": endpoint[0], "y": endpoint[1], "z": endpoint[2]}, hostile)
        for hostile in hostiles), default=0.0)
    minimum_clearance = float("inf")
    exposed_samples = 0
    for start, end in zip(points, points[1:]):
        distance = math.hypot(end[0] - start[0],
                              (end[1] - start[1]) * 9 / 14 - (end[2] - start[2]))
        samples = max(1, int(math.ceil(distance / 64.0)))
        for sample in range(1, samples + 1):
            fraction = sample / samples
            point = {"x": start[0] + (end[0] - start[0]) * fraction,
                     "y": start[1] + (end[1] - start[1]) * fraction,
                     "z": start[2] + (end[2] - start[2]) * fraction}
            exposed = False
            for hostile in hostiles:
                clearance = _distance(point, hostile)
                minimum_clearance = min(minimum_clearance, clearance)
                if carrying:
                    high_risk = (True if direct_fire is None else direct_fire)
                    danger_radius = (600.0 if high_risk else 220.0) if (
                        hostile.get("alerted") or hostile.get("attacking")) else (
                        420.0 if high_risk else 180.0)
                else:
                    danger_radius = 360.0 if hostile.get("alerted") or hostile.get("attacking") else 220.0
                if clearance < danger_radius:
                    exposed = True
            exposed_samples += int(exposed) * (2 if carrying else 1)
    if minimum_clearance == float("inf"):
        minimum_clearance = 0.0
    return (minimum_clearance + endpoint_clearance * 0.5 -
            exposed_samples * 500.0 - float(probe.get("length", 0)) * 0.05)


def _best_recent_escape_probe(actor, hostiles, probes, max_origin_distance=500.0):
    """Reuse a recent, complete navmesh batch for a fast escape order."""
    if not probes:
        return None
    sequence = max(probe.get("sequence", -1) for probe in probes)
    latest = [probe for probe in probes if probe.get("sequence") == sequence]
    if not latest or any(probe.get("origin") is None for probe in latest):
        return None
    origin = latest[0]["origin"]
    if _distance(actor, {"x": origin[0], "y": origin[1], "z": origin[2]}) > max_origin_distance:
        return None
    indices = sorted(probe.get("candidate_index", -1) for probe in latest)
    if indices != list(range(len(latest))):
        return None
    candidates = [probe for probe in latest if probe.get("reachable") and
                  _distance(actor, {"x": probe["target"][0],
                                    "y": probe["target"][1],
                                    "z": probe["target"][2]}) >= 160]
    best = max(candidates, key=lambda probe: _route_safety_score(
        probe, hostiles, carrying=True, direct_fire=True), default=None)
    return list(best["target"]) if best is not None else None


def decide(observation, memory):
    screen = observation.get("screen")
    frame = int(observation.get("frame", 0))
    now = time.monotonic()
    engine_message = str(observation.get("message", "")).strip().upper()
    reported_under_fire = "BAJO FUEGO" in engine_message

    def paced_key(key, interval=1200):
        if (memory.get("ui_key") == key and
                now - memory.get("ui_key_time", now - interval / 1000) < interval / 1000):
            return None
        memory["ui_key"] = key
        memory["ui_key_time"] = now
        return {"type": "key", "key": key}

    def stance_action(actor, crawling, summary):
        if actor.get("crawling") == crawling:
            memory.pop("stance_toggle_pending", None)
            return None, summary
        pending = memory.get("stance_toggle_pending")
        if (pending and pending.get("actor") == actor["index"] and
                pending.get("crawling") == crawling and
                now - pending.get("time", now) < 1.5):
            return None, f"aguardando mudança de postura: {summary}"
        memory["stance_toggle_pending"] = {
            "actor": actor["index"], "crawling": crawling, "time": now}
        return {"type": "key", "key": "c"}, summary

    def paced_interact(context, summary, interval=1200):
        if (memory.get("interact_context") == context and
                now - memory.get("interact_time", now - interval / 1000) < interval / 1000):
            return None, f"aguardando resultado da interação: {summary}"
        memory["interact_context"] = context
        memory["interact_time"] = now
        return {"type": "interact"}, summary

    if observation.get("failed"):
        if os.environ.get("GAMEPILOT_RESTART_ON_FAILURE") == "1":
            # A restarted mission gets new actors and route geometry. Keep
            # only the key pacing state so stale ferry, combat, and movement
            # plans cannot make the next attempt skip its setup phase.
            for key in list(memory):
                if key not in ("ui_key", "ui_key_time"):
                    memory.pop(key, None)
            return {"action": paced_key("return", 2500),
                    "summary": "reiniciando após falha para a próxima tentativa",
                    "memory": memory}
        return {"done": "failure", "summary": "missao falhou", "memory": memory}
    if observation.get("complete"):
        return {"done": "success", "summary": "missao concluida", "memory": memory}
    if observation.get("paused") or observation.get("in_game_menu"):
        return {"action": paced_key("escape"), "summary": "fechando menu/pausa", "memory": memory}
    if screen == 0:
        if observation.get("title_selection", 0) != 0:
            return {"action": paced_key("up"), "summary": "selecionando nova campanha", "memory": memory}
        return {"action": paced_key("return", 2500), "summary": "abrindo campanha", "memory": memory}
    if screen == 1:
        if observation.get("mission_selection", 0) != 0:
            return {"action": paced_key("up"), "summary": "selecionando missao 0000", "memory": memory}
        return {"action": paced_key("return", 2500), "summary": "abrindo briefing 0000", "memory": memory}
    if screen == 5:
        return {"action": paced_key("return", 2500), "summary": "iniciando missao", "memory": memory}
    if screen in (2, 3, 4):
        return {"action": paced_key("escape"),
                "summary": "voltando da tela secundaria ao menu", "memory": memory}
    if screen != 6:
        return {"action": None, "summary": f"aguardando tela de jogo ({screen})", "memory": memory}

    actors = observation.get("actors", [])
    objectives = observation.get("objectives", [])
    objective_hint = next((item for item in objectives
                           if item["token"].upper() == "RADIOEXP"), None)
    by_token = {a["token"].upper(): a for a in actors}
    lanchero = by_token.get("LANCHERO")
    commando = by_token.get("COMANDO")
    conduc = by_token.get("CONDUC")
    raft = by_token.get("BALSA")
    camion = by_token.get("CAMION")
    barrel = by_token.get("BARRIL1")
    if not all((lanchero, commando, raft, barrel)):
        return {"action": None, "summary": "aguardando LANCHERO, COMANDO, BALSA e BARRIL1", "memory": memory}
    if (memory.get("ferry_arrived") and not commando["boarded"] and
            not barrel.get("barrel_carried") and
            commando["y"] > observation["map_size"][1] + 500):
        # A retry can return directly to gameplay without exposing a failure
        # frame. The initial shore coordinates prove that old ferry and route
        # memory belongs to the previous attempt.
        ui_memory = {key: value for key, value in memory.items()
                     if key in ("ui_key", "ui_key_time")}
        memory.clear()
        memory.update(ui_memory)
        return {"action": None,
                "summary": "estado inicial detectado após retry; limpando memória da missão",
                "memory": memory}
    memory.setdefault("barrel_origin", {"x": barrel["x"], "y": barrel["y"], "z": barrel["z"]})

    def escape_cooldown(actor):
        if (actor["token"].upper() == "COMANDO" and
                barrel.get("barrel_carried")):
            return 3_000
        return ESCAPE_ALERT_COOLDOWN_FRAMES

    def paced_move(actor, x, y, z, label):
        target = [actor["index"], round(x, 1), round(y, 1), round(z, 1)]
        move_targets = memory.setdefault("last_move_targets", {})
        move_times = memory.setdefault("last_move_times", {})
        actor_key = str(actor["index"])
        if (move_targets.get(actor_key) == target and
                now - move_times.get(actor_key, now - 1.8) < 1.8):
            return None, f"aguardando resultado da ordem: {label}"
        move_targets[actor_key] = target
        move_times[actor_key] = now
        return {"type": "move_to", "actor": actor["index"], "x": x, "y": y, "z": z}, label

    def is_moving(actor):
        actor_key = str(actor["index"])
        move_targets = memory.setdefault("last_move_targets", {})
        move_times = memory.setdefault("last_move_times", {})
        if not actor["moving"]:
            target = move_targets.get(actor_key)
            if (target and target[0] == actor["index"] and
                    now - move_times.get(actor_key, now - 1.0) < 0.18):
                # The bridge ACK precedes the next game movement update. Keep
                # the fresh order alive briefly instead of immediately probing
                # or sending another command from a stale moving flag.
                return True
            memory.pop(f"motion_{actor['index']}", None)
            return False
        key = f"motion_{actor['index']}"
        target = move_targets.get(actor_key)
        if not target or target[0] != actor["index"]:
            # The game may still report movement from an order issued before
            # this policy process started. Without a tracked destination, do
            # not let that stale status suppress a fresh route decision.
            memory.pop(key, None)
            return False
        goal = {"x": target[1], "y": target[2], "z": target[3]}
        remaining = _distance(actor, goal)
        previous = memory.get(key)
        if previous is None or previous.get("target") != target:
            memory[key] = {"target": target, "best_distance": remaining,
                           "progress_since": frame, "progress_time": now}
            return True
        if remaining < previous["best_distance"] - 8.0:
            previous["best_distance"] = remaining
            previous["progress_since"] = frame
            previous["progress_time"] = now
        if (frame - previous["progress_since"] < 900 and
                now - previous.get("progress_time", now) < 8.0):
            return True
        # Position changes can be lateral or evasive. Retry only after the
        # actor has failed to reduce distance to its current destination.
        stalled_targets = memory.setdefault("stalled_move_targets", [])
        if target and not any(
                entry[0] == target[0] and
                _distance({"x": entry[1], "y": entry[2], "z": entry[3]},
                          {"x": target[1], "y": target[2], "z": target[3]}) <= 20
                for entry in stalled_targets):
            stalled_targets.append(target)
            del stalled_targets[:-32]
        move_targets.pop(actor_key, None)
        move_times.pop(actor_key, None)
        memory.pop(key, None)
        return False

    def is_stalled_target(actor, target):
        if target is None:
            return False
        point = {"x": target[0], "y": target[1], "z": target[2]}
        return any(entry[0] == actor["index"] and
                   _distance(point, {"x": entry[1], "y": entry[2],
                                     "z": entry[3]}) <= 20
                   for entry in memory.get("stalled_move_targets", []))

    # Boarding the ferry removes LANCHERO from the exposed shore. Resolve that
    # interaction before threat replanning so a nearby guard cannot repeatedly
    # redirect him after he has already reached the boarding radius.
    if (not lanchero["dead"] and not lanchero["boarded"] and
            _distance(lanchero, raft) <= 90):
        if is_moving(lanchero):
            return {"action": None, "summary": "LANCHERO alcançando a balsa para embarcar",
                    "memory": memory}
        if observation.get("selected") != lanchero["index"]:
            return {"action": {"type": "select_actor", "actor": lanchero["index"]},
                    "summary": "selecionando LANCHERO para usar a balsa",
                    "memory": memory}
        action, summary = paced_interact("board-lanchero", "embarcando LANCHERO na balsa")
        return {"action": action, "summary": summary, "memory": memory}

    pickup_shore = (488.0, 2408.0, 0.0)
    # Rebuild ferry phase after a runner restart. In this mission the initial
    # embarkation shore is at y≈2408; when LANCHERO is still aboard and
    # COMANDO is on the opposite shore, resume the post-ferry plan instead of
    # trying to reunite them across an unreachable navmesh gap.
    if (not memory.get("ferry_arrived") and lanchero["boarded"] and
            not commando["boarded"] and commando["y"] < pickup_shore[1] - 500 and
            _distance(commando, {"x": pickup_shore[0], "y": pickup_shore[1],
                                 "z": pickup_shore[2]}) > 600):
        memory["ferry_loaded"] = True
        memory["ferry_arrived"] = True
        memory["landing_target"] = [commando["x"], commando["y"], commando["z"]]
    health_memory = memory.setdefault("health", {})
    threatened = []
    hostiles = [a for a in actors if a["hostile"] and not a["dead"]]
    subjects = [lanchero, commando]
    if conduc is not None:
        subjects.append(conduc)
    for subject in subjects:
        carrying_barrel = (subject["token"].upper() == "COMANDO" and
                           barrel.get("barrel_carried"))
        loaded_fire_active = False
        if carrying_barrel:
            direct_target = any(
                hostile.get("attacking") and
                hostile.get("attack_target", -1) == subject["index"]
                for hostile in hostiles)
            if reported_under_fire or direct_target:
                memory["loaded_fire_active"] = True
            nearby_alert = any(
                hostile.get("alerted") and
                _distance(hostile, subject) <= 360
                for hostile in hostiles)
            loaded_fire_active = bool(memory.get("loaded_fire_active") and
                                      nearby_alert)
            if not loaded_fire_active:
                memory.pop("loaded_fire_active", None)
        # Once COMANDO carries the barrel, distant alerted guards should not
        # continually pull him off the delivery route. After actual fire, keep
        # nearby alerted guards in arbitration until COMANDO creates distance.
        threat_radius = (0 if subject["token"].upper() == "COMANDO" and
                         (carrying_barrel or
                          memory.get("post_place_escape_target") is not None) else
                         360)
        if carrying_barrel:
            # V256 reached 119 units from an unalerted patrol before the
            # first burst. Waiting for alert/fire made every escape reactive
            # and cost 30 HP before the next navmesh result. Keep a short
            # pre-detection buffer while carrying. Passive alerts farther away
            # than this repeatedly pulled COMANDO off the delivery route in
            # V287; confirmed fire still gets a much wider escape radius.
            threat_radius = 600 if loaded_fire_active else 220
        elif (subject["token"].upper() == "COMANDO" and
              memory.get("post_place_escape_target") is not None):
            threat_radius = 360
        if subject["token"].upper() in ("LANCHERO", "CONDUC"):
            threat_radius = 520
        elif (subject["token"].upper() == "COMANDO" and
              memory.get("ferry_arrived") and not carrying_barrel and
              not memory.get("post_place_escape_target")):
            # Do not let distant alerts pull COMANDO away from BARRIL1. The
            # V233 landing produced a long escape toward RADIOEXP before the
            # pickup; direct fire and observed damage still enter arbitration.
            threat_radius = 0
        old_health = health_memory.get(subject["token"])
        damaged = old_health is not None and subject["health"] < old_health
        health_memory[subject["token"]] = subject["health"]
        attackers = [a for a in hostiles if a.get("attacking") and
                     a.get("attack_target", -1) == subject["index"]]
        def passive_threat_radius(hostile):
            if (subject["token"].upper() == "COMANDO" and
                    barrel.get("barrel_carried") and
                    not hostile.get("alerted")):
                return 320
            return threat_radius
        if ((subject["token"].upper() == "COMANDO" and
             (memory.get("ferry_arrived") or carrying_barrel)) or
                subject["token"].upper() == "CONDUC"):
            known = {a["index"] for a in attackers}
            attackers.extend(a for a in hostiles if a["index"] not in known and
                             (subject["token"].upper() == "CONDUC" or
                              a.get("alerted") or barrel.get("barrel_carried")) and
                             _distance(a, subject) <= passive_threat_radius(a))
            attackers.sort(key=lambda a: (
                not (a.get("attacking") and
                     a.get("attack_target", -1) == subject["index"]),
                _distance(a, subject)))
        if damaged:
            if not attackers:
                # Damage can arrive before the adapter marks a guard alert or
                # reports its weapon. Keep nearby hostile candidates so the
                # next route is replanned from the actual exposed position.
                attackers = [a for a in hostiles if
                             _distance(a, subject) < 700]
            attackers.sort(key=lambda a: (
                not (a.get("attacking") and
                     a.get("attack_target", -1) == subject["index"]),
                _distance(a, subject)))
        else:
            attackers = [a for a in attackers if
                         ((a.get("attacking") and
                           a.get("attack_target", -1) == subject["index"]) or
                          _distance(a, subject) <
                          (passive_threat_radius(a) - 10))]
        if attackers:
            threatened.append((subject, attackers[0], damaged))
    post_place_target = memory.get("post_place_escape_target")
    def is_suppressed_threat(subject, attacker):
        safe_enemy = memory.get("escape_safe_enemy", {}).get(subject["token"])
        safe_enemies = safe_enemy if isinstance(safe_enemy, (list, tuple, set)) else [safe_enemy]
        return (frame < memory.get("escape_safe_until", {}).get(subject["token"], -1) and
                attacker["token"] in safe_enemies)

    # Keep COMANDO committed to the final delivery window near RADIOEXP.
    # V298 reached the last 120 units with 40 HP and lost 30 HP before placing;
    # widen the window so direct-fire arbitration cannot restart a long escape
    # while the objective is within one short approach.
    threatened = [item for item in threatened
                  if not item[0]["dead"] and not item[0]["boarded"] and
                  not (item[0]["token"].upper() == "COMANDO" and
                       barrel.get("barrel_carried") and objective_hint is not None and
                       _distance(item[0], objective_hint) <=
                       (500 if item[0]["health"] <= 20 else 350)) and
                  # After planting, stay in firing range long enough to shoot
                  # BARRIL1. V292 repeatedly escaped as soon as a patrol fired,
                  # even though COMANDO had a clear pistol-range shot.
                  not (item[0]["token"].upper() == "COMANDO" and
                       not barrel.get("barrel_carried") and
                       not barrel.get("barrel_detonated") and
                       objective_hint is not None and
                       _distance(barrel, objective_hint) <= 48 and
                       200 <= _distance(item[0], barrel) <= 320 and
                       item[0]["health"] > 20) and
                  # Once CONDUC is beside the truck, finish boarding instead
                  # of trading fire in place. V290 showed that counterfire at
                  # about 50 units from CAMION killed him before the interact.
                  not (item[0]["token"].upper() == "CONDUC" and
                       camion is not None and not item[0]["boarded"] and
                       item[0]["health"] > 40 and
                       _distance(item[0], camion) <= 120) and
                  # Commit to the pickup once COMANDO has reached the barrel.
                  # Unalerted patrols do not block the interaction, but an
                  # alerted guard close to the pickup is no longer ignored.
                  not (item[0]["token"].upper() == "COMANDO" and
                       not barrel.get("barrel_carried") and
                       _distance(item[0], barrel) <= 220 and
                       not item[1].get("alerted") and not item[2]) and
                  not (item[0]["token"].upper() == "COMANDO" and
                       post_place_target and not barrel.get("barrel_carried") and
                       not item[2] and
                       _distance(item[0], {"x": post_place_target[0],
                                           "y": post_place_target[1],
                                           "z": post_place_target[2]}) <= 80) and
                  not (is_suppressed_threat(item[0], item[1]) and
                       not item[2] and
                       not item[1].get("attacking"))]
    # Commit LANCHERO to the known ferry refuge throughout the final approach
    # radius. V238 waited for another route probe at 416 units and lost him
    # before the direct retreat order could take effect.
    lanchero_ferry_distance = _distance(lanchero, raft)
    if (not memory.get("ferry_loaded") and not memory.get("ferry_arrived") and
            not lanchero["dead"] and not lanchero["boarded"] and
            90 < lanchero_ferry_distance <= 700):
        if observation.get("selected") != lanchero["index"]:
            return {"action": {"type": "select_actor", "actor": lanchero["index"]},
                    "summary": "selecionando LANCHERO para alcançar a balsa",
                    "memory": memory}
        action, summary = paced_move(lanchero, raft["x"], raft["y"], raft["z"],
            "alcançando diretamente a balsa no trecho final")
        return {"action": action, "summary": summary, "memory": memory}
    # If one commando is already taking direct fire, handle that over an
    # alerted but not firing guard near another commando. This matters after
    # the ferry crossing, when LANCHERO can remain exposed while COMANDO moves
    # toward the barrel.
    threatened.sort(key=lambda item: (
        not bool(item[1].get("attacking")), not bool(item[2]),
        item[0].get("health", 100), _distance(item[0], item[1])))
    # Threat route probes are asynchronous. A guard may finish its burst
    # before the result arrives; keep processing the pending escape instead
    # of falling through to a delivery order from the exposed position.
    pending_threat_route = memory.get("threat_route_search")
    last_threat = memory.get("last_threat") or {}
    if (not threatened and barrel.get("barrel_carried") and
            pending_threat_route and
            pending_threat_route.get("actor") == commando["index"]):
        attacker = next((hostile for hostile in hostiles
                         if hostile["token"] == last_threat.get("enemy")), None)
        if attacker is None:
            attacker = min(hostiles, key=lambda hostile: _distance(commando, hostile),
                           default=None)
        if attacker is not None:
            threatened.append((commando, attacker, False))
    # At critical health, an old alert or unfinished route probe can keep
    # loaded COMANDO pinned at a harmless waypoint. React to fresh damage or
    # a reported burst, then resume the objective on the intervening frames.
    # This prevents the V223 pattern of repeatedly fleeing from CUARTEL0/1
    # while standing almost still with the barrel.
    if barrel.get("barrel_carried") and commando["health"] < 40:
        threatened = [item for item in threatened
                      if not (item[0]["index"] == commando["index"] and
                              not item[2] and not item[1].get("attacking") and
                              not (memory.get("loaded_fire_active") and
                                   item[1].get("alerted")) and
                              _distance(item[0], item[1]) > 220)]
    elif barrel.get("barrel_carried") and commando["health"] >= 40:
        # Ignore missed fire while loaded, but retain nearby patrols before
        # they open fire. In V261, two unalerted guards at 246-289 units were
        # discarded while a route probe waited; they alerted and removed 60 HP
        # in the next observation. V260 also resumed delivery toward alerted
        # guards 298-303 units away after reaching a refuge.
        threatened = [item for item in threatened
                      if not (item[0]["index"] == commando["index"] and
                              not item[2] and not item[1].get("attacking") and
                              not (memory.get("loaded_fire_active") and
                                   item[1].get("alerted")) and
                              _distance(item[0], item[1]) >
                              (520 if item[1].get("alerted") else 320))]
    # Cancel a stale escape waypoint near the pickup so a suppressed alert
    # cannot keep COMANDO circling away from BARRIL1 after the threat filter.
    if (not barrel.get("barrel_carried") and
            _distance(commando, barrel) <= 220 and
            not any(subject["index"] == commando["index"] and
                    (attacker.get("attacking") or damaged)
                    for subject, attacker, damaged in threatened)):
        if memory.get("escape_actor") == commando["token"]:
            memory.pop("escape_target", None)
            memory.pop("escape_actor", None)
            memory.pop("escape_enemy", None)
            memory.pop("threat_route_search", None)
    # Once LANCHERO is within ferry range, finish the boarding route instead
    # of accepting another patrol-driven detour. The ferry is the nearest
    # protected refuge and boarding removes him from shore combat.
    if (not lanchero["dead"] and not lanchero["boarded"] and
            _distance(lanchero, raft) <= 600):
        # Boarding is the preferred refuge, but do not suppress observed
        # damage while LANCHERO crosses the exposed last stretch to the raft.
        lanchero_under_fire = any(
            item[0]["index"] == lanchero["index"] and
            (item[1].get("attacking") or item[2]) for item in threatened)
        if not lanchero_under_fire:
            threatened = [item for item in threatened
                          if item[0]["index"] != lanchero["index"]]
        if (not lanchero_under_fire and
                memory.get("escape_actor") == lanchero["token"]):
            memory.pop("escape_target", None)
            memory.pop("escape_actor", None)
            memory.pop("escape_enemy", None)
            memory.pop("threat_route_search", None)
            memory.pop("lanchero_board_target", None)
            memory.pop("board_route_search", None)
    # When CONDUC is already near the truck, finish boarding instead of
    # accepting patrol-driven escape detours away from the protected vehicle.
    # Direct fire and observed damage still preempt boarding: V230 showed a
    # patrol killing CONDUC while this radius filter discarded the threat.
    if (not conduc["dead"] and not conduc["boarded"] and
            _distance(conduc, camion) <= 600):
        conduc_under_fire = any(
            item[0]["index"] == conduc["index"] and
            (item[1].get("attacking") or item[2]) for item in threatened)
        if not conduc_under_fire:
            threatened = [item for item in threatened
                          if item[0]["index"] != conduc["index"]]
        if (not conduc_under_fire and
                memory.get("escape_actor") == conduc["token"]):
            memory.pop("escape_target", None)
            memory.pop("escape_actor", None)
            memory.pop("escape_enemy", None)
            memory.pop("threat_route_search", None)
            memory.pop("conduc_board_target", None)
            memory.pop("conduc_board_route_search", None)
    # Keep an escape order active even after its original alert is suppressed.
    # Otherwise the policy can abandon the waypoint on the next poll and walk
    # back into the same enemy while resuming the mission objective.
    escape_target = memory.get("escape_target")
    escape_actor = memory.get("escape_actor")
    if (escape_target and escape_actor and
            escape_actor.upper() in ("COMANDO", "CONDUC", "LANCHERO") and
            not threatened):
        subject = by_token.get(escape_actor.upper())
        if subject is not None and not subject["dead"] and not subject["boarded"]:
            destination = {"x": escape_target[0], "y": escape_target[1],
                           "z": escape_target[2]}
            if _distance(subject, destination) <= 60:
                memory.pop("escape_target", None)
                memory.pop("escape_actor", None)
                memory.pop("escape_enemy", None)
                memory.pop("threat_route_search", None)
                if (subject["token"].upper() == "COMANDO" and
                        not barrel["barrel_carried"]):
                    memory.pop("pickup_target", None)
                    memory.pop("pickup_route_search", None)
                elif subject["token"].upper() == "CONDUC":
                    memory.pop("conduc_board_target", None)
                    memory.pop("conduc_board_route_search", None)
                safe_until = memory.setdefault("escape_safe_until", {})
                safe_until[subject["token"]] = (
                    frame + escape_cooldown(subject))
                safe_enemy = memory.setdefault("escape_safe_enemy", {})
                safe_enemy[subject["token"]] = [
                    hostile["token"] for hostile in hostiles
                    if _distance(subject, hostile) <= 600]
                return {"action": None, "summary": "chegou ao ponto de fuga; retomando objetivo",
                        "memory": memory}
            if is_moving(subject):
                return {"action": None, "summary": "mantendo fuga até o ponto protegido",
                        "memory": memory}
            memory.pop("escape_target", None)
            memory.pop("escape_actor", None)
            memory.pop("escape_enemy", None)
            memory.pop("threat_route_search", None)
            safe_until = memory.setdefault("escape_safe_until", {})
            safe_until[subject["token"]] = frame - 1
            return {"action": None,
                    "summary": "waypoint de fuga sem progresso; recalculando rota",
                    "memory": memory}
    if threatened:
        subject, attacker, _damaged = threatened[0]
        if memory.get("combat_actor") == subject["token"]:
            previous_target = next((hostile for hostile in hostiles
                                    if hostile["index"] == memory.get("combat_target") and
                                    hostile.get("alerted") and
                                    _distance(subject, hostile) <= 360), None)
            if previous_target is not None:
                attacker = previous_target
        memory["last_threat"] = {"actor": subject["token"], "enemy": attacker["token"],
                                 "frame": frame}
        if (subject["token"].upper() == "COMANDO" and
                barrel.get("barrel_carried") and
                memory.get("delivery_target") is not None):
            # A delivery waypoint that was interrupted by real fire led back
            # into the same guard pocket on the next retry. Exclude it from
            # the remaining route candidates for this attempt.
            target = memory["delivery_target"]
            visited = memory.setdefault("delivery_visited_targets", [])
            if not any(_distance({"x": point[0], "y": point[1], "z": point[2]},
                                 {"x": target[0], "y": target[1], "z": target[2]}) <= 72
                       for point in visited):
                visited.append(list(target))
        if not subject["dead"] and not subject["boarded"]:
            direct_fire = ((attacker.get("attacking") and
                            (attacker.get("attack_target") == subject["index"] or
                             subject["token"].upper() == "CONDUC")) or
                           (reported_under_fire and
                            attacker.get("attack_target", -1) == subject["index"]))
            # When LANCHERO is already close enough to the ferry, a path
            # probe can cost several more shots before it returns. The ferry
            # is the known refuge, so issue that move immediately on observed
            # damage or direct fire and let the game's navmesh handle it.
            if (subject["token"].upper() == "LANCHERO" and
                    (direct_fire or _damaged) and
                    90 < _distance(subject, raft) <= 700):
                memory.pop("escape_target", None)
                memory.pop("escape_actor", None)
                memory.pop("escape_enemy", None)
                memory.pop("threat_route_search", None)
                action, summary = paced_move(subject, raft["x"], raft["y"],
                    raft["z"], "recuando diretamente para a balsa sob fogo")
                return {"action": action, "summary": summary,
                        "memory": memory}
            close_damage = (_damaged and _distance(subject, attacker) <=
                            (520 if subject["token"].upper() == "CONDUC" else 320))
            close_alert = (attacker.get("alerted") and
                           _distance(subject, attacker) <= threat_radius and
                           (barrel.get("barrel_carried") or post_place_target or
                            memory.get("ferry_arrived") or
                            subject["token"].upper() == "LANCHERO"))
            escape_in_progress = (memory.get("escape_actor") == subject["token"] and
                                  memory.get("escape_target") is not None)
            carrying_objective = (subject["token"].upper() == "COMANDO" and
                                  barrel.get("barrel_carried"))
            if subject["token"].upper() == "COMANDO":
                combat_health_ok = (subject["health"] > 75 or
                                    carrying_objective and subject["health"] > 50)
            else:
                combat_health_ok = subject["health"] > 45
            counterfire_during_escape = (
                subject["token"].upper() == "CONDUC" and escape_in_progress and
                (direct_fire or close_alert) and combat_health_ok)
            multiple_attackers = sum(1 for hostile in attackers
                                     if hostile.get("attacking") and
                                     hostile.get("attack_target", -1) ==
                                     subject["index"]) > 1
            if carrying_objective:
                # A pistol order did not stop the pursuer in clean run V208;
                # it kept COMANDO in the firing lane for another damage cycle.
                # While carrying the barrel, spend the decision on escape.
                combat_allowed = False
            else:
                combat_allowed = not (subject["token"].upper() == "COMANDO" and
                                      multiple_attackers)
            combat_attempts = memory.setdefault("combat_attempts", {})
            combat_key = f"{subject['token']}:{attacker['index']}"
            combat_attempt_limit = (1 if counterfire_during_escape or
                                    (subject["token"].upper() == "COMANDO" and direct_fire)
                                    else 5)
            combat_interval = (1.0 if subject["token"].upper() == "COMANDO" and direct_fire
                               else 3.0 if carrying_objective or post_place_target or
                               subject["token"].upper() in ("LANCHERO", "CONDUC")
                               else 12.0)
            if ((not escape_in_progress or counterfire_during_escape) and
                    subject["token"].upper() != "LANCHERO" and
                    combat_allowed and
                    combat_attempts.get(combat_key, 0) < combat_attempt_limit and
                    combat_health_ok and
                    _distance(subject, attacker) <=
                    (520 if subject["token"].upper() == "CONDUC" or
                     subject["token"].upper() == "COMANDO" and direct_fire else 360) and
                    (direct_fire or close_damage or close_alert)):
                firearms = [weapon for weapon in subject.get("weapons", [])
                            if weapon not in ("CUCHILLO", "JERINGA", "GRANADA") and
                            subject.get("ammo", {}).get(weapon, -1) != 0]
                preferred_tokens = (("METRALLETA", "PIST")
                                    if subject["token"].upper() == "CONDUC"
                                    else ("PIST",))
                weapon = next((item for token in preferred_tokens for item in firearms
                               if token in item.upper()), firearms[0] if firearms else None)
                if weapon is not None:
                    if subject.get("current_weapon") != weapon:
                        action = {"type": "select_weapon", "actor": subject["index"],
                                  "weapon": weapon}
                        summary = f"selecionando {weapon} contra {attacker['token']} próximo"
                    else:
                        combat_target = memory.get("combat_target")
                        last_combat_order = memory.get("combat_order_time", -1e9)
                        if (combat_target != attacker["index"] or
                                now - last_combat_order >= combat_interval):
                            action = {"type": "attack", "actor": subject["index"],
                                      "target": attacker["index"]}
                            memory["combat_target"] = attacker["index"]
                            memory["combat_actor"] = subject["token"]
                            memory["combat_order_time"] = now
                            combat_attempts[combat_key] = combat_attempts.get(combat_key, 0) + 1
                        else:
                            action = None
                        summary = f"neutralizando {attacker['token']} próximo antes de avançar"
                    return {"action": action, "summary": summary, "memory": memory}

            escape_target = memory.get("escape_target")
            pending_loaded_search = (
                subject["token"].upper() == "COMANDO" and
                barrel.get("barrel_carried") and
                memory.get("loaded_fire_active") and
                memory.get("threat_route_search") is not None)
            keep_carrying_escape = (
                subject["token"].upper() == "COMANDO" and
                barrel.get("barrel_carried") and
                (subject["health"] <= 50 or
                 memory.get("loaded_fire_active") or
                 escape_target is not None))
            if (not pending_loaded_search and
                    memory.get("escape_actor") == subject["token"] and escape_target and
                    (memory.get("escape_enemy", {}).get(subject["token"]) == attacker["token"] or
                     keep_carrying_escape)):
                destination = {"x": escape_target[0], "y": escape_target[1],
                               "z": escape_target[2]}
                if _distance(subject, destination) <= 60:
                    memory.pop("escape_target", None)
                    memory.pop("escape_actor", None)
                    memory.pop("escape_enemy", None)
                    memory.pop("threat_route_search", None)
                    if (subject["token"].upper() == "COMANDO" and
                            not barrel["barrel_carried"]):
                        memory.pop("pickup_target", None)
                        memory.pop("pickup_route_search", None)
                    elif subject["token"].upper() == "CONDUC":
                        memory.pop("conduc_board_target", None)
                        memory.pop("conduc_board_route_search", None)
                    safe_until = memory.setdefault("escape_safe_until", {})
                    safe_until[subject["token"]] = (
                        frame + escape_cooldown(subject))
                    safe_enemy = memory.setdefault("escape_safe_enemy", {})
                    safe_enemy[subject["token"]] = [
                        hostile["token"] for hostile in hostiles
                        if _distance(subject, hostile) <= 600]
                    return {"action": None, "summary": "chegou ao ponto de fuga; retomando objetivo",
                            "memory": memory}
                if is_moving(subject):
                    return {"action": None, "summary": f"fugindo de {attacker['token']} até ponto protegido",
                            "memory": memory}
            if (not pending_loaded_search and
                    subject["token"].upper() == "COMANDO" and
                    barrel.get("barrel_carried") and escape_target is not None and
                    memory.get("threat_route_search") is None):
                failed_target = memory.get("escape_target")
                if failed_target is not None:
                    stalled = memory.setdefault("stalled_move_targets", [])
                    entry = [subject["index"], *failed_target]
                    if not any(old[0] == entry[0] and
                               _distance({"x": old[1], "y": old[2], "z": old[3]},
                                         {"x": entry[1], "y": entry[2], "z": entry[3]}) <= 20
                               for old in stalled):
                        stalled.append(entry)
                        del stalled[:-32]
                # A previous escape waypoint can become stale if the actor
                # stopped short or the threat moved. Reprobe from the current
                # position instead of reissuing a potentially unreachable order.
                memory.pop("escape_target", None)
                memory.pop("escape_actor", None)
                memory.pop("escape_enemy", None)
                memory.pop("threat_route_search", None)
                # Keep the local decision in sync with memory. Otherwise an
                # active-fire fallback below sees the stale target and waits
                # for another route probe while COMANDO is taking shots.
                escape_target = None
            elif (not pending_loaded_search and
                  memory.get("threat_route_search") is None and
                  memory.get("escape_actor") == subject["token"] and escape_target):
                memory.pop("escape_target", None)
                memory.pop("escape_actor", None)
                memory.pop("escape_enemy", None)
                memory.pop("threat_route_search", None)
                escape_target = None

            search = memory.get("threat_route_search")
            urgent_commando_fire = (
                subject["token"].upper() == "COMANDO" and
                (barrel.get("barrel_carried") or
                 memory.get("ferry_arrived") or post_place_target) and
                ((attacker.get("attacking") and
                  attacker.get("attack_target", -1) == subject["index"]) or
                 (reported_under_fire and
                  attacker.get("attack_target", -1) == subject["index"])))
            if (urgent_commando_fire and not escape_target and
                    not pending_loaded_search and search is None):
                # Do not wait for an asynchronous navmesh batch while a
                # guard is directly targeting COMANDO. Before pickup, return
                # to the known safe landing; after placement, reuse its
                # preselected refuge; while loaded, move away from the shooter.
                dx = subject["x"] - attacker["x"]
                dy = (subject["y"] - attacker["y"]) * 9 / 14
                length = math.hypot(dx, dy)
                if length < 1:
                    dx, dy = subject["x"] - observation["map_size"][0] / 2, 0.0
                    length = max(1.0, math.hypot(dx, dy))
                landing_target = memory.get("landing_target")
                if post_place_target:
                    escape_target = list(post_place_target)
                elif (not barrel.get("barrel_carried") and landing_target and
                      _distance(subject, {"x": landing_target[0],
                                          "y": landing_target[1],
                                          "z": landing_target[2]}) > 60):
                    escape_target = list(landing_target)
                elif (subject["token"].upper() == "COMANDO" and
                      barrel.get("barrel_carried")):
                    # Prefer a destination the navmesh has already confirmed;
                    # raw geometric waypoints can lead into deep water.
                    escape_target = _best_recent_escape_probe(
                        subject, hostiles, observation.get("path_probes", []))
                    if escape_target is None:
                        map_width, map_height = observation["map_size"]
                        candidates = []
                        for radius in (360.0, 520.0):
                            for direction in range(16):
                                angle = direction * math.pi / 8
                                x = min(max(subject["x"] + math.cos(angle) * radius,
                                            72.0), max(72.0, map_width - 72.0))
                                y = min(max(subject["y"] + math.sin(angle) * radius * 14 / 9,
                                            subject["z"] + 72.0),
                                        map_height * 14 / 9 + subject["z"] - 72.0)
                                point = [x, y, subject["z"]]
                                if _distance(subject, {"x": x, "y": y,
                                                       "z": subject["z"]}) >= 160:
                                    candidates.append(point)
                        memory["threat_route_search"] = {
                            "actor": subject["index"],
                            "origin": [subject["x"], subject["y"], subject["z"]],
                            "after_sequence": _latest_probe_sequence(observation),
                            "candidates": candidates,
                        }
                        action = {"type": "probe_paths", "actor": subject["index"],
                                  "targets": candidates}
                        return {"action": action,
                                "summary": "sondando uma fuga alcançável sob fogo direto",
                                "memory": memory}
                else:
                    step = (500.0 if subject["token"].upper() == "COMANDO" and
                            barrel.get("barrel_carried") else 900.0)
                    target_x = min(max(subject["x"] + dx / length * step,
                                       0.0), observation["map_size"][0])
                    map_height = observation["map_size"][1]
                    target_y = min(max(subject["y"] + dy / length * step * 14 / 9,
                                       subject["z"]), map_height * 14 / 9 + subject["z"])
                    escape_target = [target_x, target_y, subject["z"]]
                memory["escape_actor"] = subject["token"]
                memory["escape_target"] = escape_target
                memory.setdefault("escape_enemy", {})[subject["token"]] = attacker["token"]
                memory.pop("threat_route_search", None)
                action, summary = paced_move(
                    subject, *escape_target,
                    f"saída imediata da linha de tiro de {attacker['token']}")
                return {"action": action, "summary": summary,
                        "memory": memory}
            origin = [subject["x"], subject["y"], subject["z"]]
            # The actor may keep moving along its old order while a batch is
            # evaluated. Keep the request's original geometry until its full
            # result arrives; the eventual move order is recalculated by the
            # game's normal navmesh handler from the current position.
            if search is None or search.get("actor") != subject["index"]:
                candidates = []
                if (subject["token"].upper() == "COMANDO" and
                        memory.get("ferry_arrived") and objective_hint is not None):
                    # Loaded COMANDO needs refuge points well clear of the
                    # patrol cluster; objective progress resumes after safety.
                    for radius in (900.0,):
                        for direction in range(8):
                            angle = direction * math.pi / 4
                            x = objective_hint["x"] + math.cos(angle) * radius
                            y = objective_hint["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - subject["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, subject["z"]])
                    if barrel.get("barrel_carried"):
                        # Loaded COMANDO can be pinned near the map edge when
                        # every escape probe is a long-range destination. Add
                        # intermediate refuge points so a reachable short
                        # displacement can break contact without routing back
                        # through RADIOEXP on the next decision.
                        for radius in (300.0, 650.0, 1200.0):
                            for direction in range(8):
                                angle = direction * math.pi / 4
                                x = subject["x"] + math.cos(angle) * radius
                                y = subject["y"] + math.sin(angle) * radius * 14 / 9
                                if (0 <= x <= observation["map_size"][0] and
                                        0 <= y * 9 / 14 - subject["z"] <= observation["map_size"][1]):
                                    candidates.append([x, y, subject["z"]])
                    elif post_place_target:
                        # Reuse the safe firing waypoint selected before the
                        # barrel was placed, and probe short alternatives
                        # around it. Generic objective-centered destinations
                        # led straight back through the guard pocket.
                        candidates.append(list(post_place_target))
                        for radius in (300.0, 650.0):
                            for direction in range(8):
                                angle = direction * math.pi / 4
                                x = post_place_target[0] + math.cos(angle) * radius
                                y = post_place_target[1] + math.sin(angle) * radius * 14 / 9
                                if (0 <= x <= observation["map_size"][0] and
                                        0 <= y * 9 / 14 - subject["z"] <= observation["map_size"][1]):
                                    candidates.append([x, y, subject["z"]])
                else:
                    for radius in (450.0, 800.0, 1200.0, 1650.0):
                        for direction in range(8):
                            angle = direction * math.pi / 4
                            x = subject["x"] + math.cos(angle) * radius
                            y = subject["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - subject["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, subject["z"]])
                search = {"actor": subject["index"], "origin": origin,
                          "after_sequence": _latest_probe_sequence(observation),
                          "candidates": candidates}
                memory["threat_route_search"] = search
            probes = observation.get("path_probes", [])
            batch_complete = _probe_batch_matches(
                probes, subject["index"], search["candidates"],
                search.get("after_sequence", -1))
            if not batch_complete:
                action = {"type": "probe_paths", "actor": subject["index"],
                          "targets": search["candidates"]}
                return {"action": action,
                        "summary": f"calculando rota de fuga de {attacker['token']}",
                        "memory": memory}
            reachable = [probe for probe in probes if probe.get("reachable")]
            if (subject["token"].upper() == "COMANDO" and
                    barrel.get("barrel_carried")):
                fresh_escape = [probe for probe in reachable
                                if not is_stalled_target(subject, probe["target"])]
                if fresh_escape:
                    reachable = fresh_escape
            escape_radius = (650.0 if subject["token"].upper() == "COMANDO" and
                             barrel.get("barrel_carried") else
                             600.0 if subject["token"].upper() == "COMANDO" and
                             memory.get("ferry_arrived") else 360.0)
            endpoint_safe = [probe for probe in reachable if all(
                _distance({"x": probe["target"][0], "y": probe["target"][1],
                           "z": probe["target"][2]}, hostile) >= escape_radius
                for hostile in hostiles)]
            direct_loaded_fire = (
                subject["token"].upper() == "COMANDO" and
                barrel.get("barrel_carried") and
                ((attacker.get("attacking") and
                  attacker.get("attack_target", -1) == subject["index"]) or
                 (reported_under_fire and
                  attacker.get("attack_target", -1) == subject["index"])))
            if subject["token"].upper() == "COMANDO" and barrel.get("barrel_carried") and not direct_loaded_fire:
                escape_radius = 300.0
                endpoint_safe = [probe for probe in reachable if all(
                    _distance({"x": probe["target"][0], "y": probe["target"][1],
                               "z": probe["target"][2]}, hostile) >= escape_radius
                    for hostile in hostiles)]
            route_pool = endpoint_safe or reachable
            if (subject["token"].upper() == "COMANDO" and
                    (barrel.get("barrel_carried") or post_place_target)):
                # V223 exposed a zero-distance escape loop: when no endpoint
                # met the ideal clearance radius, the fallback selected
                # [1198, 357] while COMANDO was already at [1197, 357]. Keep
                # reachable refuge candidates that create real separation
                # from the current attacker, so a completed escape leaves its
                # firing lane before the delivery route resumes.
                current_clearance = min(
                    (_distance(subject, hostile) for hostile in hostiles),
                    default=0.0)
                # Don't demand another 120 units once COMANDO is already
                # outside the alerted-threat radius. That rule could reject
                # every route toward RADIOEXP and repeatedly choose distant
                # perimeter points. Below the radius, still seek a useful
                # clearance gain, capped at the alerted radius.
                required_clearance = min(
                    current_clearance + 120,
                    520.0 if direct_loaded_fire else 300.0)
                meaningful_escape = [probe for probe in reachable
                    if _distance(subject, {
                           "x": probe["target"][0], "y": probe["target"][1],
                           "z": probe["target"][2]}) >= 180 and
                       min((_distance({"x": probe["target"][0],
                                      "y": probe["target"][1],
                                      "z": probe["target"][2]}, hostile)
                            for hostile in hostiles), default=0.0) >=
                       required_clearance]
                if meaningful_escape:
                    route_pool = meaningful_escape
                else:
                    displaced_escape = [probe for probe in reachable
                        if _distance(subject, {
                               "x": probe["target"][0],
                               "y": probe["target"][1],
                               "z": probe["target"][2]}) >= 180]
                    if displaced_escape:
                        route_pool = displaced_escape
                    else:
                        # If no 180-unit displacement is reachable under
                        # direct fire, keep moving toward the safest reachable
                        # endpoint instead of stalling or ordering a return to
                        # RADIOEXP from the firing lane.
                        if direct_loaded_fire and reachable:
                            route_pool = reachable
                        elif direct_loaded_fire:
                            memory.pop("threat_route_search", None)
                            return {"action": None,
                                    "summary": "sem rota alcançável enquanto COMANDO está sob fogo",
                                    "memory": memory}
                        # No displacement candidate was found. Do not label
                        # the current location a refuge; press the objective
                        # route and re-evaluate on the next observation.
                        memory.pop("threat_route_search", None)
                        if objective_hint is None:
                            return {"action": None,
                                    "summary": "sem abrigo alcançável nem objetivo carregado",
                                    "memory": memory}
                        delivery_target = memory.get("delivery_target")
                        if (delivery_target is None or
                                _distance(subject, {
                                    "x": delivery_target[0],
                                    "y": delivery_target[1],
                                    "z": delivery_target[2]}) <= 60):
                            delivery_target = [objective_hint["x"],
                                               objective_hint["y"],
                                               objective_hint["z"]]
                        action, summary = paced_move(
                            subject, *delivery_target,
                            "prosseguindo ao RADIOEXP sem waypoint de fuga útil")
                        return {"action": action, "summary": summary,
                                "memory": memory}
            escape_goal = (post_place_target if subject["token"].upper() == "COMANDO" and
                           post_place_target else
                           barrel if subject["token"].upper() == "COMANDO" and
                           not barrel.get("barrel_carried") else
                           objective_hint if subject["token"].upper() == "COMANDO"
                           else raft if subject["token"].upper() == "LANCHERO"
                           else camion if subject["token"].upper() == "CONDUC"
                           else None)
            if isinstance(escape_goal, (list, tuple)) and len(escape_goal) >= 3:
                escape_goal = {"x": escape_goal[0], "y": escape_goal[1],
                               "z": escape_goal[2]}
            if escape_goal is not None and subject["token"].upper() in ("LANCHERO", "CONDUC"):
                current_goal_distance = _distance(subject, escape_goal)
                progress_routes = [probe for probe in reachable if
                    _distance({"x": probe["target"][0], "y": probe["target"][1],
                               "z": probe["target"][2]}, escape_goal) <
                    current_goal_distance - 60]
                if progress_routes:
                    route_pool = progress_routes
            # Keep the escape candidate filtered for clearance, then strongly
            # prefer the candidate that leaves COMANDO closest to RADIOEXP.
            goal_weight = (1.0 if subject["token"].upper() == "COMANDO" and
                           barrel.get("barrel_carried") else
                           0.6 if subject["token"].upper() == "COMANDO" and
                           post_place_target else
                           0.2 if subject["token"].upper() == "COMANDO" and
                           memory.get("ferry_arrived") else 0.35)
            best = max(route_pool, key=lambda probe: _route_safety_score(
                           probe, hostiles, carrying=barrel.get("barrel_carried"),
                           direct_fire=(direct_loaded_fire if
                               subject["token"].upper() == "COMANDO" and
                               barrel.get("barrel_carried") else None)) -
                       (_distance({"x": probe["target"][0], "y": probe["target"][1],
                                   "z": probe["target"][2]}, escape_goal) * goal_weight
                        if escape_goal is not None else 0),
                       default=None)
            memory.pop("threat_route_search", None)
            if best is None:
                return {"action": None, "summary": "sem rota de fuga alcançável no navmesh",
                        "memory": memory}
            memory["escape_actor"] = subject["token"]
            memory["escape_target"] = best["target"]
            escape_enemy = memory.setdefault("escape_enemy", {})
            escape_enemy[subject["token"]] = attacker["token"]
            safe_until = memory.setdefault("escape_safe_until", {})
            safe_until[subject["token"]] = (
                frame + escape_cooldown(subject))
            safe_enemy = memory.setdefault("escape_safe_enemy", {})
            safe_enemy[subject["token"]] = attacker["token"]
            action, summary = paced_move(subject, *best["target"],
                f"fugindo de {attacker['token']} por rota segura")
            return {"action": action, "summary": summary, "memory": memory}

    # Protect CONDUC before ferry operations. Threat arbitration above remains
    # active while he moves; route probes choose a safe side of CAMION instead
    # of sending him straight through a guard's firing lane. Do this at the
    # start of the mission, before LANCHERO's ferry approach gives nearby
    # patrols time to close on the truck route.
    if (conduc is not None and camion is not None and not conduc["dead"] and
            not conduc["boarded"] and conduc["health"] > 0):
        if observation.get("selected") != conduc["index"]:
            return {"action": {"type": "select_actor", "actor": conduc["index"]},
                    "summary": "selecionando CONDUC para embarcar no CAMION",
                    "memory": memory}
        if ("METRALLETA" in conduc.get("weapons", []) and
                conduc.get("ammo", {}).get("METRALLETA", -1) != 0 and
                conduc.get("current_weapon") != "METRALLETA"):
            return {"action": {"type": "select_weapon", "actor": conduc["index"],
                               "weapon": "METRALLETA"},
                    "summary": "preparando a metralhadora de CONDUC para a travessia",
                    "memory": memory}
        if _distance(conduc, camion) > 72:
            board_target = memory.get("conduc_board_target")
            if board_target is not None and _distance(conduc, {
                    "x": board_target[0], "y": board_target[1],
                    "z": board_target[2]}) > 12:
                if is_moving(conduc):
                    return {"action": None, "summary": "CONDUC avançando pela rota segura até o CAMION",
                            "memory": memory}
                memory.pop("conduc_board_target", None)
                memory.pop("conduc_board_route_search", None)
            search = memory.get("conduc_board_route_search")
            if search is None:
                candidates = [[camion["x"], camion["y"], camion["z"]]]
                for direction in range(8):
                    angle = direction * math.tau / 8
                    x = camion["x"] + math.cos(angle) * 50.0
                    y = camion["y"] + math.sin(angle) * 50.0 * 14 / 9
                    if (0 <= x <= observation["map_size"][0] and
                            0 <= y * 9 / 14 - camion["z"] <= observation["map_size"][1]):
                        candidates.append([x, y, camion["z"]])
                search = {"origin": [conduc["x"], conduc["y"], conduc["z"]],
                          "after_sequence": _latest_probe_sequence(observation),
                          "candidates": candidates}
                memory["conduc_board_route_search"] = search
            probes = observation.get("path_probes", [])
            if not _probe_batch_matches(probes, conduc["index"],
                                        search["candidates"],
                                        search.get("after_sequence", -1)):
                return {"action": {"type": "probe_paths", "actor": conduc["index"],
                                    "targets": search["candidates"]},
                        "summary": "avaliando rotas seguras de CONDUC até o CAMION",
                        "memory": memory}
            reachable = [probe for probe in probes if probe.get("reachable") and
                         _distance({"x": probe["target"][0],
                                    "y": probe["target"][1],
                                    "z": probe["target"][2]}, camion) <= 80]
            best = max(reachable, key=lambda probe: _route_safety_score(
                probe, hostiles) - _distance(
                    {"x": probe["target"][0], "y": probe["target"][1],
                     "z": probe["target"][2]}, camion) * 0.15, default=None)
            memory.pop("conduc_board_route_search", None)
            if best is None:
                return {"action": None,
                        "summary": "nenhum acesso alcançável ao CAMION",
                        "memory": memory}
            memory["conduc_board_target"] = best["target"]
            action, summary = paced_move(conduc, *best["target"],
                "levando CONDUC ao CAMION por uma rota segura")
            return {"action": action, "summary": summary, "memory": memory}
        if is_moving(conduc):
            return {"action": None, "summary": "CONDUC alcançando o CAMION para embarcar",
                    "memory": memory}
        action, summary = paced_interact(
            "board-conduc", "embarcando CONDUC no CAMION", 1500)
        return {"action": action, "summary": summary, "memory": memory}

    # Keep COMANDO low while waiting for and approaching the ferry. The V236
    # trace showed him losing most of his health on the exposed walk to the
    # pickup shore before the existing post-landing crawl rule could run.
    if (not memory.get("ferry_loaded") and not commando["boarded"] and
            _distance(commando, raft) > 90 and not commando["crawling"]):
        if observation.get("selected") != commando["index"]:
            return {"action": {"type": "select_actor", "actor": commando["index"]},
                    "summary": "selecionando COMANDO para avançar rastejando",
                    "memory": memory}
        action, summary = stance_action(commando, True,
            "ativando rastejo antes da aproximação à balsa")
        return {"action": action, "summary": summary, "memory": memory}

    # The first shoreline was selected by the diagnostic mission route search
    # and is also the point used by the existing 0000 ferry harness.
    if not memory.get("ferry_loaded"):
        if not lanchero["boarded"]:
            if _distance(lanchero, raft) > 90:
                board_target = memory.get("lanchero_board_target")
                if board_target is not None and _distance(lanchero, {
                        "x": board_target[0], "y": board_target[1],
                        "z": board_target[2]}) > 12:
                    if is_moving(lanchero):
                        return {"action": None,
                                "summary": "LANCHERO avançando pela rota segura até a balsa",
                                "memory": memory}
                    memory.pop("lanchero_board_target", None)
                    memory.pop("board_route_search", None)
                search = memory.get("board_route_search")
                if search is None:
                    candidates = [[raft["x"], raft["y"], raft["z"]]]
                    # Probe a wider ring so the last part of the ferry
                    # approach can choose a safe side before entering the
                    # immediate boarding radius. A single ring at 45 units
                    # forced LANCHERO through VIGI_LANCH2's firing pocket in
                    # V215–V218.
                    for radius in (45.0, 200.0, 400.0):
                        for direction in range(8):
                            angle = direction * math.tau / 8
                            x = raft["x"] + math.cos(angle) * radius
                            y = raft["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - raft["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, raft["z"]])
                    search = {"origin": [lanchero["x"], lanchero["y"], lanchero["z"]],
                              "after_sequence": _latest_probe_sequence(observation),
                              "candidates": candidates}
                    memory["board_route_search"] = search
                probes = observation.get("path_probes", [])
                if not _probe_batch_matches(probes, lanchero["index"],
                                            search["candidates"],
                                            search.get("after_sequence", -1)):
                    return {"action": {"type": "probe_paths", "actor": lanchero["index"],
                                        "targets": search["candidates"]},
                            "summary": "avaliando caminhos seguros até a balsa",
                            "memory": memory}
                reachable = [probe for probe in probes if probe.get("reachable") and
                             _distance({"x": probe["target"][0],
                                        "y": probe["target"][1],
                                        "z": probe["target"][2]}, raft) <= 420]
                current_ferry_distance = _distance(lanchero, raft)
                progress_routes = [probe for probe in reachable if
                    _distance({"x": probe["target"][0],
                               "y": probe["target"][1],
                               "z": probe["target"][2]}, raft) <
                    current_ferry_distance - 60]
                if progress_routes:
                    reachable = progress_routes
                best = max(reachable, key=lambda probe: _route_safety_score(
                    probe, hostiles) - _distance(
                        {"x": probe["target"][0], "y": probe["target"][1],
                         "z": probe["target"][2]}, raft) * 0.1, default=None)
                memory.pop("board_route_search", None)
                if best is None:
                    return {"action": None,
                            "summary": "nenhum acesso seguro alcançável à balsa",
                            "memory": memory}
                memory["lanchero_board_target"] = best["target"]
                action, summary = paced_move(lanchero, *best["target"],
                    "aproximando LANCHERO da balsa por uma rota segura")
                return {"action": action, "summary": summary, "memory": memory}
            memory.pop("lanchero_board_target", None)
            if is_moving(lanchero):
                return {"action": None, "summary": "LANCHERO se aproximando da balsa", "memory": memory}
            if observation.get("selected") != lanchero["index"]:
                return {"action": {"type": "select_actor", "actor": lanchero["index"]},
                        "summary": "selecionando LANCHERO para usar a balsa", "memory": memory}
            action, summary = paced_interact("board-lanchero", "embarcando LANCHERO na balsa")
            return {"action": action, "summary": summary, "memory": memory}

        if not commando["boarded"]:
            if _distance(raft, {"x": pickup_shore[0], "y": pickup_shore[1], "z": pickup_shore[2]}) > 105:
                if is_moving(raft):
                    return {"action": None, "summary": "balsa navegando ao ponto de embarque", "memory": memory}
                if observation.get("selected") != lanchero["index"]:
                    return {"action": {"type": "select_actor", "actor": lanchero["index"]},
                            "summary": "selecionando piloto", "memory": memory}
                action, summary = paced_move(lanchero, *pickup_shore,
                    "levando balsa ao ponto de embarque de COMANDO")
                return {"action": action, "summary": summary, "memory": memory}
            if _distance(commando, raft) > 90:
                board_target = memory.get("commando_board_target")
                if board_target is not None and _distance(commando, {
                        "x": board_target[0], "y": board_target[1],
                        "z": board_target[2]}) > 12:
                    if is_moving(commando):
                        return {"action": None,
                                "summary": "COMANDO avançando pela rota segura até a balsa",
                                "memory": memory}
                    memory.pop("commando_board_target", None)
                    memory.pop("commando_board_route_search", None)
                search = memory.get("commando_board_route_search")
                if search is None:
                    candidates = [[raft["x"], raft["y"], raft["z"]]]
                    for direction in range(8):
                        angle = direction * math.tau / 8
                        x = raft["x"] + math.cos(angle) * 45.0
                        y = raft["y"] + math.sin(angle) * 45.0 * 14 / 9
                        if (0 <= x <= observation["map_size"][0] and
                                0 <= y * 9 / 14 - raft["z"] <= observation["map_size"][1]):
                            candidates.append([x, y, raft["z"]])
                    search = {"origin": [commando["x"], commando["y"], commando["z"]],
                              "after_sequence": _latest_probe_sequence(observation),
                              "candidates": candidates}
                    memory["commando_board_route_search"] = search
                probes = observation.get("path_probes", [])
                if not _probe_batch_matches(probes, commando["index"],
                                            search["candidates"],
                                            search.get("after_sequence", -1)):
                    return {"action": {"type": "probe_paths", "actor": commando["index"],
                                        "targets": search["candidates"]},
                            "summary": "avaliando caminhos seguros de COMANDO até a balsa",
                            "memory": memory}
                reachable = [probe for probe in probes if probe.get("reachable") and
                             _distance({"x": probe["target"][0],
                                        "y": probe["target"][1],
                                        "z": probe["target"][2]}, raft) <= 75]
                best = max(reachable, key=lambda probe: _route_safety_score(
                    probe, hostiles) - _distance(
                        {"x": probe["target"][0], "y": probe["target"][1],
                         "z": probe["target"][2]}, raft) * 0.1, default=None)
                memory.pop("commando_board_route_search", None)
                if best is None:
                    return {"action": None,
                            "summary": "nenhum acesso seguro de COMANDO alcançável à balsa",
                            "memory": memory}
                memory["commando_board_target"] = best["target"]
                action, summary = paced_move(commando, *best["target"],
                    "aproximando COMANDO da balsa por uma rota segura")
                return {"action": action, "summary": summary, "memory": memory}
            memory.pop("commando_board_target", None)
            if commando["crawling"]:
                action, summary = stance_action(commando, False,
                    "levantando COMANDO para embarcar na balsa")
                return {"action": action, "summary": summary,
                        "memory": memory}
            if is_moving(commando):
                return {"action": None, "summary": "COMANDO se aproximando da balsa", "memory": memory}
            if observation.get("selected") != commando["index"]:
                return {"action": {"type": "select_actor", "actor": commando["index"]},
                        "summary": "selecionando COMANDO para embarcar", "memory": memory}
            action, summary = paced_interact(
                "board-commando", "aproximando COMANDO e embarcando", 4000)
            return {"action": action, "summary": summary, "memory": memory}
        memory["ferry_loaded"] = True

    # The native game can report COMANDO aboard for one observation after the
    # interact order, then place him back on shore when control switches to
    # LANCHERO. Do not let the ferry depart on that transient state. Re-enter
    # the boarding phase while the raft is still at the pickup shore.
    if (memory.get("ferry_loaded") and not commando["boarded"] and
            not memory.get("ferry_arrived") and
            _distance(raft, {"x": pickup_shore[0], "y": pickup_shore[1],
                             "z": pickup_shore[2]}) <= 105):
        memory["ferry_loaded"] = False
        memory.pop("commando_board_target", None)
        memory.pop("commando_board_route_search", None)
        return {"action": None,
                "summary": "confirmando COMANDO a bordo antes da travessia",
                "memory": memory}

    if not memory.get("ferry_arrived"):
        landing_target = memory.get("landing_target")
        if landing_target is None:
            # Unload on the far side of the barrel instead of stopping beside
            # it, where the objective guards can shoot the commando before he
            # has time to enter a low stance.
            candidates = []
            radius = 300.0
            for direction in range(16):
                angle = direction * math.tau / 16
                x = barrel["x"] + math.cos(angle) * radius
                y = barrel["y"] + math.sin(angle) * radius * 14 / 9
                if (0 <= x <= observation["map_size"][0] and
                        0 <= y * 9 / 14 - barrel["z"] <= observation["map_size"][1]):
                    point = {"x": x, "y": y, "z": barrel["z"]}
                    clearance = min((_distance(point, hostile) for hostile in hostiles),
                                    default=radius)
                    candidates.append((clearance, -_distance(point, barrel),
                                       [x, y, barrel["z"]]))
            landing_target = max(candidates, default=(0, 0,
                [barrel["x"] + 90, barrel["y"], barrel["z"]]))[2]
            memory["landing_target"] = landing_target
        landing = {"x": landing_target[0], "y": landing_target[1], "z": landing_target[2]}
        if _distance(raft, landing) > 105:
            if is_moving(raft):
                return {"action": None, "summary": "balsa levando COMANDO até a margem do barril", "memory": memory}
            pilot = next((actor for actor in actors
                          if actor["index"] == raft.get("vehicle_driver") and
                          actor["boarded"] and
                          actor.get("boarded_vehicle") == raft["index"]), None)
            if pilot is None:
                pilot = next((actor for actor in (lanchero, commando)
                              if actor["boarded"] and
                              actor.get("boarded_vehicle") == raft["index"]), None)
            if pilot is None:
                return {"action": None,
                        "summary": "aguardando piloto confirmado na balsa",
                        "memory": memory}
            if observation.get("selected") != pilot["index"]:
                return {"action": {"type": "select_actor", "actor": pilot["index"]},
                        "summary": f"selecionando {pilot['token']} para pilotar a balsa",
                        "memory": memory}
            action, summary = paced_move(pilot, *landing_target,
                "levando COMANDO a um ponto de desembarque mais seguro")
            return {"action": action, "summary": summary, "memory": memory}
        memory["ferry_arrived"] = True

    if commando["boarded"]:
        vehicle = next((a for a in actors if a["index"] == commando.get("boarded_vehicle")), raft)
        driver_index = vehicle.get("vehicle_driver", -1)
        pilot = next((a for a in actors if a["index"] == driver_index), lanchero)
        landing_target = memory.get("landing_target", [barrel["x"], barrel["y"], barrel["z"]])
        if (memory.get("disembark_attempts", 0) >= 1 and
                pilot["boarded"] and _distance(raft, {
                    "x": landing_target[0], "y": landing_target[1],
                    "z": landing_target[2]}) > 30):
            if is_moving(raft):
                return {"action": None, "summary": "reposicionando balsa para desembarque seguro", "memory": memory}
            if observation.get("selected") != pilot["index"]:
                return {"action": {"type": "select_actor", "actor": pilot["index"]},
                        "summary": "selecionando piloto para atracar", "memory": memory}
            action, summary = paced_move(pilot, *landing_target,
                "reposicionando a balsa no ponto seguro de desembarque")
            return {"action": action, "summary": summary, "memory": memory}
        if driver_index == commando["index"]:
            exit_actor = next((a for a in actors if a["index"] != driver_index and
                               a["boarded"] and a.get("boarded_vehicle") == vehicle["index"]), commando)
        else:
            exit_actor = commando
        if observation.get("selected") != exit_actor["index"]:
            return {"action": {"type": "select_actor", "actor": exit_actor["index"]},
                    "summary": f"selecionando {exit_actor['token']} para desembarcar", "memory": memory}
        memory["disembark_attempts"] = memory.get("disembark_attempts", 0) + 1
        action, summary = paced_interact("disembark-commando",
            f"desembarcando {exit_actor['token']} na margem", 4000)
        return {"action": action, "summary": summary, "memory": memory}

    # Keep the final interaction radius free for standing. The pickup phase
    # below needs COMANDO upright, and reasserting crawl here caused a
    # standing/crawling loop that consumed health without collecting BARRIL1.
    if (not commando["crawling"] and not barrel["barrel_carried"] and
            _distance(commando, barrel) > 48 and
            not (objective_hint is not None and
                 _distance(barrel, objective_hint) < 100) and
            not memory.get("post_place_escape_target")):
        if observation.get("selected") != commando["index"]:
            return {"action": {"type": "select_actor", "actor": commando["index"]},
                    "summary": "selecionando COMANDO para avançar rastejando", "memory": memory}
        action, summary = stance_action(commando, True,
            "ativando rastejo antes de entrar na área hostil")
        return {"action": action, "summary": summary, "memory": memory}

    objective = next((item for item in objectives if item["token"].upper() == "RADIOEXP"), None)
    barrel = next((item for item in actors if item["token"].upper() == "BARRIL1" and
                   item["explosive_barrel"] and not item["barrel_detonated"]), None)
    if objective is None or barrel is None:
        return {"action": None, "summary": "faltam RADIOEXP ou BARRIL1 no estado", "memory": memory}
    if objective["completed"]:
        return {"action": None, "summary": "RADIOEXP concluido; aguardando estado final", "memory": memory}

    carriers = sorted((a for a in actors if a["controllable"] and a["can_carry_barrel"] and
                       not a["dead"] and not a["extracted"]), key=lambda a: a["index"])
    if not carriers:
        return {"action": None, "summary": "nenhum personagem pode carregar o barril", "memory": memory}
    actor = next((a for a in carriers if a["token"].upper() == "COMANDO"), carriers[0])
    phase = memory.get("phase", "pickup")
    barrel_carried = barrel["barrel_carried"]

    if observation.get("selected") != actor["index"]:
        memory["phase"] = phase
        return {"action": {"type": "select_actor", "actor": actor["index"]},
                "summary": f"selecionando {actor['token']}", "memory": memory}

    if phase == "pickup" and barrel_carried:
        phase = "deliver"
    if (phase == "pickup" and not barrel_carried and
            _distance(barrel, objective) < 100):
        # Recover the post-placement phase when a runner restarts from a
        # saved or interrupted mission with BARRIL1 already at RADIOEXP.
        phase = "retreat"
    if phase == "deliver" and not barrel_carried:
        # Classify the barrel by its position. The actor may already have
        # retreated beyond the objective radius after a successful placement.
        if _distance(barrel, objective) < 100:
            phase = "retreat"
            # Placement starts a new defensive phase. Reuse the pistol budget
            # against a guard that was already engaged while carrying.
            attempts = memory.setdefault("combat_attempts", {})
            for key in list(attempts):
                if key.startswith("COMANDO:"):
                    attempts.pop(key, None)
        else:
            phase = "pickup"
    if phase == "retreat" and barrel["barrel_detonated"]:
        phase = "detonated"
        memory.pop("post_place_escape_target", None)

    if phase == "pickup":
        target = memory.get("pickup_target")
        if _distance(actor, barrel) > 48:
            if target is not None and _distance(actor, {
                    "x": target[0], "y": target[1], "z": target[2]}) > 12:
                if is_moving(actor):
                    action, summary = None, "avançando pela aproximação avaliada ao barril"
                else:
                    action, summary = paced_move(actor, *target,
                        "indo ao ponto seguro junto ao barril")
            else:
                memory.pop("pickup_target", None)
                goal = [barrel["x"], barrel["y"], barrel["z"]]
                search = memory.get("pickup_route_search")
                origin = [actor["x"], actor["y"], actor["z"]]
                if search is None or search["goal"] != goal:
                    candidates = [goal]
                    for direction in range(8):
                        angle = direction * math.pi / 4
                        x = barrel["x"] + math.cos(angle) * 36.0
                        y = barrel["y"] + math.sin(angle) * 36.0 * 14 / 9
                        if (0 <= x <= observation["map_size"][0] and
                                0 <= y * 9 / 14 - barrel["z"] <= observation["map_size"][1]):
                            candidates.append([x, y, barrel["z"]])
                    search = {"goal": goal, "origin": origin,
                              "after_sequence": _latest_probe_sequence(observation),
                              "candidates": candidates}
                    memory["pickup_route_search"] = search
                probes = observation.get("path_probes", [])
                batch_complete = _probe_batch_matches(
                    probes, actor["index"], search["candidates"],
                    search.get("after_sequence", -1))
                if not batch_complete:
                    action = {"type": "probe_paths", "actor": actor["index"],
                              "targets": search["candidates"]}
                    summary = "avaliando aproximações seguras ao BARRIL1"
                else:
                    reachable = [probe for probe in probes if probe.get("reachable")]
                    best = max(reachable, key=lambda probe: _route_safety_score(
                                   probe, hostiles,
                                   carrying=bool(memory.get("ferry_arrived"))),
                               default=None)
                    if best is None:
                        action, summary = None, "nenhuma aproximação alcançável ao BARRIL1"
                    else:
                        memory.pop("pickup_route_search", None)
                        memory["pickup_target"] = best["target"]
                        action, summary = paced_move(actor, *best["target"],
                            "indo ao ponto seguro junto ao barril")
        else:
            memory.pop("pickup_target", None)
            if actor.get("crawling"):
                action, summary = stance_action(actor, False,
                    "levantando antes de carregar BARRIL1")
            else:
                action, summary = paced_interact(
                    "pickup-barrel", "pegando o barril", 4000)
    elif phase == "deliver":
        objective_distance = _distance(actor, objective)
        if objective_distance > 48:
            target = memory.get("delivery_target")
            if objective_distance <= 180:
                target = [objective["x"], objective["y"], objective["z"]]
                memory["delivery_target"] = target
                memory.pop("delivery_route_search", None)
                actor_key = str(actor["index"])
                memory.setdefault("last_move_targets", {}).pop(actor_key, None)
                memory.setdefault("last_move_times", {}).pop(actor_key, None)
                memory.pop(f"motion_{actor['index']}", None)
            if is_stalled_target(actor, target):
                memory.pop("delivery_target", None)
                memory.pop("delivery_route_search", None)
                target = None
            target_is_goal = (target is not None and
                _distance({"x": target[0], "y": target[1], "z": target[2]}, objective) <= 48)
            target_distance = (_distance(actor, {"x": target[0], "y": target[1], "z": target[2]})
                               if target is not None else float("inf"))
            if target is not None and (target_is_goal or target_distance > 72):
                if is_moving(actor):
                    action, summary = None, "levando barril pela rota de menor risco"
                else:
                    action, summary = paced_move(actor, *target,
                        "avançando pelo caminho avaliado até RADIOEXP")
            else:
                if target is not None:
                    visited_targets = memory.setdefault("delivery_visited_targets", [])
                    if target_distance <= 72 and not any(
                            _distance({"x": point[0], "y": point[1], "z": point[2]},
                                      {"x": target[0], "y": target[1], "z": target[2]}) <= 72
                            for point in visited_targets):
                        visited_targets.append(list(target))
                    memory.pop("delivery_target", None)
                    memory.pop("delivery_route_search", None)
                goal = [objective["x"], objective["y"], objective["z"]]
                search = memory.get("delivery_route_search")
                origin = [actor["x"], actor["y"], actor["z"]]
                if search is None or search["goal"] != goal:
                    candidates = [goal]
                    for radius in (120.0, 300.0, 480.0):
                        for direction in range(8):
                            angle = direction * math.pi / 4
                            x = objective["x"] + math.cos(angle) * radius
                            y = objective["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - objective["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, objective["z"]])
                    # Add south-east staging points for loaded routes. The
                    # V214 trace repeatedly chose the closest eastern point
                    # near the radio, crossed CUARTEL0's firing lane, and
                    # then reset the visited-target list back onto that same
                    # approach. These farther points let navmesh scoring pick
                    # a route around the guard pocket before turning west.
                    if barrel.get("barrel_carried"):
                        for angle in (0.0, math.pi / 8, math.pi / 4,
                                      3 * math.pi / 8, math.pi / 2):
                            radius = 800.0
                            x = objective["x"] + math.cos(angle) * radius
                            y = objective["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - objective["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, objective["z"]])
                    search = {"goal": goal, "origin": origin,
                              "after_sequence": _latest_probe_sequence(observation),
                              "candidates": candidates}
                    memory["delivery_route_search"] = search
                probes = observation.get("path_probes", [])
                batch_complete = _probe_batch_matches(
                    probes, actor["index"], search["candidates"],
                    search.get("after_sequence", -1))
                if not batch_complete:
                    action = {"type": "probe_paths", "actor": actor["index"],
                              "targets": search["candidates"]}
                    summary = "avaliando rotas possíveis até RADIOEXP"
                else:
                    reachable = [probe for probe in probes if probe.get("reachable")]
                    detour_routes = [probe for probe in reachable if
                                     _distance({"x": probe["target"][0],
                                                "y": probe["target"][1],
                                                "z": probe["target"][2]}, objective) <=
                                     objective_distance + 350 and
                                     not is_stalled_target(actor, probe["target"]) and
                                     not any(_distance({
                                         "x": probe["target"][0],
                                         "y": probe["target"][1],
                                         "z": probe["target"][2]},
                                         {"x": point[0], "y": point[1],
                                          "z": point[2]}) <= 72
                                             for point in memory.get(
                                                 "delivery_visited_targets", []))]
                    if not detour_routes:
                        stalled = memory.get("stalled_move_targets", [])
                        memory["stalled_move_targets"] = [
                            entry for entry in stalled
                            if entry[0] != actor["index"]]
                        memory["delivery_visited_targets"] = []
                        detour_routes = [probe for probe in reachable if
                                         _distance({"x": probe["target"][0],
                                                    "y": probe["target"][1],
                                                    "z": probe["target"][2]}, objective) <=
                                         objective_distance + 700]
                    delivery_direct_fire = any(
                        hostile.get("attacking") and
                        hostile.get("attack_target", -1) == actor["index"]
                        for hostile in hostiles)
                    best = max(detour_routes, key=lambda probe: _route_safety_score(
                                   probe, hostiles, carrying=True,
                                   direct_fire=delivery_direct_fire) -
                                   max(0.0, _distance({
                                       "x": probe["target"][0],
                                       "y": probe["target"][1],
                                       "z": probe["target"][2]}, objective) -
                                       objective_distance) * 3.0,
                               default=None)
                    selected_target = best["target"] if best is not None else None
                    memory.pop("delivery_route_search", None)
                    if selected_target is None:
                        action, summary = None, "sem aproximação alcançável mais próxima e segura ao RADIOEXP"
                    else:
                        memory["delivery_target"] = selected_target
                        action, summary = paced_move(actor, *selected_target,
                            "avançando pela etapa segura até RADIOEXP")
        else:
            escape_target = memory.get("post_place_escape_target")
            if (escape_target is None and actor["health"] <= 40 and
                    objective_distance <= 48):
                # At critical health, do not spend another live-fire frame on
                # a route probe before placing the barrel. Choose a nearby
                # retreat direction from observed hostiles, place now, then
                # let the post-placement threat planner move COMANDO out.
                emergency_points = []
                for direction in range(8):
                    angle = direction * math.tau / 8
                    x = objective["x"] + math.cos(angle) * 300.0
                    y = objective["y"] + math.sin(angle) * 300.0 * 14 / 9
                    if (0 <= x <= observation["map_size"][0] and
                            0 <= y * 9 / 14 - objective["z"] <= observation["map_size"][1]):
                        point = {"x": x, "y": y, "z": objective["z"]}
                        clearance = min((_distance(point, hostile)
                                         for hostile in hostiles), default=300.0)
                        emergency_points.append((clearance -
                            _distance(actor, point) * 0.1,
                            [x, y, objective["z"]]))
                if emergency_points:
                    escape_target = max(emergency_points, key=lambda item: item[0])[1]
                    memory["post_place_escape_target"] = escape_target
            if escape_target is not None:
                action, summary = paced_interact("place-barrel",
                    "posicionando barril no RADIOEXP")
            else:
                search = memory.get("post_place_route_search")
                if search is None:
                    candidates = []
                    # Pick a firing position far enough from RADIOEXP to leave
                    # the guard pocket, while staying within pistol range.
                    for radius in (300.0, 380.0, 460.0):
                        for direction in range(8):
                            angle = direction * math.pi / 4
                            x = objective["x"] + math.cos(angle) * radius
                            y = objective["y"] + math.sin(angle) * radius * 14 / 9
                            if (0 <= x <= observation["map_size"][0] and
                                    0 <= y * 9 / 14 - objective["z"] <= observation["map_size"][1]):
                                candidates.append([x, y, objective["z"]])
                    search = {"origin": [actor["x"], actor["y"], actor["z"]],
                              "after_sequence": _latest_probe_sequence(observation),
                              "candidates": candidates}
                    memory["post_place_route_search"] = search
                probes = observation.get("path_probes", [])
                if not _probe_batch_matches(probes, actor["index"],
                                            search["candidates"],
                                            search.get("after_sequence", -1)):
                    action = {"type": "probe_paths", "actor": actor["index"],
                              "targets": search["candidates"]}
                    summary = "avaliando retirada curta antes de colocar o barril"
                else:
                    in_range = [probe for probe in probes if probe.get("reachable") and
                                300 <= _distance({"x": probe["target"][0],
                                                  "y": probe["target"][1],
                                                  "z": probe["target"][2]}, objective) <= 480]
                    safe = [probe for probe in in_range if all(
                        _distance({"x": probe["target"][0],
                                   "y": probe["target"][1],
                                   "z": probe["target"][2]}, hostile) >= 350
                        for hostile in hostiles)]
                    firing_positions = safe or in_range
                    best = max(firing_positions, key=lambda probe: _route_safety_score(
                                   probe, hostiles, carrying=True) -
                                   max(0, 400 - min((_distance(
                                       {"x": probe["target"][0],
                                        "y": probe["target"][1],
                                        "z": probe["target"][2]}, hostile)
                                       for hostile in hostiles), default=600)) * 0.8 -
                                   abs(_distance({"x": probe["target"][0],
                                                  "y": probe["target"][1],
                                                  "z": probe["target"][2]}, objective) - 450) * 0.2,
                               default=None)
                    escape_target = (best["target"] if best is not None else
                                     memory.get("landing_target"))
                    memory.pop("post_place_route_search", None)
                    if escape_target is None:
                        action, summary = None, "sem retirada alcançável antes de colocar o barril"
                    else:
                        memory["post_place_escape_target"] = escape_target
                        action, summary = paced_interact("place-barrel",
                            "posicionando barril no RADIOEXP")
    elif phase == "retreat":
        if actor.get("crawling"):
            action, summary = stance_action(actor, False,
                "levantando para sair da área e preparar a detonação")
            return {"action": action, "summary": summary,
                    "memory": memory}
        nearest_hostile_distance = min((_distance(actor, hostile) for hostile in hostiles),
                                       default=10000.0)
        barrel_distance = _distance(actor, barrel)
        shots_here = int(memory.get("barrel_shots_here", 0))
        combat_message = str(observation.get("message", "")).strip().upper()
        previous_combat_message = memory.get("barrel_combat_message", "")
        if (combat_message and combat_message != previous_combat_message and
                ("LINE OF FIRE BLOCKED" in combat_message or
                 "TARGET OUT OF RANGE" in combat_message)):
            # A failed shot is useful route feedback. Rotate the firing point
            # immediately instead of spending three more attempts on the same
            # blocked angle or an out-of-range position.
            shots_here = max(shots_here, 3)
            memory["barrel_shots_here"] = shots_here
        memory["barrel_combat_message"] = combat_message
        if barrel_distance > 320 or shots_here >= 3:
            # A long retreat can leave COMANDO outside the normal pistol range
            # (320 map units). Reposition to a reachable firing point beyond
            # the blast radius before trying to detonate the placed barrel. A
            # few shots with no mission-state change usually mean this angle
            # is blocked, so rotate to a different firing point.
            search = memory.get("barrel_shot_route_search")
            if search is None:
                tried = memory.setdefault("barrel_shot_positions", [])
                current = [actor["x"], actor["y"], actor["z"]]
                if shots_here >= 3 and not any(
                        _distance({"x": current[0], "y": current[1], "z": current[2]},
                                  {"x": point[0], "y": point[1], "z": point[2]}) < 80
                        for point in tried):
                    tried.append(current)
                candidates = []
                for radius in (180.0, 220.0, 250.0, 280.0):
                    for direction in range(8):
                        angle = direction * math.pi / 4
                        x = objective["x"] + math.cos(angle) * radius
                        y = objective["y"] + math.sin(angle) * radius * 14 / 9
                        if (0 <= x <= observation["map_size"][0] and
                                0 <= y * 9 / 14 - objective["z"] <= observation["map_size"][1]):
                            target = [x, y, objective["z"]]
                            target_point = {"x": x, "y": y, "z": objective["z"]}
                            if not any(_distance(target_point,
                                    {"x": point[0], "y": point[1], "z": point[2]}) < 100
                                    for point in tried):
                                candidates.append(target)
                if not candidates:
                    memory["barrel_shot_positions"] = []
                    candidates = [[objective["x"] + math.cos(direction * math.pi / 4) * radius,
                                   objective["y"] + math.sin(direction * math.pi / 4) * radius * 14 / 9,
                                   objective["z"]]
                                  for radius in (180.0, 220.0, 250.0, 280.0)
                                  for direction in range(8)]
                search = {"after_sequence": _latest_probe_sequence(observation),
                          "candidates": candidates}
                memory["barrel_shot_route_search"] = search
            probes = observation.get("path_probes", [])
            if not _probe_batch_matches(probes, actor["index"],
                                        search["candidates"],
                                        search.get("after_sequence", -1)):
                action = {"type": "probe_paths", "actor": actor["index"],
                          "targets": search["candidates"]}
                summary = "avaliando aproximação segura para atirar no barril"
            else:
                reachable = [probe for probe in probes if probe.get("reachable")]
                safe_firing_points = [probe for probe in reachable
                    if _distance({"x": probe["target"][0], "y": probe["target"][1],
                                  "z": probe["target"][2]}, barrel) <= 320 and
                    all(_distance({"x": probe["target"][0], "y": probe["target"][1],
                                   "z": probe["target"][2]}, hostile) >= 350
                        for hostile in hostiles)]
                firing_pool = safe_firing_points or reachable
                best = max(firing_pool, key=lambda probe: _route_safety_score(
                    probe, hostiles), default=None)
                memory.pop("barrel_shot_route_search", None)
                if best is None:
                    action, summary = None, "sem rota alcançável ao ponto de tiro do barril"
                else:
                    memory["barrel_shots_here"] = 0
                    action, summary = paced_move(actor, *best["target"],
                        "aproximando para detonar o barril a alcance")
        elif nearest_hostile_distance <= 350 and barrel_distance < 160:
            retreat_target = memory.get("post_place_escape_target") or memory.get("landing_target", [
                memory["barrel_origin"]["x"], memory["barrel_origin"]["y"],
                memory["barrel_origin"]["z"]])
            if is_moving(actor):
                action, summary = None, "afastando personagem do barril"
            else:
                action, summary = paced_move(actor, *retreat_target,
                    "recuando para a margem segura após posicionar o barril")
        else:
            firearms = [weapon for weapon in actor.get("weapons", [])
                        if weapon not in ("CUCHILLO", "JERINGA", "GRANADA") and
                        actor.get("ammo", {}).get(weapon, -1) != 0]
            if not firearms:
                action = None
                summary = "COMANDO sem arma de fogo com munição para barril"
            else:
                weapon = firearms[0]
                if actor.get("current_weapon") != weapon:
                    action = {"type": "select_weapon", "actor": actor["index"], "weapon": weapon}
                    summary = f"selecionando {weapon} para detonar o barril"
                else:
                    last_attack = memory.get("attack_frame", -10000)
                    action = None
                    if frame - last_attack >= 90:
                        action = {"type": "attack", "actor": actor["index"], "target": barrel["index"]}
                        memory["attack_frame"] = frame
                        memory["barrel_shots_here"] = shots_here + 1
                    summary = "detonando barril para RADIOEXP"
    else:
        action = None
        summary = "barril detonado; aguardando objetivo"
    if barrel_carried and hostiles:
        closest = min(hostiles, key=lambda hostile: _distance(actor, hostile))
        summary += (f"; COMANDO hp={actor['health']} guarda={closest['token']} "
                    f"d={_distance(actor, closest):.0f} alerta={int(closest['alerted'])}")
    memory["phase"] = phase
    return {"action": action, "summary": summary, "memory": memory}


