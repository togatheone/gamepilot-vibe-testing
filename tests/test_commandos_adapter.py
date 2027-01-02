from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path


ADAPTER_PATH = Path(__file__).resolve().parents[1] / "examples" / "commandos-sdmc-adapter.py"
SPEC = importlib.util.spec_from_file_location("commandos_sdmc_adapter_test", ADAPTER_PATH)
assert SPEC is not None and SPEC.loader is not None
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def state_text(*, planting_bomb: bool, extracting: bool, include_new_fields: bool = True,
               token: str = "ARTIFIC", index: int = 0,
               position: tuple[float, float, float] = (100, 200, 0),
               seat0_entry: tuple[float, float, float] | None = None) -> str:
    actor_fields = [
        "actor", str(index), token, *(str(value) for value in position), "90", "1", "0", "0",
        "1", "0", "0", "0", "foot", "0", "0", "0", "0", "0", "0",
        "0", "0", "0", "0", "0", "0", "-1", "", "-1", "-1", "-1", "0",
    ]
    if include_new_fields:
        actor_fields.extend(["1" if planting_bomb else "0", "1" if extracting else "0"])
    if seat0_entry is not None:
        actor_fields.extend(["37.5", "1", *(str(value) for value in seat0_entry)])
    return "\n".join([
        "version|3", "frame|123", "screen|6", "mission|1", "paused|0",
        "complete|0", "failed|0", "selected|0", "camera|100|200|1",
        "viewport|1280|720", "map_size|4096|4096", "title_selection|0",
        "mission_selection|1", "in_game_menu|0", "actors|1",
        "|".join(actor_fields), "objectives|1",
        "objective|DEPOSITO|1230|1184|0|1|1|1|0|0",
        "message|PLACING TIME BOMB", "",
    ])


class CommandosAdapterTelemetryTests(unittest.TestCase):
    def observe_text(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.txt").write_text(text, encoding="utf-8")
            adapter = MODULE.CommandosAdapter(directory, max_state_age_seconds=2)
            return adapter.observe()

    def test_reads_bomb_plant_and_extraction_state(self) -> None:
        observation = self.observe_text(state_text(planting_bomb=True, extracting=False))
        actor = observation["actors"][0]
        self.assertEqual(observation["mission"], 1)
        self.assertTrue(actor["planting_bomb"])
        self.assertFalse(actor["extracting"])
        self.assertTrue(observation["message"].startswith("PLACING"))

    def test_telemetry_trace_preserves_new_action_states(self) -> None:
        adapter = MODULE.CommandosAdapter
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.txt").write_text(
                state_text(planting_bomb=False, extracting=True), encoding="utf-8")
            instance = adapter(directory, max_state_age_seconds=2)
            trace = instance.trace(instance.observe())
        self.assertEqual(trace["selected_actor"], 0)
        self.assertFalse(trace["actors"]["ARTIFIC"]["planting_bomb"])
        self.assertTrue(trace["actors"]["ARTIFIC"]["extracting"])

    def test_trace_summarizes_all_mission_objectives(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.txt").write_text(
                state_text(planting_bomb=True, extracting=False), encoding="utf-8")
            adapter = MODULE.CommandosAdapter(directory, max_state_age_seconds=2)
            trace = adapter.trace(adapter.observe())
        self.assertEqual(trace["objectives"]["DEPOSITO"], {
            "completed": False,
            "explosive_action": True,
            "requires_bomb": True,
            "target_resolved": True,
            "position": [1230.0, 1184.0, 0.0],
        })

    def test_old_bridge_state_defaults_new_flags_to_false(self) -> None:
        observation = self.observe_text(state_text(
            planting_bomb=False, extracting=False, include_new_fields=False))
        actor = observation["actors"][0]
        self.assertFalse(actor["planting_bomb"])
        self.assertFalse(actor["extracting"])
        self.assertEqual(actor["vehicle_angle"], 0.0)
        self.assertIsNone(actor["seat0_entry"])

    def test_reads_vehicle_driver_seat_entry(self) -> None:
        observation = self.observe_text(state_text(
            planting_bomb=False, extracting=False, token="CAMION",
            seat0_entry=(1200.0, 1250.0, 4.0)))
        actor = observation["actors"][0]
        self.assertEqual(actor["vehicle_angle"], 37.5)
        self.assertTrue(actor["seat0_available"])
        self.assertEqual(actor["seat0_entry"], [1200.0, 1250.0, 4.0])

    def test_trace_reports_distance_to_camion_driver_entry(self) -> None:
        header_and_truck = state_text(
            planting_bomb=False, extracting=False, token="CAMION", index=0,
            position=(1220, 1210, 4), seat0_entry=(1200, 1250, 4)).splitlines()
        driver_record = state_text(
            planting_bomb=False, extracting=False, token="CONDUC", index=1,
            position=(1190, 1230, 4)).splitlines()[15]
        lines = header_and_truck[:15] + [header_and_truck[15], driver_record]
        lines[14] = "actors|2"
        lines += header_and_truck[16:]
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.txt").write_text("\n".join(lines), encoding="utf-8")
            instance = MODULE.CommandosAdapter(directory, max_state_age_seconds=2)
            trace = instance.trace(instance.observe())
        self.assertEqual(trace["truck_driver_entry_distance"], 16.3)

    def test_trace_selects_live_balsa_when_state_has_dummy_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / "state.txt").write_text(state_text(
                planting_bomb=False, extracting=False), encoding="utf-8")
            instance = MODULE.CommandosAdapter(directory, max_state_age_seconds=2)
            base = instance.observe()
            def record(token: str, index: int, x: float, y: float) -> dict:
                item = dict(base["actors"][0])
                item.update(token=token, index=index, x=x, y=y, z=0.0)
                return item
            base["actors"] = [
                record("LANCHERO", 1, 1154.0, 1127.8),
                record("BALSA", 14, 1154.0, 1127.8),
                record("BALSA", 27, 0.0, 0.0),
            ]
            trace = instance.trace(base)
        self.assertEqual(trace["actors"]["BALSA"]["position"],
                         [1154.0, 1127.8, 0.0])


    def test_move_accepts_minimap_recenter_that_makes_target_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            adapter = MODULE.CommandosAdapter(temporary, timeout_seconds=0.2,
                                               max_state_age_seconds=2)
            state = {
                "actors": [{"index": 0, "token": "CONDUC", "dead": False,
                            "controllable": True}],
                "selected": 0, "camera": [914.0, 100.0, 1.0],
                "viewport": [1920, 1080], "map_size": [1828, 1490],
            }
            actions = []
            def observe():
                return state
            def act(action):
                actions.append(action)
                if len(actions) == 1:
                    state["camera"] = [914.0, 799.0, 1.0]
                return {"status": "queued"}
            adapter.observe = observe
            adapter.act = act

            result = MODULE.CommandosAdapter.act(
                adapter, {"type": "move_to", "actor": 0,
                          "x": 1200.0, "y": 2000.0, "z": 0.0})

            self.assertEqual(result, {"status": "queued"})
            self.assertEqual(len(actions), 2)
            self.assertTrue(all(action["type"] == "click" for action in actions))

    def test_fast_move_uses_fast_click_after_minimap_recenter(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            adapter = MODULE.CommandosAdapter(temporary, timeout_seconds=0.2,
                                               max_state_age_seconds=2)
            state = {
                "actors": [{"index": 0, "token": "LANCHERO", "dead": False,
                            "controllable": True}],
                "selected": 0, "camera": [914.0, 100.0, 1.0],
                "viewport": [1920, 1080], "map_size": [1828, 1490],
            }
            actions = []

            def observe():
                return state

            def act(action):
                actions.append(action)
                if len(actions) == 1:
                    state["camera"] = [914.0, 799.0, 1.0]
                return {"status": "queued"}

            adapter.observe = observe
            adapter.act = act
            result = MODULE.CommandosAdapter.act(
                adapter, {"type": "move_to", "actor": 0,
                          "x": 1200.0, "y": 2000.0, "z": 0.0,
                          "fast": True})

            self.assertEqual(result, {"status": "queued"})
            self.assertEqual([action["type"] for action in actions],
                             ["click", "fast_click"])

    def test_menu_state_with_empty_mission_is_valid(self) -> None:
        text = state_text(planting_bomb=False, extracting=False)
        text = text.replace("screen|6", "screen|1").replace("mission|1", "mission|")
        observation = self.observe_text(text)
        self.assertEqual(observation["screen_name"], "mission_select")
        self.assertIsNone(observation["mission"])


if __name__ == "__main__":
    unittest.main()

