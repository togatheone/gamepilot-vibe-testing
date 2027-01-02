"""Adapter for Commandos builds compiled with GAMEPILOT_BRIDGE_TEST=1.

Set GAMEPILOT_COMMAND_DIR to the emulator's SDMC directory corresponding to
sdmc:/switch/commandos/gamepilot. Example: .../nand/user/save/000... is not
the right folder; use the emulator's configured SDMC root and append the path.
"""

from __future__ import annotations

import os
import math
import time
from pathlib import Path


class CommandosAdapter:
    def __init__(self, directory: str | Path, timeout_seconds: float = 30,
                 max_state_age_seconds: float = 12):
        self.directory = Path(directory)
        self.timeout_seconds = timeout_seconds
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.max_state_age_seconds = max_state_age_seconds
        if self.max_state_age_seconds <= 0:
            raise ValueError("max_state_age_seconds must be positive")
        self.sequence = 0
        self.last_path_probe = None
        self.completed_path_probes = []
        try:
            self.sequence = int((self.directory / "ack.txt").read_text(encoding="ascii").split("|", 1)[0])
        except (FileNotFoundError, ValueError, IndexError):
            pass

    def observe(self) -> dict:
        path = self.directory / "state.txt"
        text = None
        deadline = time.monotonic() + min(self.timeout_seconds, self.max_state_age_seconds + 2.0)
        while time.monotonic() < deadline:
            try:
                state_text = path.read_text(encoding="utf-8")
                age_seconds = time.time() - path.stat().st_mtime
                if age_seconds <= self.max_state_age_seconds:
                    text = state_text
                    break
            except (FileNotFoundError, PermissionError, OSError):
                # The bridge swaps state.txt through a temporary file. On
                # Windows, observe can land in the brief remove/rename gap or
                # the emulator can hold the file while it replaces it.
                pass
            time.sleep(0.05)
        if text is None:
            raise RuntimeError(
                f"No fresh state from Commandos for {self.max_state_age_seconds:g}s: {path}")
        facts: dict = {"actors": [], "objectives": [], "path_probes": []}
        for line in text.splitlines():
            fields = line.split("|")
            kind = fields[0]
            if kind == "camera":
                facts[kind] = [float(x) for x in fields[1:4]]
            elif kind == "viewport":
                facts[kind] = [int(x) for x in fields[1:3]]
            elif kind == "map_size":
                facts[kind] = [int(x) for x in fields[1:3]]
            elif kind == "actor":
                facts["actors"].append({
                    "index": int(fields[1]), "token": fields[2],
                    "x": float(fields[3]), "y": float(fields[4]), "z": float(fields[5]),
                    "health": int(fields[6]), "controllable": fields[7] == "1",
                    "hostile": fields[8] == "1", "dead": fields[9] == "1",
                    "moving": fields[10] == "1", "boarded": fields[11] == "1",
                    "extracted": fields[12] == "1",
                    "vehicle": len(fields) > 13 and fields[13] == "1",
                    "vehicle_type": fields[14] if len(fields) > 14 else "",
                    "explosive_barrel": len(fields) > 15 and fields[15] == "1",
                    "barrel_carried": len(fields) > 16 and fields[16] == "1",
                    "barrel_detonated": len(fields) > 17 and fields[17] == "1",
                    "can_use_vehicles": len(fields) > 18 and fields[18] == "1",
                    "can_carry_barrel": len(fields) > 19 and fields[19] == "1",
                    "can_dive": len(fields) > 20 and fields[20] == "1",
                    "can_climb": len(fields) > 21 and fields[21] == "1",
                    "crawling": len(fields) > 22 and fields[22] == "1",
                    "diving": len(fields) > 23 and fields[23] == "1",
                    "bomb_count": int(fields[24]) if len(fields) > 24 else 0,
                    "attacking": len(fields) > 25 and fields[25] == "1",
                    "alerted": len(fields) > 26 and fields[26] == "1",
                    "attack_target": int(fields[27]) if len(fields) > 27 else -1,
                    "attack_weapon": fields[28] if len(fields) > 28 else "",
                    "boarded_vehicle": int(fields[29]) if len(fields) > 29 else -1,
                    "boarded_seat": int(fields[30]) if len(fields) > 30 else -1,
                    "vehicle_driver": int(fields[31]) if len(fields) > 31 else -1,
                    "vehicle_passenger_count": int(fields[32]) if len(fields) > 32 else 0,
                    "planting_bomb": len(fields) > 33 and fields[33] == "1",
                    "extracting": len(fields) > 34 and fields[34] == "1",
                    "vehicle_angle": float(fields[35]) if len(fields) > 35 else 0.0,
                    "seat0_available": len(fields) > 36 and fields[36] == "1",
                    "seat0_entry": ([float(fields[37]), float(fields[38]), float(fields[39])]
                                    if len(fields) > 39 and fields[36] == "1" else None),
                    "weapons": [], "ammo": {}, "current_weapon": "",
                })
            elif kind == "weapon":
                actor_index = int(fields[1])
                actor = next((item for item in facts["actors"]
                              if item["index"] == actor_index), None)
                if actor is not None:
                    weapon = fields[2]
                    actor["weapons"].append(weapon)
                    actor["ammo"][weapon] = int(fields[3])
                    if fields[4] == "1":
                        actor["current_weapon"] = weapon
            elif kind == "path_result" and len(fields) >= 11:
                probe = {
                    "sequence": int(fields[1]), "actor": int(fields[2]),
                    "reachable": fields[3] == "1", "length": float(fields[4]),
                    "origin": [float(fields[5]), float(fields[6]), float(fields[7])],
                    "target": [float(fields[8]), float(fields[9]), float(fields[10])],
                    "candidate_index": int(fields[11]) if len(fields) > 11 else 0,
                    "route": [],
                }
                facts["path_probes"].append(probe)
                facts["path_probe"] = probe
            elif kind == "path_point" and len(fields) >= 6:
                if len(fields) >= 7:
                    sequence, candidate_index = int(fields[1]), int(fields[2])
                    point = [float(fields[4]), float(fields[5]), float(fields[6])]
                else:
                    sequence, candidate_index = int(fields[1]), 0
                    point = [float(fields[3]), float(fields[4]), float(fields[5])]
                probe = next((item for item in facts["path_probes"]
                              if item["sequence"] == sequence and
                              item["candidate_index"] == candidate_index), None)
                if probe is not None:
                    probe["route"].append(point)
            elif kind == "objective":
                facts["objectives"].append({
                    "token": fields[1], "x": float(fields[2]), "y": float(fields[3]),
                    "z": float(fields[4]), "target_resolved": fields[5] == "1",
                    "explosive_action": fields[6] == "1", "requires_bomb": fields[7] == "1",
                    "eliminate_target": fields[8] == "1", "completed": fields[9] == "1",
                })
            elif len(fields) == 2:
                value = fields[1]
                if kind in ("frame", "selected", "screen", "mission",
                            "title_selection", "mission_selection"):
                    value = int(value) if value else None
                elif kind in ("actors", "objectives"):
                    value = int(value)
                    facts[f"{kind}_count"] = value
                    continue
                elif kind in ("paused", "complete", "failed", "in_game_menu"):
                    value = value == "1"
                facts[kind] = value
        if "screen" in facts:
            facts["screen_name"] = {
                0: "title", 1: "mission_select", 2: "settings", 3: "credits",
                4: "help", 5: "briefing", 6: "mission",
            }.get(facts["screen"], "unknown")
        if self.completed_path_probes:
            cached_sequence = max(probe["sequence"] for probe in self.completed_path_probes)
            state_sequences = [probe.get("sequence", -1) for probe in facts["path_probes"]]
            if not state_sequences or max(state_sequences) <= cached_sequence:
                facts["path_probes"] = list(self.completed_path_probes)
        return facts

    def trace(self, observation: dict) -> dict:
        """Return coarse mission facts for compact policy-run diagnostics."""
        tracked = ("LANCHERO", "CONDUC", "COMANDO", "ARTIFIC", "FRANCOT",
                   "BARRIL1", "BALSA", "CAMION")
        grouped = {}
        for actor in observation.get("actors", []):
            token = actor["token"].upper()
            if token in tracked:
                grouped.setdefault(token, []).append(actor)
        actors = {token: candidates[-1] for token, candidates in grouped.items()}
        # Mission state can expose a dummy BALSA at (0, 0) alongside the live
        # vehicle record. Match policy resolution by choosing the candidate
        # nearest LANCHERO so run traces describe the same boat the pilot uses.
        if len(grouped.get("BALSA", [])) > 1 and "LANCHERO" in actors:
            lanchero = actors["LANCHERO"]
            actors["BALSA"] = min(
                grouped["BALSA"],
                key=lambda boat: math.hypot(
                    boat["x"] - lanchero["x"],
                    (boat["y"] - lanchero["y"]) * 9 / 14 -
                    (boat["z"] - lanchero["z"])))
        objectives = {
            item["token"].upper(): {
                "completed": item["completed"],
                "explosive_action": item["explosive_action"],
                "requires_bomb": item["requires_bomb"],
                "target_resolved": item["target_resolved"],
                "position": [round(item["x"], 1), round(item["y"], 1),
                             round(item["z"], 1)],
            }
            for item in observation.get("objectives", [])
        }
        trace = {
            "screen": observation.get("screen_name"),
            "complete": observation.get("complete", False),
            "failed": observation.get("failed", False),
            "selected_actor": observation.get("selected"),
            "radio_complete": objectives.get("RADIOEXP", {}).get("completed"),
            "objectives": objectives,
            "actors": {},
            "nearby_hostiles": [],
        }
        probes = observation.get("path_probes", [])
        if probes:
            latest_sequence = max(probe.get("sequence", -1) for probe in probes)
            latest = [probe for probe in probes
                      if probe.get("sequence", -1) == latest_sequence]
            reachable_lengths = [float(probe.get("length", 0.0))
                                 for probe in latest if probe.get("reachable")]
            trace["navmesh"] = {
                "sequence": latest_sequence,
                "candidates": len(latest),
                "reachable": len(reachable_lengths),
                "shortest": round(min(reachable_lengths), 1)
                            if reachable_lengths else None,
                "longest": round(max(reachable_lengths), 1)
                           if reachable_lengths else None,
            }
        for token, actor in actors.items():
            trace["actors"][token] = {
                "hp": actor["health"],
                "dead": actor["dead"],
                "extracted": actor["extracted"],
                "boarded": actor["boarded"],
                "boarded_vehicle": actor["boarded_vehicle"],
                "boarded_seat": actor["boarded_seat"],
                "vehicle_driver": actor["vehicle_driver"],
                "vehicle_passenger_count": actor["vehicle_passenger_count"],
                "vehicle_angle": round(actor["vehicle_angle"], 1),
                "seat0_entry": ([round(value, 1) for value in actor["seat0_entry"]]
                                if actor["seat0_entry"] is not None else None),
                "carrying": actor["barrel_carried"],
                "planting_bomb": actor["planting_bomb"],
                "extracting": actor["extracting"],
                "moving": actor["moving"],
                "crawling": actor["crawling"],
                "position": [round(actor["x"], 1), round(actor["y"], 1),
                             round(actor["z"], 1)],
                "cell": [round(actor["x"] / 250), round(actor["y"] / 250)],
            }
        truck = actors.get("CAMION")
        driver = actors.get("CONDUC")
        if truck is not None and driver is not None and truck["seat0_entry"] is not None:
            trace["truck_driver_entry_distance"] = round(math.hypot(
                driver["x"] - truck["seat0_entry"][0],
                (driver["y"] - truck["seat0_entry"][1]) * 9 / 14 -
                (driver["z"] - truck["seat0_entry"][2])), 1)
        barrel = actors.get("BARRIL1")
        commando = actors.get("COMANDO")
        if barrel is not None:
            trace["barrel_detonated"] = barrel["barrel_detonated"]
            trace["barrel_health"] = barrel["health"]
        message = str(observation.get("message", "")).strip()
        if message:
            trace["message"] = message[:96]
        commando_at_barrel = (barrel is not None and commando is not None and
                              math.hypot(commando["x"] - barrel["x"],
                                         (commando["y"] - barrel["y"]) * 9 / 14 -
                                         (commando["z"] - barrel["z"])) <= 900)
        focus_token = ("COMANDO" if barrel is not None and
                       (barrel["barrel_carried"] or commando_at_barrel)
                       else "CONDUC")
        focus = actors.get(focus_token)
        trace["threat_focus"] = focus_token
        if focus is not None:
            nearby = []
            for actor in observation.get("actors", []):
                if not actor.get("hostile") or actor.get("dead"):
                    continue
                distance = math.hypot(actor["x"] - focus["x"],
                                      actor["y"] - focus["y"])
                if distance <= 850:
                    nearby.append({
                        "token": actor["token"],
                        "index": actor["index"],
                        "cell": [round(actor["x"] / 250),
                                 round(actor["y"] / 250)],
                        "distance": round(distance),
                        "hp": actor["health"],
                        "moving": actor["moving"],
                        "attacking": actor["attacking"],
                        "alerted": actor["alerted"],
                        "attack_target": actor["attack_target"],
                        "attack_weapon": actor["attack_weapon"],
                    })
            trace["nearby_hostiles"] = sorted(
                nearby, key=lambda actor: actor["distance"])[:5]
        return trace

    def act(self, action: dict):
        kind = action.get("type")
        if kind == "interact":
            return self.act({"type": "key", "key": "x"})
        if kind == "select_weapon":
            observation = self.observe()
            actor_ref = action.get("actor", observation.get("selected"))
            actor = next((item for item in observation["actors"]
                          if item["index"] == actor_ref or item["token"] == actor_ref), None)
            weapon = str(action.get("weapon", ""))
            if actor is None or not actor["controllable"]:
                raise ValueError(f"No controllable actor matches {actor_ref!r}")
            if weapon not in actor["weapons"]:
                raise ValueError(f"{actor['token']} does not carry {weapon!r}")
            if observation.get("selected") != actor["index"]:
                self.act({"type": "select_actor", "actor": actor["index"]})
            for _ in range(len(actor["weapons"])):
                observation = self.observe()
                current = next(item for item in observation["actors"]
                               if item["index"] == actor["index"])
                if current["current_weapon"] == weapon:
                    return {"status": "selected", "actor": actor["token"], "weapon": weapon}
                self.act({"type": "key", "key": "tab"})
                deadline = time.monotonic() + self.timeout_seconds
                while time.monotonic() < deadline:
                    observation = self.observe()
                    current = next(item for item in observation["actors"]
                                   if item["index"] == actor["index"])
                    if current["current_weapon"] == weapon:
                        return {"status": "selected", "actor": actor["token"], "weapon": weapon}
                    time.sleep(0.05)
            raise TimeoutError(f"Could not select {weapon} for {actor['token']}")
        if kind == "select_actor":
            observation = self.observe()
            actor_ref = action.get("actor")
            actor = next((item for item in observation["actors"]
                          if item["index"] == actor_ref or item["token"] == actor_ref), None)
            if actor is not None and actor["dead"]:
                return {"status": "ignored", "reason": "actor_dead",
                        "actor": actor["token"]}
            if actor is None or not actor["controllable"]:
                raise ValueError(f"No controllable actor matches {actor_ref!r}")
            if observation.get("selected") == actor["index"]:
                return {"status": "already_selected", "actor": actor["token"]}
            slot = sum(1 for item in observation["actors"]
                       if item["controllable"] and item["index"] < actor["index"])
            if slot > 8:
                raise ValueError("Keyboard actor selection supports the first nine commandos")
            return self.act({"type": "key", "key": str(slot + 1)})
        if kind in ("probe_path", "probe_paths"):
            observation = self.observe()
            actor_ref = action.get("actor", observation.get("selected"))
            actor = next((item for item in observation["actors"]
                          if item["index"] == actor_ref or item["token"] == actor_ref), None)
            if actor is None or not actor["controllable"]:
                raise ValueError(f"No controllable actor matches {actor_ref!r}")
            if kind == "probe_path":
                targets = [[action["x"], action["y"], action.get("z", 0)]]
            else:
                targets = action.get("targets")
                if not isinstance(targets, list) or not 1 <= len(targets) <= 32:
                    raise ValueError("probe_paths requires 1 to 32 target coordinate triples")
            normalized_targets = []
            for target in targets:
                if not isinstance(target, (list, tuple)) or len(target) != 3:
                    raise ValueError("Each path target must be an [x, y, z] triple")
                point = [float(value) for value in target]
                if not all(map(math.isfinite, point)):
                    raise ValueError("Path target coordinates must be finite")
                normalized_targets.append(point)
            command_kind = "path" if kind == "probe_path" else "paths"
            command = f"{self.sequence + 1} {command_kind} {actor['index']}"
            if command_kind == "paths":
                command += f" {len(normalized_targets)}"
            command += " " + " ".join(
                f"{x:.3f} {y:.3f} {z:.3f}" for x, y, z in normalized_targets) + "\n"
            self.sequence += 1
            command_path = self.directory / "command.txt"
            temp = self.directory / "command.txt.tmp"
            temp.write_text(command, encoding="ascii")
            os.replace(temp, command_path)
            deadline = time.monotonic() + self.timeout_seconds
            ack_path = self.directory / "ack.txt"
            while time.monotonic() < deadline:
                try:
                    fields = ack_path.read_text(encoding="ascii").strip().split("|")
                    if int(fields[0]) == self.sequence and fields[1] == "queued":
                        break
                except (FileNotFoundError, PermissionError, ValueError, IndexError):
                    pass
                time.sleep(0.02)
            else:
                raise TimeoutError(f"Path query {self.sequence} was not acknowledged by Commandos")
            deadline = time.monotonic() + self.timeout_seconds
            while time.monotonic() < deadline:
                probes = [probe for probe in self.observe().get("path_probes", [])
                          if probe.get("sequence") == self.sequence]
                if len(probes) == len(normalized_targets):
                    self.completed_path_probes = probes
                    return {"status": "complete", "sequence": self.sequence,
                            "probes": probes}
                time.sleep(0.02)
            raise TimeoutError(f"Commandos did not publish path query {self.sequence}")
        if kind in ("move_to", "attack"):
            observation = self.observe()
            actor_ref = action.get("actor", observation.get("selected"))
            actor = next((item for item in observation["actors"]
                          if item["index"] == actor_ref or item["token"] == actor_ref), None)
            if actor is not None and actor["dead"]:
                return {"status": "ignored", "reason": "actor_dead",
                        "actor": actor["token"]}
            if actor is None or not actor["controllable"]:
                raise ValueError(f"No controllable actor matches {actor_ref!r}")
            if observation.get("selected") != actor["index"]:
                self.act({"type": "select_actor", "actor": actor["index"]})
                deadline = time.monotonic() + self.timeout_seconds
                while time.monotonic() < deadline:
                    observation = self.observe()
                    if observation.get("selected") == actor["index"]:
                        break
                    time.sleep(0.05)
                else:
                    raise TimeoutError(f"Commandos did not select {actor['token']}")
            if kind == "attack":
                target_ref = action.get("target")
                target = next((item for item in observation["actors"]
                               if item["index"] == target_ref or item["token"] == target_ref), None)
                if target is None or target["dead"] or not (target["hostile"] or
                                                               target["explosive_barrel"]):
                    raise ValueError(f"No living hostile or explosive barrel matches {target_ref!r}")
                x, y, z = target["x"], target["y"], target["z"]
                input_type = "right_click"
            else:
                x, y = float(action["x"]), float(action["y"])
                z = float(action.get("z", 0))
                input_type = "fast_click" if action.get("fast", False) else "click"
            viewport_w, viewport_h = observation["viewport"]
            camera_x, camera_y, zoom = observation["camera"]
            map_y = y * 9 / 14 - z
            screen_x = viewport_w / 2 + (x - camera_x) * zoom
            screen_y = viewport_h / 2 + (map_y - camera_y) * zoom
            if not (0 <= screen_x < viewport_w and 0 <= screen_y < viewport_h):
                map_w, map_h = observation.get("map_size", (0, 0))
                if map_w <= 0 or map_h <= 0 or not (0 <= x <= map_w and 0 <= map_y <= map_h):
                    raise ValueError("World target is outside the map or map size is unavailable")
                panel_x = max(8, viewport_w - 208)
                panel_y = max(8, viewport_h // 5 if viewport_h <= 800 else viewport_h - 205)
                scale = min(188 / map_w, 138 / map_h)
                mini_w = max(1, round(map_w * scale))
                mini_h = max(1, round(map_h * scale))
                mini_x = panel_x + (200 - mini_w) / 2 + x * mini_w / map_w
                mini_y = panel_y + (150 - mini_h) / 2 + map_y * mini_h / map_h
                self.act({"type": "click", "x": mini_x / viewport_w,
                          "y": mini_y / viewport_h})
                deadline = time.monotonic() + self.timeout_seconds
                while time.monotonic() < deadline:
                    observation = self.observe()
                    live_actor = next((item for item in observation["actors"]
                                       if item["index"] == actor["index"]), None)
                    if observation.get("failed") or live_actor is None or live_actor["dead"]:
                        return {"status": "ignored", "reason": "mission_or_actor_ended",
                                "actor": actor["token"]}
                    camera_x, camera_y, zoom = observation["camera"]
                    half_w = viewport_w * 0.5 / zoom
                    half_h = viewport_h * 0.5 / zoom
                    target_screen_x = viewport_w * 0.5 + (x - camera_x) * zoom
                    target_screen_y = viewport_h * 0.5 + (map_y - camera_y) * zoom
                    # Minimap recentering can stop short of the ideal camera
                    # center at map edges. Accept the result once the target is
                    # actually clickable in the viewport.
                    if (0 <= target_screen_x < viewport_w and
                            0 <= target_screen_y < viewport_h):
                        break
                    time.sleep(0.05)
                else:
                    raise TimeoutError("Commandos did not center the map on the target")
                viewport_w, viewport_h = observation["viewport"]
                screen_x = viewport_w / 2 + (x - camera_x) * zoom
                screen_y = viewport_h / 2 + (map_y - camera_y) * zoom
                if not (0 <= screen_x < viewport_w and 0 <= screen_y < viewport_h):
                    raise ValueError("World target is still outside the current camera view")
            return self.act({"type": input_type, "x": screen_x / viewport_w,
                             "y": screen_y / viewport_h})
        if kind == "key":
            key = str(action["key"]).lower()
            if not key.replace("_", "").isalnum():
                raise ValueError("Key must be an SDL key name")
            command = f"{self.sequence + 1} key {key}\n"
        elif kind in ("click", "fast_click", "right_click"):
            x, y = float(action["x"]), float(action["y"])
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError("Click x and y must be normalized to 0..1")
            button = " right" if kind == "right_click" else ""
            command = f"{self.sequence + 1} {kind} {x:.5f} {y:.5f}{button}\n"
        else:
            raise ValueError(f"Unsupported Commandos action: {kind}")
        self.sequence += 1
        command_path = self.directory / "command.txt"
        temp = self.directory / "command.txt.tmp"
        temp.write_text(command, encoding="ascii")
        os.replace(temp, command_path)
        deadline = time.monotonic() + self.timeout_seconds
        ack_path = self.directory / "ack.txt"
        while time.monotonic() < deadline:
            try:
                fields = ack_path.read_text(encoding="ascii").strip().split("|")
                if int(fields[0]) == self.sequence:
                    if fields[1] != "queued":
                        raise RuntimeError(f"Command rejected: {command.strip()}")
                    return {"sequence": self.sequence, "status": fields[1]}
            except (FileNotFoundError, PermissionError, ValueError, IndexError):
                pass
            time.sleep(0.02)
        raise TimeoutError(f"Command {self.sequence} was not acknowledged by Commandos")


def create_adapter():
    directory = os.environ.get("GAMEPILOT_COMMAND_DIR")
    if not directory:
        raise RuntimeError("Set GAMEPILOT_COMMAND_DIR to the emulator SDMC bridge folder")
    return CommandosAdapter(
        directory,
        timeout_seconds=float(os.environ.get("GAMEPILOT_COMMAND_TIMEOUT_S", "30")),
        max_state_age_seconds=float(os.environ.get("GAMEPILOT_COMMAND_STATE_STALE_S", "12")),
    )


def decide(observation, memory):
    """Safe starter policy: detect outcome and otherwise wait without guessing UI."""
    if observation.get("complete"):
        return {"done": "success", "summary": "mission complete", "memory": memory}
    if observation.get("failed"):
        return {"done": "failure", "summary": "mission failed", "memory": memory}
    return {"action": None, "summary": f"screen {observation.get('screen')} mission {observation.get('mission')}", "memory": memory}

