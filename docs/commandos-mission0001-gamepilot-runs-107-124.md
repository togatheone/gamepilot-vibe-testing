# Commandos mission 0001 — GamePilot runs 107–124

Date: 2027-01-02  
Current local suite: **72 tests passing**

## Runs and evidence

| Runs | Setup or change | Result |
| --- | --- | --- |
| 107, 110, 113, 114 | Menu-start and pause recovery using the earlier one-shot helper | Ruzu occasionally held the menu transition or stale telemetry; attempts timed out or spent their step budget waiting. |
| 108, 111, 115, 117, 119, 121, 123 | Startup helper and timeout adjustments | The helper reached mission 0001. Current-build startup needed longer state and command timeouts because Ruzu acknowledged key input slowly. |
| 109 | Repeated critical CONDUC evasion, before navmesh-based retreat | CONDUC died on the truck approach at 10 HP. |
| 112 | Repeat evasion allowed at 50 HP | CONDUC died while following the truck approach at 10 HP. |
| 116 | Tried to resume a profile whose required actor was already dead | Immediate mission failure; no clean gameplay was counted. |
| 118 | Test against the current source build before correcting retreat handling | The adapter stopped on “did not center the map on the target”; the command trace showed the failure before a route action. |
| 120 | Current source NRO with reachable-route probing for critical retreat | The navmesh found routes, but CONDUC died under the patrols while moving to the chosen point. The selected retreat was about 128 units from the initial position. |
| 122 | Kept the retreat active while awaiting navmesh results | CONDUC reached the retreat point but was hit again and died before capturing CAMION. |
| 124 | Increased retreat distance below 50 HP and counted only completed moves against the retreat limit | The ferry reached the planned landing after CAMION had already passed it. CAMION was still alive and `extracted=false` at step 144, then was destroyed at step 145 before CONDUC could board. |

## Changes now in the package

- The truck stays on its verified interior route until DEPOSITO is complete.
- Critical CONDUC retreat uses navmesh-probed reachable destinations and continues while a path response or retreat movement is pending.
- The retreat target moves farther from the fight when CONDUC is at 50 HP or below. A path probe no longer consumes one of the limited completed-retreat moves.
- The mission starter retries menu input until the expected screen transition is observed, allows a longer telemetry startup window, and retries Escape while a pause menu remains open.
- Added regression coverage for the retreat state and mission startup/retry behavior.

## Current status

The policy and helper suite passes 72 tests. Live testing still has not cleared mission 0001. The latest telemetry does not show CAMION incorrectly extracted at mission start: run 124 begins with `extracted=false`, and the flag remains false while the truck follows its route. The immediate failure is timing: at step 139 CONDUC is still aboard BALSA near `(1193, 1286)` while CAMION is already near `(740, 896)`; at step 145 CAMION is dead. Runs 120 and 122 separately show that CONDUC's exposed approach is also not survivable. The next change must get CONDUC off the ferry earlier and move the rendezvous ahead of the truck, then re-test from a clean mission.
