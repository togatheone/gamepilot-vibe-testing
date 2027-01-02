# GamePilot Commandos mission 0001: run 074 and crawl acknowledgement

Date: 2027-01-02

## Run 074

- Runtime: isolated Ruzu profile with the diagnostic native GamePilot bridge.
- Result: failure after 338 decisions and 27 actions (about 53.7 seconds).
- CONDUC disembarked at `(1191.7, 1259.7)`. The policy sent the crawl key at step 332, but telemetry still reported `crawling=false` at step 333. At step 334 it reported `crawling=true`, after CONDUC had already fallen from 100 to 40 HP. He died at the same position. A nearby pistol guard was 129 telemetry units away.
- This run did not complete the mission. It exposed a command/observation timing gap: the policy could continue to route work while waiting for a posture key's cooldown, before the engine confirmed crawling.

## Policy change

CONDUC now waits on every decision until crawling is visible in telemetry. If the crawl key is still in its reissue cooldown, the policy returns no action and does not start a route probe or movement. ARTIFIC uses the same confirmation gate before bomb cursor placement or planting.

## Verification

- Full local GamePilot test suite: 73 tests passed.
- Live Ruzu verification of this change: pending. The run 074 failure is still the latest live result; the new gate has not yet been shown to complete the ferry landing safely.
- This emulator result does not establish a physical Nintendo Switch pass.

