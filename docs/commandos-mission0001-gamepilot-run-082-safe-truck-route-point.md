# GamePilot Commandos Mission 0001 — run 082

Date: 2027-01-02

## Change under evaluation

The policy's first CAMION drive order now targets `(960, 800)`, the interior waypoint used by the native truck-route diagnostic. `TRUCK_FERRY_DOCK` remains the ferry rendezvous and later truck approach. This replaces the earlier warm-up order to the ferry dock, which repeatedly coincided with CONDUC being dropped from the truck before movement was observed.

## Verification

- Policy unit suite: **76 tests passed**.
- Run 082 used a fresh isolated Ruzu profile (`run-009`); the user's original Ruzu process was not used.
- The runner timed out waiting for acknowledgement of bridge command 4 before it could enter the mission policy loop (`Command 4 was not acknowledged by Commandos`). The log ended at step 36 while its last parsed screen was `mission_select`.
- The emulator later wrote live mission state after the runner had exited, so this run provides no controlled evidence about the new CAMION waypoint.

## Result

The route-point change is unit-tested but **not yet validated in a live GamePilot run**. Mission 0001 completion remains unverified. The next blocker is the bridge/runner acknowledgement timeout during menu startup; after resolving that, repeat the isolated run and confirm CAMION displacement and CONDUC remaining aboard.

