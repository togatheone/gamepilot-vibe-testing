# GamePilot live follow-up for mission 0001 — 2027-01-01

## Current result

The GamePilot test policy now selects commandos before issuing key actions, debounces repeated inputs, waits for the CAMION's map coordinates to become valid before interaction, and uses the previously validated BALSA landing and foot rendezvous at `(1194.53, 1255.96)` and `(1155, 1128)`.

The policy and adapter suite passed 30 unit tests. The latest live run, `gamepilot/runs/ruzu-live-mission0001-boat-capture-run010.jsonl`, reached the landing, disembarked CONDUC, and moved him to `(1154, 1127)`. The CAMION had already reached its late patrol area, and CONDUC died before the truck passed the rendezvous. This is a failed live acceptance run, not a completed mission.

## Live findings

- Run 002 exposed a repeated `X` action because LANCHERO was not selected. The policy now selects the actor before the interaction and limits repeat input.
- Run 003 carried CONDUC to the truck, but the foot approach from that landing did not move; patrol fire killed him.
- Run 005 confirmed that simply clearing the BALSA from the truck area did not guarantee a truck interaction. When the boat remained the nearest reachable vehicle, CONDUC moved back toward it.
- Run 008 and run 010 confirmed the authored foot waypoint is reachable from the validated landing. In run 010, the truck progressed through its patrol while the ferry crossed; by the time CONDUC reached the waypoint it was no longer near the truck.
- The current live Ruzu traces place the truck at `(754, 692)` or `(730, 900)` after its route, while the older native diagnostic capture logged it at `(1229.42, 1202.89)` after 22.657 seconds. These observations need reconciliation against the exact runtime/data build and patrol timing before the policy is considered reliable.

## Next investigation

Compare the GamePilot NRO's embedded `MAPA.MIS`, current mission route, and runtime clock against the successful native diagnostic run. Use the live seat-entry trace to replace the fixed waypoint/passive wait with a timed intercept and explicit boarding-distance gate. Keep publishing the experimental policy with its failed live status clearly documented; do not describe mission 0001 as completed.

## Artifacts

- Policy experiment: `gamepilot/examples/commandos-mission0001-boat-capture-probe.py`
- Unit tests: `gamepilot/tests/test_commandos_mission0001_boat_capture_probe.py`
- Earlier live trace: `gamepilot/runs/ruzu-live-mission0001-boat-capture-run010.jsonl`
- Latest live traces: `N:\01 - Commandos\commandos-native\research\gamepilot-live-followup-2027-01-01\run-008` and `run-009`

## Driver-seat telemetry and Ruzu timing (run008–run011)

The opt-in bridge now exports each vehicle's angle and world-space seat-0 entry position. The adapter parses these fields and `trace()` reports `truck_driver_entry_distance` from CONDUC to CAMION's current driver-seat entry. Legacy v3 actor records continue to parse with safe defaults. The GamePilot suite passes 32 tests; the diagnostic NRO also compiled with `GAMEPILOT_BRIDGE_TEST=1`.

Run008 (null renderer) and run009 (OpenGL) both failed to capture CAMION. The trace shows the actual geometry and timing: at the first foot-order snapshot, the driver-seat entry was 388.6 units away; later the distance was 372.2 while CONDUC was stationary near `(1194,1279)`, then increased to 470.3, 515.1, and 546.6 as the truck advanced. CONDUC lost 30 HP and the run ended with `CONDUC died before capture`. This proves the fixed waypoint and passive wait are insufficient; a future policy needs a timed intercept or a different ferry route. The extra telemetry itself works in a live Ruzu session.

Ruzu's configured `speed_limit=20` and `use_vsync=1` did not reduce observed bridge frame-counter growth (about 5,200 frames in five seconds). Run010/011 were stopped after that comparison; no mission result was claimed. Profiles remain isolated under `research/gamepilot-live-followup-2027-01-01/run-008` through `run-011`. The original Ruzu PID 14240 was left untouched; only the test processes started for these profiles were stopped.

The experimental policy and the latest adapter telemetry are published in the GamePilot repository with the failure status documented. No Ruzu logs or save data were uploaded.

## Dynamic driver-seat chase probe (run012)

The probe's final phase now reads `seat0_entry` instead of treating the vehicle center as the boarding point. After the BALSA clears the interaction area, CONDUC issues a move toward the current driver seat, retargets a moving seat when the target drifts, and presses `X` only within 82 units. Three unit tests cover approaching the current seat, retargeting while moving, and the boarding gate; the full suite now passes 35 tests.

The live run012 reached the chase phase too late. CONDUC was still taking fire while following the fixed waypoint: the trace went from 100 HP to 40 HP before the BALSA-clear phase, then to 10 HP as the chase order began, and to 0 HP on the next observation. The seat distance was 476.7 at chase start and 492.9 at death. This validates that the new gate prevents an early invalid boarding attempt, but does not solve the ferry timing or survival problem. Mission 0001 remains incomplete.

Next work should test an earlier reachable shoreline/intercept point and reduce the time before CONDUC leaves the landing area. Ruzu speed-limit config values did not change the observed frame-counter rate, so they are not a useful control for this experiment.

## Integrated title-to-mission run (run014)

The same-session policy reached mission 0001 after retrying the mission-selection transition. During the ferry crossing, CONDUC remained at 100 HP. After disembarking near `(1194, 1279)`, the policy directed him to `(1155, 1128)`, which is behind the next authored truck waypoint `(1474, 1449)`. The truck was still near its initial `(2050, 1950)` position when the ferry landed. CONDUC reached the old waypoint while the truck was still hundreds of units away, lost health under fire, and died before capture. The final state was 0 HP with the driver-seat entry 472.4 units away.

The policy also attempted to order LANCHERO/BALSA back toward the south bank while CONDUC walked. This action had high input latency in the trace and the ferry remained near the landing; the run does not show a successful clearance. The next local experiment therefore stages CONDUC at the earlier truck waypoint `(1474, 1449)` and removes the BALSA return/clear order. This is a hypothesis based on run014 telemetry, not a live-validated fix. The updated policy passes all 38 unit tests; mission 0001 remains incomplete until a new live run captures CAMION.

## Dynamic intercept activation and live capture (run015–run016)

Run015 tested the earlier staging point but still failed: CONDUC reached the truck route while the static movement command remained active. At about 100 map-scaled units, the truck was already on the waypoint, but `c.moving` remained true and the policy kept waiting for the route order to finish. The truck then left the waypoint faster than CONDUC could catch it. CONDUC died at 0 HP before boarding.

The policy now switches from the staging route to dynamic seat interception as soon as CAMION is inside the loaded map and within 280 map-scaled units, even if CONDUC is still marked as moving. It retargets the normal SDL move order to the current truck/seat location and preserves the 82-unit boarding gate. All 39 unit tests pass.

Run016 passed the live CAMION-capture probe in the isolated Ruzu profile: GamePilot started mission 0001 from the title, ferried CONDUC, moved toward the earlier waypoint, switched to dynamic interception, and observed CONDUC aboard CAMION at step 222 after 21 actions. CONDUC had 10 HP. The state showed `CONDUC.boarded_vehicle=3` and `CAMION.vehicle_driver=16`. This confirms the truck-capture subgoal through ordinary SDL inputs and the opt-in telemetry bridge. It does not complete mission 0001: the policy stopped immediately after capturing the truck; explosives, extraction, survivors, repeatability, and Switch hardware remain unverified. The test process used its own run016 NAND/SDMC profile and was stopped after capture; the pre-existing Ruzu PID 14240 remained untouched.

## Integrated GamePilot mission attempt (run017–run018)

Run017 exercised the full mission policy from the title screen. It reached the CAMION approach but stalled because the policy waited for CONDUC's `moving` flag to clear after he was already inside the 82-unit boarding gate. CONDUC was eventually killed; the run ended with `mission failed: required actor down: CONDUC`.

The policy was changed to send the normal `X` boarding input whenever the observed seat distance is within 82 units, regardless of the stale movement flag. All 41 GamePilot unit tests pass after this change. Run018 then confirmed CAMION capture through live state (`CONDUC.boarded_vehicle=3`, `CAMION.vehicle_driver=16`). It did not complete the mission: the full policy sent LANCHERO/BALSA back toward the south bank to retrieve ARTIFIC; LANCHERO was killed by hostile fire before the next objective. Run018 ended with `mission failed: required actor down: LANCHERO`. The existing safe-retrieval plan is not ready to claim mission completion and needs a safer order after the capture.

Both were isolated Ruzu runs using the same test NRO and disposable per-run NAND/SDMC profiles. The already-running user Ruzu instance was left untouched. The raw emulator logs and save data remain local.

