# Commandos mission 0001 GamePilot runs 050–053

Date: 2027-01-02

## Scope

These runs used fresh, isolated Ruzu profiles and the local native Commandos telemetry/input bridge. They do not verify behavior on Nintendo Switch hardware.

## Results

| Run | Result |
| --- | --- |
| 050 | Startup command acknowledgement timed out; the emulator later reached mission 0001. A continuation run ended at step 135 after 52 actions, with CONDUC dead before truck capture. |
| 051 | Startup acknowledgement timed out and the emulator later reached mission 0001. The continuation ended at step 136; CONDUC died about 890 units from the driver's seat entry. |
| 052 | The policy used route-probed evasion for distant active fire. CONDUC survived until step 233, but died around 902 units from the driver's seat entry. |
| 053 | Direct evasion and critical-health retreat were enabled. CONDUC survived until step 362 and died around 863 units from the driver's seat entry. |

The later runs survived longer, but did not capture CAMION. Run 053 ended after CONDUC fell from 10 HP to 0 while evading. DEPOSITO remained incomplete.

The local GamePilot suite passes **59 tests**, including high-damage target priority, direct evasion, and critical-health retreat. Passing unit tests do not establish successful mission behavior.

## Next work

Improve threat avoidance so CONDUC can reach CAMION without crossing sustained enemy fire. Reconcile the safe-route choices with the dynamic patrol positions, then rerun from a clean profile. Truck capture, DEPOSITO, extraction, full mission completion, and Switch hardware remain unverified.
