from __future__ import annotations

import importlib.util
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
        "moving": moving, "boarded": boarded, "boarded_vehicle": boarded_vehicle,
        "vehicle_driver": driver, "planting_bomb": planting_bomb,
        "controllable": token not in {"BALSA", "CAMION"},
    }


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
        "selected": selected, "actors": actors,
        "objectives": [{"token": "DEPOSITO", "x": 1230.0, "y": 1184.0,
                        "z": 0.0, "completed": False}],
    }


class Mission0001PolicyTests(unittest.TestCase):
    def test_waits_without_guessing_when_mission_is_not_loaded(self) -> None:
        result = POLICY.decide(observation(mission=0, screen=1), {})
        self.assertIsNone(result["action"])
        self.assertIsNone(result.get("done"))

    def test_moves_ferry_to_authored_truck_intercept(self) -> None:
        result = POLICY.decide(observation(), {})
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 1)
        self.assertEqual((result["action"]["x"], result["action"]["y"]), (1155.0, 1152.0))

    def test_selection_is_followed_by_the_move_order(self) -> None:
        memory: dict = {}
        first = POLICY.decide(observation(selected=0), memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 1})
        second = POLICY.decide(observation(selected=1), memory)
        self.assertEqual(second["action"]["type"], "move_to")
        self.assertEqual(second["action"]["actor"], 1)

    def test_boards_truck_when_conduc_reaches_intercept(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1155.0, y=1152.0)
        by_token["BALSA"].update(x=1155.0, y=1152.0)
        by_token["CONDUC"].update(x=1200.0, y=1170.0)
        by_token["CAMION"].update(x=1238.0, y=1212.0)
        result = POLICY.decide(observation(selected=3, actors=actors), {})
        self.assertEqual(result["action"], {"type": "key", "key": "x"})
        self.assertIn("boarding CAMION", result["summary"])

    def test_probes_ground_routes_before_conduc_approach(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1155.0, y=1152.0)
        by_token["BALSA"].update(x=1155.0, y=1152.0)
        result = POLICY.decide(observation(selected=3, actors=actors), {})
        self.assertEqual(result["action"]["type"], "probe_paths")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual(len(result["action"]["targets"]), 9)

    def test_chooses_safer_reachable_route_for_conduc(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1155.0, y=1152.0)
        by_token["BALSA"].update(x=1155.0, y=1152.0)
        state = observation(selected=3, actors=actors)
        memory: dict = {}
        first = POLICY.decide(state, memory)
        candidates = first["action"]["targets"]
        origin = [by_token["CONDUC"]["x"], by_token["CONDUC"]["y"], 0.0]
        state["actors"].append({"index": 99, "token": "GUARD", "x": candidates[1][0],
                                "y": candidates[1][1], "z": 0.0, "hostile": True,
                                "dead": False, "alerted": True, "attacking": False})
        state["path_probes"] = [
            {"sequence": 7, "actor": 3, "candidate_index": index,
             "reachable": True, "length": 1000.0,
             "origin": origin, "target": target,
             "route": [origin, target]}
            for index, target in enumerate(candidates)
        ]
        result = POLICY.decide(state, memory)
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertNotEqual((result["action"]["x"], result["action"]["y"]),
                            (candidates[1][0], candidates[1][1]))

    def test_does_not_send_unproven_direct_order_when_routes_are_unreachable(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["LANCHERO"].update(x=1155.0, y=1152.0)
        by_token["BALSA"].update(x=1155.0, y=1152.0)
        state = observation(selected=3, actors=actors)
        memory: dict = {}
        first = POLICY.decide(state, memory)
        candidates = first["action"]["targets"]
        origin = [by_token["CONDUC"]["x"], by_token["CONDUC"]["y"], 0.0]
        state["path_probes"] = [
            {"sequence": 7, "actor": 3, "candidate_index": index,
             "reachable": False, "length": 0.0,
             "origin": origin, "target": target, "route": []}
            for index, target in enumerate(candidates)
        ]
        result = POLICY.decide(state, memory)
        self.assertIsNone(result["action"])
        self.assertEqual(memory["safe_move"]["after"], 7)

    def test_selects_artific_to_board_ferry_for_deposito(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        result = POLICY.decide(observation(selected=1, actors=actors), {})
        self.assertEqual(result["action"], {"type": "select_actor", "actor": 2})

    def test_selection_is_followed_by_board_interaction(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        memory: dict = {}
        first = POLICY.decide(observation(selected=1, actors=actors), memory)
        self.assertEqual(first["action"], {"type": "select_actor", "actor": 2})
        second = POLICY.decide(observation(selected=2, actors=actors), memory)
        self.assertEqual(second["action"], {"type": "key", "key": "x"})

    def test_waits_for_bomb_plant_animation(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1230.0, y=1095.0, planting_bomb=True)
        state = observation(selected=2, actors=actors)
        memory: dict = {}
        result = POLICY.decide(state, memory)
        self.assertIsNone(result["action"])
        self.assertTrue(memory["bomb_started"])

    def test_issues_normal_bomb_input_in_deposito_range(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1230.0, y=1095.0)
        result = POLICY.decide(observation(selected=2, actors=actors), {})
        self.assertEqual(result["action"], {"type": "key", "key": "b"})

    def test_drives_captured_truck_to_authored_exit(self) -> None:
        actors = observation()["actors"]
        by_token = {item["token"]: item for item in actors}
        by_token["CONDUC"].update(boarded=True, boarded_vehicle=11)
        by_token["CAMION"].update(x=1238.0, y=1212.0, vehicle_driver=3)
        by_token["ARTIFIC"].update(x=1238.0, y=1212.0, boarded=True, boarded_vehicle=11)
        state = observation(selected=3, actors=actors)
        state["objectives"][0]["completed"] = True
        result = POLICY.decide(state, {})
        self.assertEqual(result["action"]["type"], "move_to")
        self.assertEqual(result["action"]["actor"], 3)
        self.assertEqual((result["action"]["x"], result["action"]["y"]), (1863.0, 1193.0))

    def test_reports_mission_completion(self) -> None:
        result = POLICY.decide(observation(complete=True), {})
        self.assertEqual(result["done"], "success")


if __name__ == "__main__":
    unittest.main()

