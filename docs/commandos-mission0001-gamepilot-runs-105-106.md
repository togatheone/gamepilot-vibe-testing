# Commandos mission 0001 — GamePilot runs 105–106

Date: 2027-01-02  
Policy tests before live validation: **69 passing**

## Results

| Run | Setup or change | Observed result |
| --- | --- | --- |
| 105 | First launch using a newly created Ruzu profile | The profile initially had no writable SDMC directory. The agent stopped before gameplay because telemetry was stale and a queued menu command was not acknowledged. No mission result was counted. |
| 106 | Isolated profile after correcting the SDMC path; test of the fresh mission start and staged-truck policy | The mission started and the agent ferried CONDUC toward CAMION. CONDUC reached 10 HP during the approach and died before truck capture; DEPOSITO was not completed. The telemetry showed CAMION as extracted at `(754, 692)` from the early observations, so the intended post-capture staging behavior was not exercised. |

## Policy change under test

After the truck's verified interior-road warmup, the policy now leaves it staged until DEPOSITO reports complete. It then starts the route to the guarded extraction point. This is meant to reduce the time CONDUC spends near the exit patrols while ARTIFIC is carrying out the timed objective.

The change has regression coverage for the staged state, and the local policy suite passes 69 tests. Run 106 is not live validation of the change because CONDUC died before CAMION capture.

## Next work

Resolve the fresh-profile CAMION state and protect CONDUC on the ferry-to-truck approach. Then run a clean mission to evaluate the staged-truck behavior. Mission 0001 remains uncleared by GamePilot.

