# Commandos mission 0001: GamePilot live runs 019–026

## Status

The policy now handles the title-to-mission flow, ferries CONDUC, captures CAMION through ordinary SDL input, and attempts the explosive and extraction objectives. The full mission is still incomplete. The latest fixed-seed run (026) captured the truck and issued its exit order, but hostile fire killed CONDUC before the run reached mission completion; DEPOSITO was not completed. These results are evidence from one emulator setup, not a claim of reliable or Switch-hardware completion.

The local GamePilot suite passes 44 unit tests. Those tests cover policy decisions and adapter behavior; they do not prove the whole mission succeeds live.

## Run results

| Run | Result |
| --- | --- |
| 019 | CONDUC died under patrol fire during the truck approach; no full mission. |
| 020 | CAMION capture was observed, but CONDUC and the truck were lost soon after. |
| 021 | Reached DEPOSITO and completed its explosive objective; LANCHERO died during the objective sequence. |
| 022 | Confirmed bomb planting and DEPOSITO completion; the overall mission still failed after LANCHERO died. |
| 023–024 | Early CONDUC/CAMION losses; did not reach the explosive objective. |
| 025 | Fixed-seed run kept CONDUC and LANCHERO alive through truck capture and the exit order; ARTIFIC died during the long ferry leg before reaching DEPOSITO. |
| 026 | Fixed-seed run captured CAMION and issued its exit order. CONDUC took hostile fire and died before ARTIFIC could be retrieved; DEPOSITO remained incomplete. |

Run-to-run variation remains significant. Capturing the truck and placing the bomb have each been observed, but no GamePilot run has completed the full mission with all required survivors.

## Changes represented in the published policy

- Selects an actor before sending interaction keys and avoids repeated menu/input actions.
- Stages and intercepts the moving truck using live driver-seat telemetry, then boards inside a distance gate.
- Sends the captured truck toward the authored exit.
- Brings ARTIFIC to DEPOSITO and positions the cursor at ARTIFIC before using the normal bomb key, matching the engine's interaction-distance rule.
- Waits for the planting state before returning BALSA and keeps ARTIFIC still through the planting animation.
- Detects required-actor deaths and reports a failed run instead of waiting indefinitely.

## Validation and limits

Command used for the local unit suite:

```powershell
python -m unittest discover -s tests
```

Result: 44 tests passed. Live tests ran in isolated Ruzu profiles. Raw emulator logs, save data, and local profile files are not included in this repository. The test NRO uses an opt-in diagnostic bridge in the native port. This policy has not completed mission 0001, has not been shown repeatable, and has not been validated on Switch hardware.
