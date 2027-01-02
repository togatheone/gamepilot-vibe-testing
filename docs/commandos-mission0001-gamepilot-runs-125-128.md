# Commandos mission 0001 — GamePilot runs 125–128

Date: 2027-01-02  
Local GamePilot suite: **84 tests passing**

## Changes tested locally

- Added an opt-in `fast_click` action to the Commandos SDMC adapter. The native bridge interprets it as an SDL double-click, which invokes the game's fast vehicle order.
- The mission policy now uses fast vehicle orders for ferry and truck routes where the normal order was too slow.
- A resumed run recognizes CAMION already at the truck warmup waypoint and does not wait forever for a zero-distance move.
- Added adapter and mission-policy regression tests for these cases.

## Live Ruzu evidence

| Run | Result |
| --- | --- |
| 125 | Started the fast-ferry iteration from a clean mission. |
| 126 | Fast ferry rendezvous worked: CONDUC captured CAMION. The run later used its step budget while BALSA returned for ARTIFIC. |
| 127 | Reproduced a resume-policy stall when CAMION was already at its waypoint. This led to the zero-distance recovery fix. |
| 128 | Resumed successfully; ARTIFIC planted the DEPOSITO charge, and CAMION plus CONDUC reached the extraction marker. ARTIFIC was killed by patrol fire after disembarking from BALSA, so mission 0001 did not clear. |

The current policy includes an unvalidated follow-up attempt to bring surviving ferry passengers to the exact exit marker after CAMION extracts. It needs a clean run before its behavior can be treated as confirmed.

## Current status

The automation is a functional, game-specific prototype: it reads structured mission state, issues ordinary in-game SDL actions through an opt-in diagnostic bridge, and keeps a compact trace for each decision. The adapter and policy regression suite passes **84 tests**. In live emulation it has captured CAMION and completed DEPOSITO, but it has not completed mission 0001. The next acceptance run should start from a clean profile and verify the ferry passenger extraction sequence under active patrols.

This report and the GamePilot adapter/policy contain no Commandos game assets. The generated Switch NRO and ROMFS remain local and are not part of this repository upload.

