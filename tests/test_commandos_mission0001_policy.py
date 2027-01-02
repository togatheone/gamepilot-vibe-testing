from __future__ import annotations

import importlib.util
import time
import unittest
from pathlib import Path


POLICY_PATH = Path(__file__).resolve().parents[1] / "examples" / "commandos-mission0001-policy.py"
SPEC = importlib.util.spec_from_file_location("commandos_mission0001_policy_test", POLICY_PATH)
assert SPEC is not None and SPEC.loader is not None
POLICY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(POLICY)


def actor(index: int, token: str, x: float, y: float, *, boarded: bool = False,
          boarded_vehicle: int = -1, driver: int = -1, moving: bool = False,
          planting_bomb: bool = False, extracted: bool = False) -> dict:
    return {
        "index": index, "token": token, "x": x, "y": y, "z": 0.0,
        "health": 100, "dead": False, "extracted": extracted,
        "moving": moving, "crawling": False,
        "boarded": boarded, "boarded_vehicle": boarded_vehicle,
        "vehicle_driver": driver, "planting_bomb": planting_bomb,
        "vehicle": token in {"BALSA", "CAMION"},
        "controllable": token not in {"BALSA", "CAMION"},
    }


def resolve_probe(state: dict, action: dict, sequence: int | None = None) -> None:
    if sequence is None:
        sequence = 1 + max((probe.get("sequence", 0)
                            for probe in state.get("path_probes", [])), default=0)
    source = next(item for item in state["actors"]
                  if item["index"] == action["actor"])
    origin = [source["x"], source["y"], source.get("z", 0.0)]
    state["path_probes"] = [
        {"sequence": sequence, "actor": action["actor"],
         "candidate_index": index, "reachable": True, "length": 120.0 + index,
         "origin": origin, "target": target, "route": [origin, target]}
        for index, target in enumerate(action["targets"])
    ]


def observation(*, selected: int = 1, mission: int = 1, screen: int = 6,
                complete: bool = False, actors: list[dict] | None = None) -> dict:
    if actors is None:
        actors = [
            actor(0, "COMANDO", 248.0, 2140.0),
            actor(1, "LANCHERO", 248.321, 2141.08, boarded=True, boarded_vehicle=10),
            actor(2, "ARTIFIC", 284.073, 2183.84),
            actor(3, "CONDUC", 266.499, 2164.68),
            actor(4, "FRANCOT", 260.0, 2150.0),
            actor(10, "BALSA", 248.321, 2141.08, driver=1),
            actor(11, "CAMION", 2050.0, 1950.0),
        ]
    return {
        "mission": mission, "screen": screen, "complete": complete,
        "failed": False, "paused": False, "in_game_menu": False,
        "selected": selected, "title_selection": 0,
        "map_size": [1828, 1490], "actors": actors,
        "objectives": [{"token": "DEPOSITO", "x": 1230.0, "y": 1184.0,
                        "z": 0.0, "completed": False}],
    }


class Mission0001PolicyTests(unittest.TestCase):
    def test_ferry_uses_fast_vehicle_order_for_camion_rendezvous(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(boarded=True, boarded_vehicle=10)
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=10)
        state = observation(selected=1, actors=actors)

        result = POLICY.decide(state, {})

        self.assertEqual(result["summary"], "BALSA crossing to the CAMION rendezvous")
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertTrue(result["action"]["fast"])

    def test_resume_at_truck_warmup_waypoint_does_not_wait_for_zero_distance_move(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(
            x=POLICY.TRUCK_SAFE_ROUTE_POINT[0],
            y=POLICY.TRUCK_SAFE_ROUTE_POINT[1],
            boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(
            x=POLICY.TRUCK_SAFE_ROUTE_POINT[0],
            y=POLICY.TRUCK_SAFE_ROUTE_POINT[1],
            vehicle_driver=3, moving=False)
        by_token["LANCHERO"].update(boarded=True, boarded_vehicle=10)
        by_token["BALSA"].update(x=POLICY.SOUTH_BANK[0],
                                 y=POLICY.SOUTH_BANK[1], vehicle_driver=1)
        state = observation(selected=3, actors=actors)

        first = POLICY.decide(state, {})
        self.assertEqual(first["summary"], "confirming CONDUC is seated in CAMION")
        result = POLICY.decide(state, first["memory"])

        self.assertEqual(result["summary"], "ARTIFIC boarding BALSA")
        self.assertTrue(result["memory"]["truck_drive_route_ready"])
        self.assertEqual(result["action"], {"type": "select_actor", "actor": 2})

    def test_evasion_recognizes_live_hp_field_when_actor_is_critically_wounded(self) -> None:
        wounded = {"index": 3, "x": 1000.0, "y": 1000.0, "z": 0.0, "hp": 40}
        hostile = {"index": 90, "token": "GUARD", "x": 1400.0,
                   "y": 1000.0, "z": 0.0, "hostile": True,
                   "dead": False, "attacking": True, "attack_target": 3}
        state = observation(selected=3)
        state["actors"].append(hostile)

        target = POLICY._evasion_center(wounded, state)

        self.assertIsNotNone(target)
        self.assertGreater(
            POLICY._distance({"x": target[0], "y": target[1], "z": target[2]}, hostile),
            POLICY._distance(wounded, hostile))

    def test_critical_conduc_evasion_is_available_during_truck_capture(self) -> None:
        actors = observation(selected=3)["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1191.2, y=1240.0, health=70)
        by_token["CAMION"].update(x=1370.6, y=1397.1)
        actors.append({"index": 90, "token": "BAP1_DEPOSITO", "x": 1280.0,
                       "y": 1240.0, "z": 0.0, "health": 100,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3})
        memory = {"conduc_ferried": True}
        state = observation(selected=3, actors=actors)

        result = POLICY.decide(state, memory)

        self.assertEqual(result["summary"], "CONDUC evading active hostile fire")
        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertTrue(memory["conduc_critical_evasion_used"])
        by_token["CONDUC"].update(health=50, moving=False)
        resolve_probe(state, result["action"])
        result = POLICY.decide(state, memory)
        self.assertEqual(result["summary"], "CONDUC evading active hostile fire")
        self.assertIn(result["action"]["type"], {"probe_paths", "move_to"})
        self.assertLessEqual(memory.get("conduc_critical_evasion_count", 0), 1)

    def test_crawl_toggle_uses_longer_retry_window_than_regular_keys(self) -> None:
        state = observation(selected=3)
        conduc = next(item for item in state["actors"]
                      if item["token"] == "CONDUC")
        memory = {"last_key_context": "conduc-crawl-clear-balsa",
                  "last_key_time": time.monotonic() - 3.0}

        action = POLICY._key(state, conduc, "c",
                             "conduc-crawl-clear-balsa", memory)

        self.assertIsNone(action)

    def test_vehicle_toggle_waits_for_stale_boarding_telemetry(self) -> None:
        state = observation(selected=3)
        conduc = next(item for item in state["actors"]
                      if item["token"] == "CONDUC")
        memory = {"last_key_context": "clear-balsa-disembark",
                  "last_key_time": time.monotonic()}

        action = POLICY._key(state, conduc, "x",
                             "clear-balsa-disembark", memory)

        self.assertIsNone(action)

    def test_restarts_once_after_required_actor_loss(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"]["dead"] = True
        memory: dict = {"conduc_ferried": True,
                        "balsa_return_started": True,
                        "move_order": {"tag": "stale-before-restart"}}

        first = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertEqual(first["action"], {"type": "key", "key": "Escape"})
        self.assertEqual(memory["restart_attempts"], 1)
        self.assertTrue(memory["restart_pending"])

        in_game_menu = observation(screen=0, selected=3, actors=actors)
        in_game_menu.update(in_game_menu=True, title_selection=1)
        second = POLICY.decide(in_game_menu, memory)
        self.assertEqual(second["action"], {"type": "key", "key": "Up"})

        title = observation(screen=0, selected=3, actors=actors)
        title.update(in_game_menu=True, title_selection=0)
        third = POLICY.decide(title, memory)
        self.assertEqual(third["action"], {"type": "key", "key": "Return"})

        mission_select = observation(screen=1, selected=3, actors=actors)
        mission_select.update(title_selection=0, mission_selection=0)
        fourth = POLICY.decide(mission_select, memory)
        self.assertEqual(fourth["action"], {"type": "key", "key": "Down"})
        mission_select["mission_selection"] = 1
        fifth = POLICY.decide(mission_select, memory)
        self.assertEqual(fifth["action"], {"type": "key", "key": "Return"})

        briefing = observation(screen=5, selected=3, actors=actors)
        sixth = POLICY.decide(briefing, memory)
        self.assertEqual(sixth["action"], {"type": "key", "key": "Return"})

        by_token["CONDUC"]["dead"] = False
        restarted = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertFalse(restarted.get("done"))
        self.assertNotIn("restart_pending", memory)
        self.assertNotIn("conduc_ferried", memory)
        self.assertNotIn("move_order", memory)
        self.assertEqual(memory["restart_attempts"], 1)

    def test_clamps_route_probe_candidates_to_map_bounds(self) -> None:
        candidates = POLICY._stand_candidates(
            (1760.0, 1720.0, 0.0), 240.0, {"width": 1828, "height": 1490})

        self.assertEqual(len(candidates), 9)
        for x, y, z in candidates:
            self.assertGreaterEqual(x, 0.0)
            self.assertLessEqual(x, 1828.0)
            map_y = y * 9.0 / 14.0 - z
            self.assertGreaterEqual(map_y, 0.0)
            self.assertLessEqual(map_y, 1490.0)

    def test_chases_live_seat_when_camion_stays_stationary_at_another_position(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1474.0, y=1449.0, crawling=True)
        by_token["CAMION"].update(x=754.0, y=692.0,
                                  seat0_entry=[708.0, 688.0, 0.0])
        memory = {"conduc_ferried": True,
                  "camion_stationary_since": time.monotonic() - 4.0}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual(result["action"]["targets"][0], [708.0, 688.0, 0.0])

    def test_uses_camion_position_when_driver_seat_telemetry_is_missing(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1474.0, y=1449.0, crawling=True)
        by_token["CAMION"].update(x=754.0, y=692.0)
        by_token["CAMION"].pop("seat0_entry", None)
        memory = {"conduc_ferried": True, "conduc_clear_of_balsa": True,
                  "balsa_return_started": True,
                  "truck_intercept_active": True,
                  "camion_stationary_since": time.monotonic() - 4.0}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual(result["action"]["targets"][0], [754.0, 692.0, 0.0])

    def test_route_probe_does_not_choose_a_reachable_noop_when_progress_exists(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1760.0, y=1960.0, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1760.0, y=1960.0, driver=1)
        state = observation(selected=1, actors=actors)
        center = (1760.0, 1720.0, 0.0)
        memory: dict = {}

        first = POLICY._safe_move(state, by_token["LANCHERO"], center,
                                  "boat-to-intercept", memory, radius=240.0)
        self.assertEqual(first["type"], "probe_paths")
        resolve_probe(state, first)
        state["path_probes"][3]["length"] = 0.0

        result = POLICY._safe_move(state, by_token["LANCHERO"], center,
                                   "boat-to-intercept", memory, radius=240.0)

        self.assertEqual(result["type"], "move_to")
        target = (result["x"], result["y"], result["z"])
        self.assertLess(POLICY._distance({"x": target[0], "y": target[1],
                                         "z": target[2]}, center),
                        POLICY._distance(by_token["LANCHERO"], center))

    def test_reprobes_when_moving_actor_is_stuck(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["ARTIFIC"].update(x=500.0, y=500.0, moving=True)
        state = observation(selected=2, actors=actors)
        memory = {"safe_move_motion": {
            "tag": "artific-to-camion", "position": [500.0, 500.0, 0.0],
            "at": time.monotonic() - 4.0}}

        result = POLICY._safe_move(state, by_token["ARTIFIC"],
                                   (1400.0, 1212.0, 0.0),
                                   "artific-to-camion", memory, radius=70.0)

        self.assertEqual(result["type"], "probe_paths")
        self.assertEqual(result["actor"], 2)

    def test_conduc_defends_against_a_hostile_attacking_him(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(weapons=["PISTOLA", "CUCHILLO"],
                                  ammo={"PISTOLA": -1, "CUCHILLO": -1},
                                  current_weapon="PISTOLA")
        actors.append({"index": 90, "token": "BAP1_DEPOSITO", "x": 300.0,
                       "y": 2200.0, "z": 0.0, "hostile": True, "dead": False,
                       "attacking": True, "attack_target": 3})

        result = POLICY.decide(observation(selected=3, actors=actors), {})

        self.assertEqual(result["action"],
                         {"type": "attack", "actor": 3, "target": 90})
        self.assertIn("defending", result["summary"])

    def test_uses_available_machine_gun_against_direct_attacker(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        conduc = by_token["CONDUC"]
        conduc.update(weapons=["PISTOLA", "METRALLETA"],
                      ammo={"PISTOLA": -1, "METRALLETA": 100},
                      current_weapon="PISTOLA")
        attacker = actor(90, "CLOSE_ATTACKER", 360.0, 2160.0)
        attacker.update(hostile=True, attacking=True, attack_target=3,
                        attack_weapon="METRALLETA")
        actors.append(attacker)
        state = observation(selected=3, actors=actors)
        memory: dict = {}

        first = POLICY._defensive_attack(state, conduc, memory)
        self.assertEqual(first, {"type": "select_weapon", "actor": 3,
                                 "weapon": "METRALLETA"})
        conduc["current_weapon"] = "METRALLETA"
        second = POLICY._defensive_attack(state, conduc, memory)
        self.assertEqual(second, {"type": "attack", "actor": 3, "target": 90})

    def test_conduc_keeps_fire_on_the_same_attacker_until_it_stops_threatening(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(weapons=["PISTOLA"], ammo={"PISTOLA": -1},
                                  current_weapon="PISTOLA")
        actors.extend([
            {"index": 90, "token": "FIRST", "x": 700.0, "y": 700.0,
             "z": 0.0, "hostile": True, "dead": False, "attacking": True,
             "attack_target": 3},
            {"index": 91, "token": "SECOND", "x": 260.0, "y": 2150.0,
             "z": 0.0, "hostile": True, "dead": False, "attacking": True,
             "attack_target": 3},
        ])
        memory = {"defensive_attack": {"target": 90,
                                        "at": time.monotonic() - 1.0}}

        state = observation(selected=3, actors=actors)
        action = POLICY._defensive_attack(state, by_token["CONDUC"], memory)

        self.assertEqual(action, {"type": "attack", "actor": 3, "target": 90})

    def test_conduc_prioritizes_active_machine_gunner_over_nearby_pistol(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(weapons=["PISTOLA"], ammo={"PISTOLA": -1},
                                  current_weapon="PISTOLA")
        actors.extend([
            {"index": 90, "token": "PISTOL", "x": 1500.0, "y": 1400.0,
             "z": 0.0, "health": 100, "hostile": True, "dead": False,
             "attacking": False, "attack_target": 3,
             "attack_weapon": "PISTOLA"},
            {"index": 91, "token": "MACHINE_GUNNER", "x": 1750.0,
             "y": 1400.0, "z": 0.0, "health": 40, "hostile": True,
             "dead": False, "attacking": True, "attack_target": 3,
             "attack_weapon": "METRALLETA"},
        ])

        action = POLICY._defensive_attack(
            observation(selected=3, actors=actors), by_token["CONDUC"], {})

        self.assertEqual(action, {"type": "attack", "actor": 3, "target": 91})

    def test_conduc_attacks_an_imminent_hostile_before_first_shot(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(weapons=["PISTOLA"], ammo={"PISTOLA": -1},
                                  current_weapon="PISTOLA")
        actors.append({"index": 90, "token": "CLOSE_GUARD", "x": 350.0,
                       "y": 2160.0, "z": 0.0, "health": 100,
                       "hostile": True, "dead": False, "attacking": False,
                       "attack_target": -1, "attack_weapon": "PISTOLA"})

        action = POLICY._defensive_attack(
            observation(selected=3, actors=actors), by_token["CONDUC"], {})

        self.assertEqual(action, {"type": "attack", "actor": 3, "target": 90})

    def test_distant_active_fire_produces_an_evasion_point_away_from_attackers(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1200.0)
        actors.append({"index": 90, "token": "MACHINE_GUNNER", "x": 1700.0,
                       "y": 1200.0, "z": 0.0, "health": 40,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})

        target = POLICY._evasion_center(
            by_token["CONDUC"], observation(actors=actors))

        self.assertIsNotNone(target)
        self.assertLess(target[0], by_token["CONDUC"]["x"])
        self.assertGreaterEqual(target[0], 0.0)
        self.assertLessEqual(target[0], 1828.0)

    def test_distant_active_fire_issues_evasion_move_without_waiting_for_navmesh_probe(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1200.0)
        actors.append({"index": 90, "token": "MACHINE_GUNNER", "x": 1700.0,
                       "y": 1200.0, "z": 0.0, "health": 40,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})

        result = POLICY.decide(observation(selected=3, actors=actors), {})

        self.assertEqual(result["action"]["type"], "move_to")
        self.assertLess(result["action"]["x"], by_token["CONDUC"]["x"])
        self.assertIn("evading", result["summary"])

    def test_critical_health_evades_a_close_attacker_instead_of_returning_fire(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1200.0, health=40,
                                  weapons=["PISTOLA"], ammo={"PISTOLA": -1},
                                  current_weapon="PISTOLA")
        actors.append({"index": 90, "token": "CLOSE_MG", "x": 1300.0,
                       "y": 1200.0, "z": 0.0, "health": 40,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})

        result = POLICY.decide(observation(selected=3, actors=actors), {})

        self.assertEqual(result["action"]["type"], "move_to")
        self.assertLess(result["action"]["x"], by_token["CONDUC"]["x"])
        self.assertIn("evading", result["summary"])




    def test_distant_fire_does_not_interrupt_camion_intercept_after_ferry(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1300.0, crawling=True)
        by_token["CONDUC"].update(weapons=["PISTOLA"], ammo={"PISTOLA": -1},
                                  current_weapon="PISTOLA")
        by_token["CAMION"].update(x=1700.0, y=1400.0, moving=True)
        actors.append({"index": 90, "token": "MACHINE_GUNNER", "x": 1450.0,
                       "y": 1300.0, "z": 0.0, "health": 100,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})
        memory = {"conduc_ferried": True, "conduc_clear_of_balsa": True,
                  "balsa_return_started": True}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertIn("safely", result["summary"])

    def test_starts_live_camion_intercept_from_extended_radius(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1300.0, crawling=True)
        by_token["CAMION"].update(x=1600.0, y=1300.0, moving=True)
        memory = {"conduc_ferried": True, "conduc_clear_of_balsa": True,
                  "balsa_return_started": True}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertTrue(memory["truck_intercept_active"])
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)

    def test_conduc_capture_does_not_wait_for_lanchero_to_reboard_after_ferry(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1400.0, y=1400.0, boarded=False,
                                    boarded_vehicle=-1)
        by_token["BALSA"].update(x=1154.0, y=1127.8, driver=-1)
        by_token["CONDUC"].update(x=1300.0, y=1320.0, crawling=True)
        by_token["CAMION"].update(x=1300.0, y=1320.0,
                                  seat0_entry=[1300.0, 1320.0, 0.0],
                                  moving=False)
        memory = {"conduc_ferried": True, "conduc_clear_of_balsa": True,
                  "balsa_return_started": True}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertEqual(result["summary"], "CONDUC boarding CAMION")

    def test_reboards_camion_instead_of_evading_after_driver_is_displaced(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1220.0, health=40)
        by_token["CAMION"].update(x=1243.0, y=1216.0, health=70)
        actors.append({"index": 90, "token": "MACHINE_GUNNER", "x": 1500.0,
                       "y": 1220.0, "z": 0.0, "health": 40,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})
        memory = {"conduc_ferried": True, "conduc_captured_camion": True,
                  "truck_drive_route_started": True,
                  "truck_drive_route_order_sent": True}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("reboarding CAMION", result["summary"])

    def test_starts_mission_0001_from_title_with_retryable_menu_input(self) -> None:
        memory: dict = {}
        result = POLICY.decide(observation(mission=0, screen=0), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Return"})
        result = POLICY.decide(observation(mission=0, screen=1), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Down"})
        result = POLICY.decide(observation(mission=0, screen=1), memory)
        self.assertIsNone(result["action"])

    def test_switches_to_live_truck_intercept_before_static_route_finishes(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1378.7, y=1401.8, moving=True,
                                  crawling=True)
        by_token["CAMION"].update(x=1474.0, y=1449.0)
        state = observation(selected=3, actors=actors)
        memory = {"conduc_ferried": True, "balsa_return_started": True}

        result = POLICY.decide(state, memory)

        self.assertEqual(result["action"], {"type": "move_to", "actor": 3,
                                             "x": 1474.0, "y": 1449.0, "z": 0.0})
        self.assertTrue(memory["conduc_approach_done"])
        self.assertTrue(memory["truck_intercept_active"])
        self.assertIn("driver seat", result["summary"])

    def test_selects_mission_0001_from_mission_selection(self) -> None:
        result = POLICY.decide(observation(mission=0, screen=1), {})
        self.assertEqual(result["action"], {"type": "key", "key": "Down"})
        self.assertIsNone(result.get("done"))

    def test_leaves_wrong_mission_briefing_before_starting(self) -> None:
        memory: dict = {}
        result = POLICY.decide(observation(mission=0, screen=5), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Escape"})
        self.assertIn("returning to mission selection", result["summary"])
        result = POLICY.decide(observation(mission=0, screen=1), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Down"})

    def test_resolves_duplicate_balsa_to_vehicle_near_lanchero(self) -> None:
        state = observation()
        state["actors"][-2]["vehicle"] = True
        state["actors"].append(actor(27, "BALSA", 0.0, 0.0, driver=1))
        state["actors"][-1]["vehicle"] = True
        result = POLICY._actors(state)
        self.assertEqual(result["BALSA"]["index"], 10)

    def test_moves_ferry_to_native_validated_truck_rendezvous(self) -> None:
        actors = observation()["actors"]
        next(item for item in actors if item["token"] == "CONDUC").update(
            boarded=True, boarded_vehicle=10)
        state = observation(actors=actors)
        result = POLICY.decide(state, {})
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 1)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.INTERCEPT[:2])

    def test_selection_is_followed_by_the_move_order(self) -> None:
        memory: dict = {}
        actors = observation()["actors"]
        next(item for item in actors if item["token"] == "CONDUC").update(
            boarded=True, boarded_vehicle=10)
        first = POLICY.decide(observation(selected=0, actors=actors), memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 1})
        state = observation(selected=1, actors=actors)
        second = POLICY.decide(state, memory)
        self.assertEqual(second["action"]["type"], "move_to")
        self.assertEqual(second["action"]["actor"], 1)

    def test_boards_truck_when_conduc_reaches_intercept(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1155.0, y=1152.0)
        by_token["BALSA"].update(x=1155.0, y=1152.0)
        by_token["CONDUC"].update(x=1200.0, y=1170.0)
        by_token["CAMION"].update(x=1238.0, y=1212.0)
        actors.append({"index": 90, "token": "DISTANT_SHOOTER",
                       "x": 1700.0, "y": 1170.0, "z": 0.0,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3, "attack_weapon": "METRALLETA"})
        result = POLICY.decide(observation(selected=3, actors=actors),
                               {"conduc_ferried": True, "balsa_return_started": True})
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("boarding CAMION", result["summary"])

    def test_boards_truck_when_inside_gate_even_if_movement_flag_is_set(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1200.0, y=1170.0, moving=True)
        by_token["CAMION"].update(x=1238.0, y=1212.0)
        result = POLICY.decide(observation(selected=3, actors=actors),
                               {"conduc_ferried": True, "balsa_return_started": True})
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("boarding CAMION", result["summary"])

    def test_keeps_confirmed_camion_capture_when_driver_telemetry_drops(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], moving=True,
                                    boarded=True, boarded_vehicle=10)
        by_token["BALSA"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], moving=True, driver=1)
        by_token["CONDUC"].update(x=1300.0, y=1250.0, boarded=True,
                                  boarded_vehicle=11)
        by_token["CAMION"].update(x=1300.0, y=1250.0, vehicle_driver=3)
        memory: dict = {"conduc_ferried": True, "balsa_return_started": True}

        confirmed = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertTrue(memory["conduc_captured_camion"])
        self.assertIsNone(confirmed["action"])
        state = observation(selected=3, actors=actors)
        confirmed = POLICY.decide(state, memory)
        self.assertEqual(confirmed["action"]["type"], "move_to")
        self.assertEqual(confirmed["action"]["actor"], 3)
        self.assertEqual((confirmed["action"]["x"], confirmed["action"]["y"]),
                         POLICY.TRUCK_SAFE_ROUTE_POINT[:2])
        by_token["CAMION"].update(x=1360.0, moving=True)
        confirmed = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertTrue(memory["truck_drive_route_ready"])
        self.assertIn("BALSA", confirmed["summary"])

        by_token["CONDUC"].update(boarded=False, boarded_vehicle=-1)
        by_token["CAMION"].update(vehicle_driver=-1)
        result = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertTrue(memory["conduc_captured_camion"])
        self.assertIn("reboarding CAMION", result["summary"])

    def test_reboards_camion_if_drive_order_drops_conduc_to_ground(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1300.0, y=1250.0)
        by_token["CAMION"].update(x=1300.0, y=1250.0)
        memory = {"conduc_captured_camion": True,
                  "truck_drive_route_started": True,
                  "truck_drive_route_order_sent": True}
        result = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("reboarding CAMION", result["summary"])
        self.assertEqual(memory["conduc_capture_confirmations"], 0)

    def test_recognizes_conduc_already_ferried_after_restart(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["BALSA"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["CONDUC"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        memory: dict = {}
        state = observation(selected=3, actors=actors)
        result = POLICY.decide(state, memory)
        self.assertTrue(memory["conduc_ferried"])
        self.assertEqual(result["action"]["type"], "probe_paths")
        resolve_probe(state, result["action"])
        result = POLICY.decide(state, memory)
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.CONDUC_CLEAR_POINT[:2])

    def test_moves_landed_conduc_to_next_camion_route_point(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["BALSA"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["CONDUC"].update(x=1300.0, y=1320.0)
        state = observation(selected=3, actors=actors)
        memory = {"conduc_ferried": True, "balsa_return_started": True,
                  "conduc_clear_of_balsa": True}
        result = POLICY.decide(state, memory)
        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual(result["action"]["targets"],
                         POLICY._stand_candidates(POLICY.TRUCK_ROUTE_POINT, 90.0,
                                                  state["map_size"]))

    def test_moves_conduc_clear_before_balsa_returns(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], driver=1)
        by_token["CONDUC"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        memory: dict = {"conduc_ferried": True}

        state = observation(selected=3, actors=actors)
        first = POLICY.decide(state, memory)
        self.assertEqual(first["action"]["type"], "probe_paths")
        self.assertEqual(first["action"]["actor"], 3)
        resolve_probe(state, first["action"])
        second = POLICY.decide(state, memory)
        self.assertEqual(second["action"]["type"], "move_to")
        self.assertEqual(second["action"]["actor"], 3)
        self.assertEqual((second["action"]["x"], second["action"]["y"]),
                         POLICY.CONDUC_CLEAR_POINT[:2])
        by_token["CONDUC"].update(x=POLICY.CONDUC_CLEAR_POINT[0],
                                  y=POLICY.CONDUC_CLEAR_POINT[1])
        third = POLICY.decide(state, memory)
        self.assertEqual(third["action"]["type"], "probe_paths")
        self.assertEqual(third["action"]["actor"], 3)
        self.assertIn("safely", third["summary"])
        self.assertEqual(third["action"]["type"], "probe_paths")
        self.assertFalse(memory.get("balsa_return_started", False))

    def test_moves_conduc_out_of_balsa_radius_from_nearby_shore_position(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1184.3, y=1162.5, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1184.3, y=1162.5, driver=1)
        by_token["CONDUC"].update(x=1165.0, y=1140.0)
        state = observation(selected=3, actors=actors)
        memory: dict = {"conduc_ferried": True}

        first = POLICY.decide(state, memory)
        self.assertEqual(first["action"]["type"], "probe_paths")
        resolve_probe(state, first["action"])
        second = POLICY.decide(state, memory)
        self.assertEqual(second["action"]["type"], "move_to")
        self.assertEqual((second["action"]["x"], second["action"]["y"]),
                         POLICY.CONDUC_CLEAR_POINT[:2])

    def test_keeps_balsa_north_until_conduc_captures_camion(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1184.3, y=1162.5, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1184.3, y=1162.5, driver=1)
        by_token["CONDUC"].update(x=1191.2, y=1238.1, crawling=True)
        state = observation(selected=1, actors=actors)
        memory: dict = {"conduc_ferried": True}

        result = POLICY.decide(state, memory)

        self.assertTrue(memory["conduc_clear_of_balsa"])
        self.assertEqual(result["action"], {"type": "select_actor", "actor": 3})
        self.assertIn("CAMION waypoint", result["summary"])
        self.assertFalse(memory.get("balsa_return_started", False))

    def test_does_not_mark_conduc_clear_inside_ferry_pickup_radius(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1184.3, y=1162.5, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1184.3, y=1162.5, driver=1)
        by_token["CONDUC"].update(x=1191.2, y=1178.0, crawling=False)
        state = observation(selected=3, actors=actors)
        memory = {"conduc_ferried": True,
                  "last_key_context": "conduc-crawl-clear-balsa",
                  "last_key_time": time.monotonic()}

        result = POLICY.decide(state, memory)

        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertIn("moving clear of BALSA", result["summary"])
        self.assertNotIn("conduc_clear_of_balsa", memory)

    def test_skips_crawl_when_conduc_is_already_clear_of_balsa(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1184.3, y=1162.5, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1184.3, y=1162.5, driver=1)
        by_token["CONDUC"].update(x=1191.2, y=1238.1, crawling=False)
        state = observation(selected=3, actors=actors)
        memory: dict = {"conduc_ferried": True}

        result = POLICY.decide(state, memory)

        self.assertTrue(memory["conduc_clear_of_balsa"])
        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertNotEqual(result["action"].get("key"), "c")

    def test_disembarks_conduc_from_balsa_even_when_hostiles_attack(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], boarded=True,
            boarded_vehicle=10, moving=False)
        by_token["BALSA"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], driver=1)
        by_token["CONDUC"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], boarded=True,
            boarded_vehicle=10, weapons=["PISTOLA"],
            ammo={"PISTOLA": -1}, current_weapon="PISTOLA")
        actors.append({"index": 90, "token": "BAP1_DEPOSITO",
                       "x": 1160.0, "y": 1130.0, "z": 0.0,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3})
        state = observation(selected=1, actors=actors)
        memory: dict = {}

        first = POLICY.decide(state, memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 3})
        second = POLICY.decide(observation(selected=3, actors=actors), memory)
        self.assertEqual(second["action"], {"type": "key", "key": "x"})
        self.assertIn("disembarking", second["summary"])

    def test_confirms_disembark_before_threat_response(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], boarded=True,
            boarded_vehicle=10)
        by_token["BALSA"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], driver=1)
        by_token["CONDUC"].update(
            x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1], weapons=["PISTOLA"],
            ammo={"PISTOLA": -1}, current_weapon="PISTOLA")
        actors.append({"index": 90, "token": "BAP1_DEPOSITO",
                       "x": 1160.0, "y": 1130.0, "z": 0.0,
                       "hostile": True, "dead": False, "attacking": True,
                       "attack_target": 3})
        memory = {"conduc_ferry_phase": "disembarking"}

        result = POLICY.decide(observation(selected=3, actors=actors), memory)

        self.assertTrue(memory["conduc_ferried"])
        self.assertNotIn("conduc_ferry_phase", memory)
        self.assertNotEqual(result.get("action"), {"type": "key", "key": "x"})

    def test_boards_artific_back_on_balsa_after_bomb_planting(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1230.0, y=660.0, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1230.0, y=660.0, driver=1)
        by_token["ARTIFIC"].update(x=1183.4, y=656.2, planting_bomb=True)
        state = observation(selected=2, actors=actors)
        state["objectives"][0].update(y=760.0)
        memory = {"conduc_captured_camion": True, "truck_exit_started": True,
                  "balsa_return_started": True}

        first = POLICY.decide(state, memory)
        self.assertIsNone(first["action"])
        self.assertTrue(memory["bomb_started"])
        by_token["ARTIFIC"].update(planting_bomb=False)
        second = POLICY.decide(state, memory)
        self.assertEqual(second["action"], {"type": "key", "key": "x"})
        self.assertIn("boarding BALSA", second["summary"])

    def test_probes_reachable_routes_for_artific_escape_to_truck(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        result = POLICY._safe_move(observation(selected=2, actors=actors),
                                   by_token["ARTIFIC"], (1400.0, 1212.0, 0.0),
                                   "artific-to-camion", {}, radius=70.0)
        self.assertEqual(result["type"], "probe_paths")
        self.assertEqual(result["actor"], 2)
        self.assertEqual(len(result["targets"]), 9)

    def test_drives_boarded_camion_with_direct_in_map_order(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(vehicle=True, vehicle_driver=3,
                                  x=1400.0, y=1300.0)
        memory: dict = {}
        result = POLICY._move(
            observation(selected=3, actors=actors), by_token["CONDUC"],
            POLICY.TRUCK_SAFE_ROUTE_POINT, "truck-route-warmup", memory,
            retarget_while_moving=True)
        self.assertEqual(result["type"], "move_to")
        self.assertEqual(result["actor"], 3)
        self.assertEqual((result["x"], result["y"]),
                         POLICY.TRUCK_SAFE_ROUTE_POINT[:2])

    def test_routes_conduc_safely_to_the_truck_staging_waypoint(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1191.5, y=1230.1)
        by_token["LANCHERO"].update(x=1193.6, y=1312.8,
                                    boarded=True, boarded_vehicle=10)
        by_token["BALSA"].update(x=1193.6, y=1312.8, driver=1)
        by_token["CAMION"].update(x=2050.0, y=1950.0, moving=True,
                                  seat0_entry=[2010.0, 1920.0, 0.0])
        state = observation(selected=3, actors=actors)
        memory = {"conduc_ferried": True, "conduc_clear_of_balsa": True,
                  "balsa_return_started": True}

        result = POLICY.decide(state, memory)

        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual(result["action"]["targets"],
                         POLICY._stand_candidates(POLICY.TRUCK_ROUTE_POINT, 90.0,
                                                  state["map_size"]))
        self.assertIn("safely", result["summary"])

    def test_chooses_safer_reachable_route_for_artific_escape(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        state = observation(selected=2, actors=actors)
        art = by_token["ARTIFIC"]
        memory: dict = {}
        first = POLICY._safe_move(state, art, (1400.0, 1212.0, 0.0),
                                  "artific-to-camion", memory, radius=70.0)
        candidates = first["targets"]
        origin = [art["x"], art["y"], 0.0]
        state["actors"].append({"index": 99, "token": "GUARD", "x": candidates[1][0],
                                "y": candidates[1][1], "z": 0.0, "hostile": True,
                                "dead": False, "alerted": True, "attacking": False})
        state["path_probes"] = [
            {"sequence": 7, "actor": 2, "candidate_index": index,
             "reachable": True, "length": 1000.0,
             "origin": origin, "target": target,
             "route": [origin, target]}
            for index, target in enumerate(candidates)
        ]
        result = POLICY._safe_move(state, art, (1400.0, 1212.0, 0.0),
                                   "artific-to-camion", memory, radius=70.0)
        self.assertEqual(result["type"], "move_to")
        self.assertNotEqual((result["x"], result["y"]),
                            (candidates[1][0], candidates[1][1]))

    def test_does_not_send_unproven_artific_order_when_routes_are_unreachable(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        state = observation(selected=2, actors=actors)
        art = by_token["ARTIFIC"]
        memory: dict = {}
        first = POLICY._safe_move(state, art, (1400.0, 1212.0, 0.0),
                                  "artific-to-camion", memory, radius=70.0)
        candidates = first["targets"]
        origin = [art["x"], art["y"], 0.0]
        state["path_probes"] = [
            {"sequence": 7, "actor": 2, "candidate_index": index,
             "reachable": False, "length": 0.0,
             "origin": origin, "target": target, "route": []}
            for index, target in enumerate(candidates)
        ]
        result = POLICY._safe_move(state, art, (1400.0, 1212.0, 0.0),
                                   "artific-to-camion", memory, radius=70.0)
        self.assertIsNone(result)
        self.assertEqual(memory["safe_move"]["after"], 7)

    def test_full_balsa_bomb_and_truck_sequence_uses_normal_actions(self) -> None:
        memory: dict = {}
        state = observation(selected=1)
        state["map_size"] = {"width": 4096, "height": 4096}
        def next_action() -> dict:
            result = POLICY.decide(state, memory)
            for _ in range(3):
                action = result.get("action")
                if not action or action.get("type") != "select_actor":
                    break
                state["selected"] = action["actor"]
                result = POLICY.decide(state, memory)
            return result

        by_token = {item["token"]: item for item in state["actors"]}
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=10)
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 1)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.INTERCEPT[:2])
        by_token["LANCHERO"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["BALSA"].update(x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        by_token["CONDUC"].update(boarded=False, boarded_vehicle=-1,
                                  x=POLICY.INTERCEPT[0], y=POLICY.INTERCEPT[1])
        by_token["CAMION"].update(x=1600.0, y=1600.0)
        result = next_action()
        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        resolve_probe(state, result["action"])
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.CONDUC_CLEAR_POINT[:2])
        by_token["CONDUC"].update(x=POLICY.CONDUC_CLEAR_POINT[0],
                                  y=POLICY.CONDUC_CLEAR_POINT[1])
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertFalse(memory.get("balsa_return_started", False))
        by_token["CAMION"].update(x=1450.0, y=1450.0)
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertIn("CONDUC approaching CAMION driver seat", result["summary"])
        by_token["CONDUC"].update(x=1440.0, y=1450.0)
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "x"})

        # CONDUC captures the truck and immediately sends it toward extraction.
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(vehicle_driver=3)
        result = next_action()
        self.assertIsNone(result["action"])
        self.assertIn("confirming", result["summary"])
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.TRUCK_SAFE_ROUTE_POINT[:2])
        by_token["CAMION"].update(x=1460.0, y=1212.0, moving=True)
        result = next_action()
        self.assertTrue(by_token["CAMION"]["moving"])
        self.assertIn("BALSA", result["summary"])

        # Keep the truck staged while ARTIFIC is brought to DEPOSITO.
        by_token["LANCHERO"].update(x=248.321, y=2141.08, moving=False)
        by_token["BALSA"].update(x=248.321, y=2141.08, moving=False)
        result = next_action()
        self.assertIn("BALSA", result["summary"])

        # ARTIFIC boards BALSA, is carried to DEPOSITO, and receives B.
        state["selected"] = 1
        by_token["ARTIFIC"].update(boarded=True, boarded_vehicle=10,
                                   x=248.321, y=2141.08)
        result = next_action()
        self.assertEqual(result["action"]["actor"], 1)
        by_token["LANCHERO"].update(x=1230.0, y=1084.0)
        by_token["BALSA"].update(x=1230.0, y=1084.0)
        by_token["ARTIFIC"].update(x=1230.0, y=1084.0)
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        by_token["ARTIFIC"].update(boarded=False, boarded_vehicle=-1)
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "c"})
        by_token["ARTIFIC"]["crawling"] = True
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 2)
        self.assertTrue(memory["bomb_cursor_positioned"])
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "b"})
        by_token["ARTIFIC"].update(planting_bomb=True)
        result = next_action()
        self.assertIsNone(result["action"])
        self.assertIn("planting", result["summary"])
        self.assertTrue(memory["bomb_started"])

        # After the planting animation, ARTIFIC boards BALSA before the
        # ferry heads for the captured truck, avoiding a long exposed walk.
        by_token["ARTIFIC"].update(planting_bomb=False, x=1380.0, y=1020.0)
        result = next_action()
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        by_token["ARTIFIC"].update(boarded=True, boarded_vehicle=10)
        result = next_action()
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 1)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.TRUCK_FERRY_DOCK[:2])

    def test_selects_artific_to_board_ferry_for_deposito(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        result = POLICY.decide(observation(selected=1, actors=actors),
                               {"conduc_captured_camion": True,
                                "truck_exit_started": True})
        self.assertEqual(result["action"], {"type": "select_actor", "actor": 2})

    def test_selection_is_followed_by_board_interaction(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        memory: dict = {"conduc_captured_camion": True,
                        "truck_exit_started": True}
        first = POLICY.decide(observation(selected=1, actors=actors), memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 2})
        second = POLICY.decide(observation(selected=2, actors=actors), memory)
        self.assertEqual(second["action"], {"type": "key", "key": "x"})


    def test_artific_crawls_before_positioning_or_planting_deposito_charge(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1186.8, y=619.5, crawling=False)
        state = observation(selected=2, actors=actors)
        state["objectives"][0].update(y=760.0)
        memory = {"conduc_captured_camion": True, "truck_exit_started": True}

        result = POLICY.decide(state, memory)

        self.assertEqual(result["action"], {"type": "key", "key": "c"})
        self.assertEqual(result["summary"], "ARTIFIC crawling at DEPOSITO")
        memory["last_key_time"] = time.monotonic()
        waiting = POLICY.decide(state, memory)
        self.assertIsNone(waiting["action"])
        self.assertEqual(waiting["summary"], "ARTIFIC crawling at DEPOSITO")

    def test_waits_for_bomb_plant_animation(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1230.0, y=1095.0, planting_bomb=True)
        state = observation(selected=2, actors=actors)
        memory: dict = {"conduc_captured_camion": True,
                        "truck_exit_started": True}
        result = POLICY.decide(state, memory)
        self.assertIsNone(result["action"])
        self.assertTrue(memory["bomb_started"])

    def test_issues_normal_bomb_input_in_deposito_range(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1230.0, y=1095.0)
        memory = {"conduc_captured_camion": True, "truck_exit_started": True}
        result = POLICY.decide(observation(selected=2, actors=actors), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "c"})
        by_token["ARTIFIC"]["crawling"] = True
        result = POLICY.decide(observation(selected=2, actors=actors), memory)
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 2)
        self.assertTrue(memory["bomb_cursor_positioned"])
        result = POLICY.decide(observation(selected=2, actors=actors), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "b"})

    def test_keeps_driving_priority_over_combat_while_conduc_is_in_camion(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11,
                                  x=1300.0, y=1212.0)
        by_token["CAMION"].update(x=1300.0, y=1212.0, vehicle_driver=3)
        by_token["CONDUC"].update(weapons=["PISTOLA"], ammo={"PISTOLA": 9},
                                  current_weapon="PISTOLA")
        hostile = actor(39, "PATRULLA", 1320.0, 1212.0)
        hostile.update(hostile=True, attack_target=3, attacking=True,
                       attack_weapon="PISTOLA")
        actors.append(hostile)
        state = observation(selected=3, actors=actors)
        memory = {"truck_exit_started": True,
                  "truck_exit_order_time": 0.0}

        result = POLICY.decide(state, memory)

        self.assertFalse(result["action"] and result["action"].get("type") == "attack")
        self.assertTrue(memory["conduc_captured_camion"])
        self.assertNotIn("defensive_hold", memory)

    def test_drives_captured_truck_to_authored_exit(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1238.0, y=1212.0, boarded=True, boarded_vehicle=11)
        state = observation(selected=3, actors=actors)
        state["objectives"][0]["completed"] = True
        result = POLICY.decide(state, {})
        self.assertIsNone(result["action"])
        self.assertIn("confirming", result["summary"])
        result = POLICY.decide(state, result["memory"])
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.TRUCK_SAFE_ROUTE_POINT[:2])
        by_token["CAMION"].update(x=1300.0, y=1212.0, moving=True)
        result = POLICY.decide(state, result["memory"])
        self.assertIn("CAMION", result["summary"])

    def test_ferries_artific_from_deposito_to_captured_truck(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1863.0, y=1193.0, vehicle_driver=3)
        by_token["LANCHERO"].update(x=248.321, y=2141.08,
                                    boarded=True, boarded_vehicle=10)
        by_token["BALSA"].update(x=248.321, y=2141.08, driver=1)
        by_token["ARTIFIC"].update(x=248.321, y=2141.08,
                                   boarded=True, boarded_vehicle=10)
        state = observation(selected=3, actors=actors)
        state["objectives"][0]["completed"] = True
        memory = {"conduc_captured_camion": True, "truck_exit_started": True,
                  "truck_exit_order_time": 1.0, "truck_exit_arrived": True}

        first = POLICY.decide(state, memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 1})
        state["selected"] = 1
        second = POLICY.decide(state, memory)
        self.assertEqual(second["action"]["type"], "move_to")
        self.assertEqual((second["action"]["x"], second["action"]["y"]),
                         POLICY.TRUCK_FERRY_DOCK[:2])

        by_token["LANCHERO"].update(x=1763.0, y=1193.0, moving=False)
        by_token["BALSA"].update(x=1763.0, y=1193.0, moving=False)
        third = POLICY.decide(state, memory)
        self.assertEqual(third["action"], {"type": "select_actor", "actor": 2})
        state["selected"] = 2
        third = POLICY.decide(state, memory)
        self.assertEqual(third["action"], {"type": "key", "key": "x"})

        by_token["ARTIFIC"].update(x=1763.0, y=1193.0,
                                   boarded=False, boarded_vehicle=-1)
        fourth = POLICY.decide(state, memory)
        self.assertEqual(fourth["action"], {"type": "select_actor", "actor": 1})
        state["selected"] = 1
        fourth = POLICY.decide(state, memory)
        self.assertEqual(fourth["action"]["type"], "move_to")
        self.assertEqual(fourth["action"]["actor"], 1)
        self.assertEqual((fourth["action"]["x"], fourth["action"]["y"]),
                         POLICY.TRUCK_FERRY_CLEAR_POINT[:2])

        by_token["LANCHERO"].update(x=POLICY.TRUCK_FERRY_CLEAR_POINT[0],
                                    y=POLICY.TRUCK_FERRY_CLEAR_POINT[1], moving=False)
        by_token["BALSA"].update(x=POLICY.TRUCK_FERRY_CLEAR_POINT[0],
                                 y=POLICY.TRUCK_FERRY_CLEAR_POINT[1], moving=False)
        fifth = POLICY.decide(state, memory)
        self.assertEqual(fifth["action"]["type"], "select_actor")
        state["selected"] = 2
        sixth = POLICY.decide(state, memory)
        self.assertEqual(sixth["action"], {"type": "key", "key": "x"})

    def test_reports_mission_completion(self) -> None:
        result = POLICY.decide(observation(complete=True), {})
        self.assertEqual(result["done"], "success")

    def test_confirms_native_objectives_complete_prompt(self) -> None:
        state = observation()
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        actors = state["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(x=1885.9, y=1152.3, boarded=True,
                                  boarded_vehicle=11)
        by_token["CAMION"].update(x=1862.0, y=1191.8, driver=3)
        by_token["LANCHERO"].update(x=1763.0, y=1193.0, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1763.0, y=1193.0, driver=1)
        memory: dict = {}

        result = POLICY.decide(state, memory)

        self.assertEqual(result["action"], {"type": "select_actor", "actor": 3})
        state["selected"] = 3
        confirmed = POLICY.decide(state, memory)
        self.assertEqual(confirmed["action"], {"type": "key", "key": "x"})
        self.assertIn("CONDUC leaving its vehicle", confirmed["summary"])
        by_token["CONDUC"].update(boarded=False, boarded_vehicle=-1,
                                  moving=False)
        confirmed = POLICY.decide(state, memory)
        self.assertEqual(confirmed["action"], {"type": "key", "key": "x"})
        self.assertIn("CONDUC entering the mission exit", confirmed["summary"])
        by_token["CONDUC"].update(moving=True)
        next_exit = POLICY.decide(state, memory)
        self.assertEqual(next_exit["action"],
                         {"type": "select_actor", "actor": 0})
        self.assertIn("approaching the foot exit", next_exit["summary"])

    def test_returns_artific_to_safe_bank_instead_of_walking_under_exit_fire(self) -> None:
        state = observation(selected=1)
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        by_token = {item["token"]: item for item in state["actors"]}
        for token in ("COMANDO", "FRANCOT", "CONDUC"):
            by_token[token]["extracted"] = True
        by_token["LANCHERO"].update(x=1763.0, y=1193.0, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1763.0, y=1193.0, driver=1)
        by_token["ARTIFIC"].update(x=1680.0, y=1193.0, boarded=False,
                                   boarded_vehicle=-1)

        first = POLICY.decide(state, {})
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 2})
        state["selected"] = 2
        second = POLICY.decide(state, first["memory"])
        self.assertEqual(second["action"], {"type": "key", "key": "x"})
        self.assertIn("boarding BALSA for safe extraction", second["summary"])

        by_token["ARTIFIC"].update(boarded=True, boarded_vehicle=10)
        third = POLICY.decide(state, second["memory"])
        self.assertEqual(third["action"], {"type": "select_actor", "actor": 1})

    def test_does_not_reboard_artific_after_ferry_reaches_safe_bank(self) -> None:
        state = observation(selected=2)
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        by_token = {item["token"]: item for item in state["actors"]}
        for token in ("COMANDO", "FRANCOT", "CONDUC"):
            by_token[token]["extracted"] = True
        by_token["LANCHERO"].update(x=POLICY.SOUTH_BANK[0],
                                    y=POLICY.SOUTH_BANK[1], boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=POLICY.SOUTH_BANK[0],
                                 y=POLICY.SOUTH_BANK[1], driver=1)
        by_token["ARTIFIC"].update(x=POLICY.SOUTH_BANK[0],
                                   y=POLICY.SOUTH_BANK[1], boarded=False,
                                   boarded_vehicle=-1)

        result = POLICY.decide(state, {})

        self.assertEqual(result["action"], {"type": "select_actor", "actor": 1})
        state["selected"] = 1
        result = POLICY.decide(state, result["memory"])
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("disembarking at the safe south bank", result["summary"])

    def test_finishes_when_all_living_commandos_are_extracted(self) -> None:
        state = observation()
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        for actor in state["actors"]:
            if actor.get("controllable") and not actor.get("vehicle") and not actor.get("dead"):
                actor["extracted"] = True

        result = POLICY.decide(state, {})

        self.assertEqual(result["done"], "success")
        self.assertIn("team extracted", result["summary"])

    def test_fails_extraction_when_a_required_commando_is_dead(self) -> None:
        state = observation()
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        actors = state["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"]["dead"] = True
        for actor in actors:
            if actor.get("controllable") and not actor.get("vehicle") and not actor.get("dead"):
                actor["extracted"] = True

        result = POLICY.decide(state, {})

        self.assertEqual(result["done"], "failure")
        self.assertIn("dead commando", result["summary"])

    def test_artific_evades_critical_hostiles_before_starting_deposito_bomb(self) -> None:
        artific = actor(2, "ARTIFIC", 1183.4, 656.2)
        artific.update(crawling=True, health=40)
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["ARTIFIC"].update(artific)
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        actors.append({"index": 31, "token": "PATRULLA", "x": 1200.0,
                       "y": 700.0, "z": 0.0, "health": 100,
                       "hostile": True, "dead": False,
                       "attacking": False, "attack_target": -1,
                       "attack_weapon": "METRALLETA"})
        state = observation(selected=2, actors=actors)
        state["objectives"][0].update(y=760.0)

        result = POLICY.decide(
            state, {"conduc_captured_camion": True, "truck_exit_started": True})

        self.assertEqual(result["action"]["type"], "move_to")
        self.assertIn("escaping immediate danger", result["summary"])
        self.assertTrue(result["memory"]["artific_critical_evasion_used"])

    def test_drives_camion_to_exact_exit_before_completing_objectives(self) -> None:
        state = observation(selected=3)
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        by_token = {item["token"]: item for item in state["actors"]}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1763.0, y=1193.0, vehicle_driver=3)
        by_token["LANCHERO"].update(x=1763.0, y=1193.0, boarded=True,
                                    boarded_vehicle=10)
        by_token["BALSA"].update(x=1763.0, y=1193.0, driver=1)

        result = POLICY.decide(state, {})

        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]),
                         POLICY.EXIT_POINT[:2])

    def test_stages_captured_truck_until_deposito_is_complete(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(vehicle_driver=3, x=1450.0, y=1450.0)
        state = observation(selected=3, actors=actors)
        state["objectives"] = [{"token": "DEPOSITO", "completed": False,
                                "x": 1230.0, "y": 760.0, "z": 0.0}]
        memory = {"conduc_captured_camion": True,
                  "conduc_capture_confirmations": 2,
                  "truck_drive_route_started": True,
                  "truck_drive_route_ready": True,
                  "truck_drive_start_position": [1450.0, 1450.0, 0.0]}

        result = POLICY.decide(state, memory)

        self.assertFalse(memory.get("truck_exit_started", False))
        self.assertNotIn("driving toward extraction", result["summary"])

    def test_disembarks_conduc_first_after_truck_reaches_exit(self) -> None:
        state = observation(selected=3)
        state["message"] = "OBJECTIVES COMPLETE - PRESS X TO EXIT"
        by_token = {item["token"]: item for item in state["actors"]}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=POLICY.EXIT_POINT[0],
                                  y=POLICY.EXIT_POINT[1], vehicle_driver=3)

        result = POLICY.decide(state, {})

        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("CONDUC leaving its vehicle", result["summary"])

    def test_terminal_failure_overrides_simultaneous_completion_flag(self) -> None:
        state = observation(complete=True)
        state["failed"] = True
        result = POLICY.decide(state, {})
        self.assertEqual(result["done"], "failure")
        self.assertEqual(result["summary"], "mission 0001 failed")

    def test_reports_failure_when_required_actor_dies(self) -> None:
        actors = observation()["actors"]
        next(item for item in actors if item["token"] == "CONDUC").update(
            dead=True, health=0)
        memory: dict = {}
        result = POLICY.decide(observation(actors=actors), memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Escape"})
        result = POLICY.decide(observation(actors=actors), memory)
        self.assertEqual(result.get("done"), "failure")
        self.assertIn("CONDUC", result["summary"])


if __name__ == "__main__":
    unittest.main()

