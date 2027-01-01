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


def state_text(*, planting_bomb: bool, extracting: bool, include_new_fields: bool = True) -> str:
    actor_fields = [
        "actor", "0", "ARTIFIC", "100", "200", "0", "90", "1", "0", "0",
        "1", "0", "0", "0", "foot", "0", "0", "0", "0", "0", "0",
        "0", "0", "0", "0", "0", "0", "-1", "", "-1", "-1", "-1", "0",
    ]
    if include_new_fields:
        actor_fields.extend(["1" if planting_bomb else "0", "1" if extracting else "0"])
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

    def test_menu_state_with_empty_mission_is_valid(self) -> None:
        text = state_text(planting_bomb=False, extracting=False)
        text = text.replace("screen|6", "screen|1").replace("mission|1", "mission|")
        observation = self.observe_text(text)
        self.assertEqual(observation["screen_name"], "mission_select")
        self.assertIsNone(observation["mission"])


if __name__ == "__main__":
    unittest.main()

