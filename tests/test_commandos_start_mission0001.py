from __future__ import annotations

import importlib.util
import time
import unittest
from pathlib import Path


HELPER_PATH = Path(__file__).resolve().parents[1] / "examples" / "commandos-start-mission0001.py"
SPEC = importlib.util.spec_from_file_location("commandos_start_mission0001_test", HELPER_PATH)
assert SPEC is not None and SPEC.loader is not None
HELPER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HELPER)


class StartMissionTests(unittest.TestCase):
    def test_retries_menu_key_until_transition_is_observed(self) -> None:
        state = {"screen": 1, "mission_selection": 1, "actors": []}
        memory = {}

        first = HELPER.decide(state, memory)
        self.assertEqual(first["action"], {"type": "key", "key": "Return"})
        self.assertIsNone(HELPER.decide(state, memory)["action"])

        memory["menu_pending"]["at"] = time.monotonic() - 2.0
        retry = HELPER.decide(state, memory)
        self.assertEqual(retry["action"], {"type": "key", "key": "Return"})

        briefing = HELPER.decide({"screen": 5, "mission": 1, "actors": []}, memory)
        self.assertEqual(briefing["action"], {"type": "key", "key": "Return"})

    def test_ready_requires_alive_mission_actors(self) -> None:
        actors = [{"token": token, "dead": False} for token in
                  ("LANCHERO", "BALSA", "CONDUC", "CAMION", "ARTIFIC")]
        state = {"screen": 6, "mission": 1, "actors": actors}
        self.assertEqual(HELPER.decide(state, {})["done"], "success")
        actors[-1]["dead"] = True
        self.assertNotIn("done", HELPER.decide(state, {}))

    def test_retries_escape_while_pause_menu_is_open(self) -> None:
        memory = {"pause_escape_at": time.monotonic() - 2.0}
        result = HELPER.decide({"screen": 0, "paused": True}, memory)
        self.assertEqual(result["action"], {"type": "key", "key": "Escape"})


if __name__ == "__main__":
    unittest.main()

