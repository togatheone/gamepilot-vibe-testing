# Commandos mission 0001: live GamePilot follow-up (runs 055–057)

Date: 2027-01-02

## Result

The GamePilot policy now resumes an already-running mission from telemetry, drives the captured CAMION with normal in-game movement orders, and gives vehicle control priority over combat while CONDUC is seated. The local regression suite passes: **65 tests**.

Run 057 reached the live state summary `BALSA returning for ARTIFIC` after 349 decisions and 12 actions. Its 45-second time budget expired before mission completion. This is progress through the truck and ferry sequence, not a completed mission.

## Findings and changes

- Run 055 (90 seconds, 589 steps, 112 actions) exposed a loop: the driver repeatedly selected nearby hostile targets and held fire while seated in CAMION.
- Run 056 (stopped at 46 seconds, 163 steps, 52 actions) confirmed the first correction depended on in-memory capture state. A fresh GamePilot process has no such state, so vehicle priority now derives from live driver and boarding telemetry.
- The driver route no longer uses pedestrian navmesh probes. The live bridge returned all nine foot-route probes as unreachable while CONDUC was seated, while a normal vehicle move order was accepted.
- When the truck is already within 180 map units of the authored exit, the policy accepts that route leg as reached instead of waiting for movement that is no longer needed.
- Run 057 resumed cleanly: five actor selections, six move orders, one key action, then ferry return for ARTIFIC. It stopped only because its configured 45-second budget expired.

## Verification

```text
python -m unittest discover -s tests
Ran 65 tests
OK
```

The mission is **not yet complete**. The next live run should continue the ferry transfer, have ARTIFIC plant the DEPOSITO bomb, and move the remaining commandos toward extraction. A longer time budget or checkpointed run is needed to validate that sequence end to end.

## Artifacts

- Updated policy: `examples/commandos-mission0001-policy.py`
- Regression tests: `tests/test_commandos_mission0001_policy.py`
- Live evidence logs are retained locally in the project `runs/` directory and are not published because they contain verbose live telemetry.

