# Commandos Mission 0001 GamePilot Runs 060–064

Date: 2027-01-02

## Setup

- GamePilot local policy: `examples/commandos-mission0001-policy.py`
- Automated regression suite: 68 tests passed locally.
- Runtime: isolated Ruzu Windows x64 instance with the native port's diagnostic GamePilot bridge enabled.
- Diagnostic NRO SHA-256: `F5B813ADD57F6FFB852061F8765D52948B3E620139DC05A7C88CAF2179EDC7ED`.
- These are emulator observations. They do not establish a physical Nintendo Switch pass.

## Results

| Run | Outcome | Evidence |
| --- | --- | --- |
| 060 | Failed after 45.7 s, 172 decisions | CONDUC died during the ferry-to-truck phase. |
| 061 | Timed out after 151.5 s, 206 decisions | The landing clearance route repeatedly queried navmesh paths and did not make reliable progress. |
| 062 | Failed after 43.3 s, 44 decisions | CONDUC died while clearing the ferry landing under patrol fire. |
| 063 | Failed after 59.3 s, 384 decisions | CONDUC took damage during the exposed walk before the policy toggled crawling. It died before reaching CAMION. |
| 064 | Failed after 71.8 s, 597 decisions | With crawling moved ahead of the first exposed foot movement, CONDUC reached and boarded CAMION; the truck began its route. Both CONDUC and CAMION were destroyed before extraction completed. |

## Change and next blocker

The policy now toggles crawling immediately after CONDUC disembarks and before it asks the navmesh for a route away from BALSA. This changed the live result: run 064 reached the truck and initiated the first extraction route leg. The mission is still not complete. The next blocker is surviving the truck route under hostile fire; the run ends with CONDUC and CAMION dead. Keep the terminal result as failure until the extraction objective is actually observed complete with all required actors alive.

The policy and regression tests are in the repository. Local verification command:

```powershell
python -m unittest discover -s tests
```

