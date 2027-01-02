# Commandos mission 0001 GamePilot run 049

Date: 2027-01-02

## Scope

Run 049 used a clean, isolated Ruzu profile and the local native Commandos bridge. It does not verify behavior on Nintendo Switch hardware.

## Result

The ferry transfer succeeded and CONDUC moved toward the stationary CAMION. The policy exercised defensive attacks against nearby hostile units, but hostile fire reduced CONDUC from 100 HP to 70, then 40, then 0. The run ended at step 156 after 65 actions, about 246 seconds into the session. At the last live observation, CONDUC was approximately 805.5 world units from the driver's seat entry. CAMION was not captured and DEPOSITO remained incomplete.

The same-attacker focus change therefore did not keep CONDUC alive long enough to reach the truck. The local suite had passed 54 tests before this live run; the result here is a runtime failure, not a test-suite failure.

## Next work

Investigate why defensive attacks do not suppress incoming damage quickly enough. Improve the mission policy's approach and threat prioritization, then rerun from a clean profile. Truck capture, DEPOSITO, extraction, full mission completion, and Switch hardware remain unverified.
