# Commandos mission 0001 — GamePilot runs 098–104

Date: 2027-01-02  
Runtime: native bridge with isolated Ruzu profiles  
Latest policy test module: **68 tests passing**

## Results

| Run | Change under test | Observed result |
| --- | --- | --- |
| 098 | Prioritize CONDUC at extraction | ARTIFIC died at the DEPOSITO approach before the objective completed. |
| 099 | Attack nearby enemies before planting | CONDUC and CAMION died during the truck capture route. |
| 100 | One emergency CONDUC retreat at critical health | CONDUC survived longer; ARTIFIC died before the objective completed. |
| 101 | Critical-health ARTIFIC retreat | DEPOSITO completed, but ARTIFIC died during extraction. |
| 102 | Reused a profile left at a failed result | Immediate terminal-state failure; no gameplay was counted. |
| 103 | Fresh profile and parallel exit orders | DEPOSITO completed and CONDUC was extracted. LANCHERO died at the guarded truck exit; CAMION was destroyed. |
| 104 | Fresh profile and ferry retreat plan | DEPOSITO completed, but CONDUC died before the extraction policy could run. The ferry retreat was therefore not exercised. |

## Changes made

- Reordered extraction to save CONDUC before the slower foot routes.
- Added a bounded critical-health retreat for CONDUC and ARTIFIC.
- Let actors continue moving to exits in parallel rather than waiting for each route to finish.
- Started a ferry route that returns ARTIFIC and LANCHERO to the south bank before they cross the heavily guarded truck exit.
- Added regression tests for critical retreat, parallel exit orders, and the south-bank ferry state transition.

## What this establishes

The GamePilot can launch from a fresh profile, capture CAMION, deliver ARTIFIC to DEPOSITO, complete the objective, and extract CONDUC in a live run. It has not cleared mission 0001. Active patrols at the truck exit can kill a commando before or during extraction. Run 104 did not validate the new ferry retreat because CONDUC was already dead when the objective-complete prompt appeared.

## Next work

Keep the truck driver away from the patrol cluster during the timed bomb sequence, then move the surviving squad to the south-bank foot exit. Verify that route with another fresh profile and require the native mission-complete state for acceptance.

