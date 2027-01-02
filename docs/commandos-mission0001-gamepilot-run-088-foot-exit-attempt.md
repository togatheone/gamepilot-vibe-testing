# Commandos mission 0001: GamePilot run 088

## Result

**Mission not completed.** GamePilot failed during the live run because CONDUC was killed while approaching CAMION. The mission exit behavior added for this iteration was not reached, so it remains unverified.

## What the run showed

- The isolated Ruzu profile started mission 0001 and GamePilot issued route and defense actions.
- CONDUC reached 40 HP during the approach and then took additional damage while moving toward CAMION's driver seat.
- CONDUC died at step 435; the runner returned `failure` at step 436 with `required actor down: CONDUC`.
- DEPOSITO was not completed in this run.
- This run does not validate full mission completion or the objective-complete exit prompt behavior.

## Policy change under evaluation

When the game reports `OBJECTIVES COMPLETE - PRESS X TO EXIT`, the policy now routes a surviving COMANDO on foot to the mission exit after CAMION reaches its exact exit point. Earlier run 087 reached the objective-complete prompt and brought CAMION to the exit, but its prior exit logic stayed on LANCHERO aboard BALSA. Run 088 did not get far enough to test the new COMANDO behavior.

## Next work

Improve CONDUC's survival during the exposed approach to CAMION, then repeat the isolated run and verify the entire mission through the game's `complete` telemetry. Keep failed and partial runs in the report history; do not count them as a completed mission.

## Evidence

- Runner log: `runs/gamepilot-run-088-foot-commando-exit.jsonl` (local, not committed; includes full per-step game telemetry).
- Automated policy suite before this live run: 82 tests passed.

