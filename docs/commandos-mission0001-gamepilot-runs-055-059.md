# Commandos mission 0001: live GamePilot follow-up (runs 055–059)

Date: 2027-01-02

## Current result

The policy resumes from live vehicle telemetry, uses ordinary in-game movement orders, and gives vehicle control priority over combat while CONDUC is seated. The regression suite passes **66 tests**. No live run has yet completed mission 0001 successfully.

## Run findings

- **055** — 90 seconds, 589 decisions, 112 actions. The driver repeatedly selected nearby hostile targets and held fire while seated in CAMION.
- **056** — stopped at 46 seconds, 163 decisions, 52 actions. Confirmed that vehicle priority cannot depend on in-memory capture state; a fresh process needs to infer control from live driver telemetry.
- **057** — 45-second budget expired after 349 decisions and 12 actions. Reached the `BALSA returning for ARTIFIC` phase.
- **058** — 421 decisions and 21 actions. Planted the DEPOSITO charge and ferried ARTIFIC toward CAMION, but native telemetry ended with both `complete=true` and `failed=true` after the commandos died. The policy had checked `complete` first and falsely reported success. It now checks failure first; a regression test covers the conflicting flags.
- **059** — started fresh from mission selection with all five commandos alive. Reached and captured CAMION. After the first truck movement order, telemetry showed CONDUC outside the vehicle and CAMION stationary near `(1185,1159)`. Reboarding orders repeated under hostile fire; GamePilot stopped after 535 decisions and 27 actions with `mission failed: required actor down`.

The latest live blocker is truck control after capture. The bridge reports the driver leaving the vehicle after the first movement order, and the stationary truck remains exposed to patrol fire. The mission-flow gate remains open.

## Verification

```text
python -m unittest discover -s tests
Ran 66 tests
OK
```

## Artifacts

- Policy: `examples/commandos-mission0001-policy.py`
- Regression tests: `tests/test_commandos_mission0001_policy.py`
- Live JSONL traces remain local because they contain verbose telemetry.

