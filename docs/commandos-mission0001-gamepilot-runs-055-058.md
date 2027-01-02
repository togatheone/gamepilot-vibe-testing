# Commandos mission 0001: live GamePilot follow-up (runs 055–058)

Date: 2027-01-02

## Result

The GamePilot policy now resumes from live vehicle telemetry, drives the captured CAMION with normal in-game move orders, and gives vehicle control priority over combat while CONDUC is seated. The local regression suite passes **66 tests**.

Run 058 completed the DEPOSITO explosive objective and transported ARTIFIC back toward CAMION. It did **not** complete the mission successfully. The native runtime's terminal observation set both `complete=true` and `failed=true`; COMANDO, FRANCOT, ARTIFIC, CONDUC, and other commandos were dead by then. In the native runtime, `failed` is authoritative when both flags are set. The GamePilot originally reported a false success because it checked `complete` first. That precedence is fixed and covered by a regression test.

## Findings and changes

- Run 055 (90 seconds, 589 steps, 112 actions) exposed a loop: the driver repeatedly selected nearby hostile targets and held fire while seated in CAMION.
- Run 056 (stopped at 46 seconds, 163 steps, 52 actions) confirmed the first correction depended on in-memory capture state. A fresh GamePilot process has no such state, so vehicle priority now derives from live driver and boarding telemetry.
- The driver route no longer uses pedestrian navmesh probes. The live bridge returned all nine foot-route probes as unreachable while CONDUC was seated, while a normal vehicle move order was accepted.
- When the truck is already within 180 map units of the authored exit, the policy accepts that route leg as reached instead of waiting for movement that is no longer needed.
- Run 057 resumed and reached `BALSA returning for ARTIFIC` after 349 decisions and 12 actions; the 45-second time budget expired.
- Run 058 continued from that live state for 421 decisions and 21 actions. It planted the DEPOSITO charge and ferried ARTIFIC back toward CAMION, but hostile fire killed the commandos and the native runtime ended in failure. Objective completion alone is not mission success.

## Verification

```text
python -m unittest discover -s tests
Ran 66 tests
OK
```

The next live objective is a clean restart and a complete mission run that keeps every required commando alive through the extraction condition. The current run is evidence of objective and ferry behavior, not successful mission completion.

## Artifacts

- Updated policy: `examples/commandos-mission0001-policy.py`
- Regression tests: `tests/test_commandos_mission0001_policy.py`
- Live evidence logs are retained locally in the project `runs/` directory and are not published because they contain verbose live telemetry.

