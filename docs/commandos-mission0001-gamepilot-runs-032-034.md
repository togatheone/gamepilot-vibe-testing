# Commandos mission 0001 GamePilot runs 032–034

These are local Ruzu emulator runs through the opt-in native SDL/telemetry bridge. They do not verify behavior on Switch hardware.

## Run 032

- The policy used a two-leg CAMION route and kept CONDUC selected while waiting for the truck route.
- It ferried ARTIFIC to DEPOSITO and the explosive objective completed.
- The mission did not finish: after the bomb, ARTIFIC remained aboard the BALSA on the south bank while the truck and CONDUC were at the extraction area. The run was stopped after the escape plan made no progress.
- This verifies objective progress, not a mission win.

## Run 033

- The driver recovery logic did not prevent CONDUC from leaving the truck during the route order.
- CONDUC died before the mission objective was completed. The run failed.

## Run 034

- This run is not a valid policy evaluation. Its copied emulator save already had CONDUC dead, so GamePilot reported failure on the first observation (one step, zero actions).
- A clean mission-start save is needed for another live attempt.

## Current validation

- `python -m unittest discover -s gamepilot/tests`: 47 tests passed.
- Full mission completion by the mission 0001 policy remains unverified.

