from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


POLICY_PATH = Path(__file__).parents[1] / "examples" / "commandos-mission0001-boat-capture-probe.py"
SPEC = importlib.util.spec_from_file_location("commandos_boat_capture_probe", POLICY_PATH)
POLICY = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(POLICY)


class BoatCaptureProbeTests(unittest.TestCase):
    def test_starts_mission_from_title_without_a_separate_runner(self):
        memory = {}
        result = POLICY.decide({"screen": 0, "mission": None}, memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Return"})
        self.assertEqual(result["summary"], "opening mission selection")

        result = POLICY.decide({"screen": 0, "mission": None}, memory)
        self.assertIsNone(result["action"])

    def test_retries_menu_key_when_transition_does_not_arrive(self):
        memory = {}
        with patch.object(POLICY.time, "monotonic", side_effect=[10.0, 11.0, 12.0]):
            first = POLICY.decide({"screen": 0}, memory)
            waiting = POLICY.decide({"screen": 0}, memory)
            retry = POLICY.decide({"screen": 0}, memory)
        self.assertEqual(first["action"], {"type": "key", "key": "Return"})
        self.assertIsNone(waiting["action"])
        self.assertEqual(retry["action"], {"type": "key", "key": "Return"})

    def test_confirms_selection_and_briefing_on_the_same_policy_session(self):
        memory = {"title_confirmed": True}
        result = POLICY.decide({"screen": 1, "mission_selection": 1}, memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Return"})
        self.assertEqual(result["summary"], "opening mission 0001 briefing")

        result = POLICY.decide({"screen": 5, "mission_selection": 1}, memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Return"})
        self.assertEqual(result["summary"], "starting mission 0001")

    def test_selects_lanchero_before_boarding_balsa(self):
        lanchero = {"token": "LANCHERO", "index": 13, "x": 248.3, "y": 2141.1, "z": 0, "boarded_vehicle": -1}
        balsa = {"token": "BALSA", "index": 14, "x": 248.3, "y": 2141.1, "z": 0, "vehicle": True,
                 "dead": False, "vehicle_driver": -1}
        conduc = {"token": "CONDUC", "index": 16, "x": 266.5, "y": 2164.7, "z": 0, "dead": False,
                  "boarded_vehicle": -1}
        camion = {"token": "CAMION", "index": 3, "x": 754, "y": 692, "z": 0, "vehicle": True,
                  "dead": False, "vehicle_driver": -1}
        observation = {"screen": 6, "mission": 1, "selected": 11,
                       "map_size": {"width": 1828, "height": 1490},
                       "actors": [lanchero, balsa, conduc, camion]}

        result = POLICY.decide(observation, {})

        self.assertEqual(result["action"], {"type": "select_actor", "actor": 13})

    def test_sends_board_key_only_after_selection_and_debounces_repeat(self):
        actor = {"index": 13}
        memory = {}
        self.assertEqual(POLICY._key({"selected": 11}, actor, memory, "board"),
                         {"type": "select_actor", "actor": 13})
        self.assertEqual(POLICY._key({"selected": 13}, actor, memory, "board"),
                         {"type": "key", "key": "x"})
        self.assertIsNone(POLICY._key({"selected": 13}, actor, memory, "board"))

    def test_dynamic_truck_position_does_not_spam_move_orders(self):
        actor = {"index": 13, "x": 240, "y": 2140, "z": 0, "moving": False}
        memory = {}
        observation = {"selected": 13}
        target1 = {"x": 750, "y": 690, "z": 0}
        target2 = {"x": 760, "y": 695, "z": 0}

        first = POLICY._move(observation, actor, target1, memory, "balsa-to-camion")
        second = POLICY._move(observation, actor, target2, memory, "balsa-to-camion")

        self.assertEqual(first["type"], "move_to")
        self.assertIsNone(second)

    def test_moves_conduc_to_next_camion_route_point_without_slow_balsa_return(self):
        lanchero = {"token": "LANCHERO", "index": 13, "x": 1194, "y": 1255,
                    "z": 0, "boarded_vehicle": 14, "moving": False}
        balsa = {"token": "BALSA", "index": 14, "x": 1194, "y": 1255,
                 "z": 0, "vehicle": True, "dead": False, "vehicle_driver": 13}
        conduc = {"token": "CONDUC", "index": 16, "x": 1194, "y": 1279,
                  "z": 0, "dead": False, "boarded_vehicle": -1, "moving": False}
        camion = {"token": "CAMION", "index": 3, "x": 2050, "y": 1950,
                  "z": 0, "vehicle": True, "dead": False, "vehicle_driver": -1}
        observation = {"screen": 6, "mission": 1, "selected": 11,
                       "map_size": {"width": 1828, "height": 1490},
                       "actors": [lanchero, balsa, conduc, camion]}
        memory = {"conduc_ferried": True, "landing_reached": True}

        result = POLICY.decide(observation, memory)

        self.assertEqual(result["action"], {"type": "select_actor", "actor": 16})

        observation["selected"] = 16
        result = POLICY.decide(observation, memory)
        self.assertEqual(result["action"], {"type": "move_to", "actor": 16,
                                             "x": 1474.0, "y": 1449.0, "z": 0.0})
        self.assertEqual(result["summary"], "CONDUC moving to the next CAMION route point")

        conduc["moving"] = True
        self.assertIsNone(POLICY.decide(observation, memory)["action"])

    def test_switches_to_dynamic_intercept_when_truck_arrives_before_route_order_finishes(self):
        actors = [
            {"token": "LANCHERO", "index": 13, "x": 1194, "y": 1255, "z": 0,
             "boarded_vehicle": 14, "moving": False},
            {"token": "BALSA", "index": 14, "x": 1194, "y": 1255, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": 13},
            {"token": "CONDUC", "index": 16, "x": 1378.7, "y": 1401.8, "z": 0,
             "dead": False, "boarded_vehicle": -1, "moving": True},
            {"token": "CAMION", "index": 3, "x": 1474, "y": 1449, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1,
             "seat0_entry": None},
        ]
        observation = {"screen": 6, "mission": 1, "selected": 16,
                       "map_size": {"width": 1828, "height": 1490}, "actors": actors}
        memory = {"conduc_ferried": True, "landing_reached": True}

        result = POLICY.decide(observation, memory)

        self.assertEqual(result["action"], {"type": "move_to", "actor": 16,
                                             "x": 1474, "y": 1449, "z": 0})
        self.assertTrue(memory["route_complete"])
        self.assertIn("driver seat", result["summary"])

    def test_starts_boat_sequence_before_truck_enters_map(self):
        actors = [
            {"token": "LANCHERO", "index": 13, "x": 248, "y": 2141, "z": 0,
             "boarded_vehicle": -1},
            {"token": "BALSA", "index": 14, "x": 248, "y": 2141, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1},
            {"token": "CONDUC", "index": 16, "x": 266, "y": 2164, "z": 0,
             "dead": False, "boarded_vehicle": -1},
            {"token": "CAMION", "index": 3, "x": 2050, "y": 1950, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1},
        ]
        observation = {"screen": 6, "mission": 1, "selected": 11,
                       "map_size": {"width": 1828, "height": 1490}, "actors": actors}

        result = POLICY.decide(observation, {})

        self.assertEqual(result["action"], {"type": "select_actor", "actor": 13})

    def test_waits_before_boarding_if_truck_is_still_outside_map(self):
        actors = [
            {"token": "LANCHERO", "index": 13, "x": 248, "y": 2141, "z": 0,
             "boarded_vehicle": 14, "moving": False},
            {"token": "BALSA", "index": 14, "x": 248, "y": 2141, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": 13},
            {"token": "CONDUC", "index": 16, "x": 1155, "y": 1128, "z": 0,
             "dead": False, "boarded_vehicle": -1, "moving": False},
            {"token": "CAMION", "index": 3, "x": 2050, "y": 1950, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1},
        ]
        observation = {"screen": 6, "mission": 1, "selected": 16,
                       "map_size": [1828, 1490], "actors": actors}
        memory = {"conduc_ferried": True, "landing_reached": True,
                  "route_complete": True}

        result = POLICY.decide(observation, memory)

        self.assertIsNone(result["action"])
        self.assertEqual(result["summary"], "waiting for CAMION to enter loaded map bounds")

    def test_approaches_driver_seat_entry_instead_of_waiting_at_stale_waypoint(self):
        actors = [
            {"token": "LANCHERO", "index": 13, "x": 248, "y": 2141, "z": 0,
             "boarded_vehicle": 14, "moving": False},
            {"token": "BALSA", "index": 14, "x": 248, "y": 2141, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": 13},
            {"token": "CONDUC", "index": 16, "x": 1154, "y": 1127, "z": 0,
             "dead": False, "boarded_vehicle": -1, "moving": False},
            {"token": "CAMION", "index": 3, "x": 889, "y": 908, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1,
             "seat0_entry": [925, 879.1, 0]},
        ]
        observation = {"screen": 6, "mission": 1, "selected": 16,
                       "map_size": {"width": 1828, "height": 1490}, "actors": actors}
        memory = {"conduc_ferried": True, "landing_reached": True,
                  "route_complete": True}

        result = POLICY.decide(observation, memory)

        self.assertEqual(result["action"], {"type": "move_to", "actor": 16,
                                             "x": 925, "y": 879.1, "z": 0})
        self.assertIn("driver seat", result["summary"])

    def test_retargets_moving_conduc_when_camion_seat_moves(self):
        actor = {"index": 16, "x": 900, "y": 900, "z": 0, "moving": True}
        memory = {"move_order": {"tag": "conduc-intercept-camion", "actor": 16,
                                 "target": {"x": 900, "y": 900, "z": 0}},
                  "move_order_at": POLICY.time.monotonic() - POLICY.MOVE_REISSUE_SECONDS - 1}

        result = POLICY._move({"selected": 16}, actor,
                              {"x": 1100, "y": 900, "z": 0}, memory,
                              "conduc-intercept-camion", 82,
                              retarget_while_moving=True)

        self.assertEqual(result, {"type": "move_to", "actor": 16,
                                  "x": 1100, "y": 900, "z": 0})

    def test_boards_only_inside_driver_seat_radius(self):
        actors = [
            {"token": "LANCHERO", "index": 13, "x": 248, "y": 2141, "z": 0,
             "boarded_vehicle": 14, "moving": False},
            {"token": "BALSA", "index": 14, "x": 248, "y": 2141, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": 13},
            {"token": "CONDUC", "index": 16, "x": 1200, "y": 1250, "z": 0,
             "dead": False, "boarded_vehicle": -1, "moving": False},
            {"token": "CAMION", "index": 3, "x": 1229, "y": 1202, "z": 0,
             "vehicle": True, "dead": False, "vehicle_driver": -1,
             "seat0_entry": [1200, 1250, 0]},
        ]
        observation = {"screen": 6, "mission": 1, "selected": 16,
                       "map_size": {"width": 1828, "height": 1490}, "actors": actors}
        memory = {"conduc_ferried": True, "landing_reached": True,
                  "route_complete": True}

        result = POLICY.decide(observation, memory)

        self.assertEqual(result["action"], {"type": "key", "key": "x"})


if __name__ == "__main__":
    unittest.main()

