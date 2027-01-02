# Commandos mission 0001 GamePilot runs 039–042

Date: 2027-01-01

## Scope

These are experimental live runs against the local Commandos native-port bridge in Ruzu. They are not Switch hardware results. The goal was to intercept CAMION, ferry the commandos, complete DEPOSITO, and extract.

## Changes exercised

- Added route-probe support for a boarded driver and for vehicle navigation in the native bridge.
- Updated the mission policy to probe reachable ferry landings and truck routes, return ARTIFIC to BALSA after planting the bomb, and clear the truck dock before the ferry's next trip.
- Added a regression test for route probing while CONDUC is aboard BALSA as its driver.

## Results

- Runs 039–041 did not complete the mission. The truck interception and ferry timing remained unreliable; the agent either waited for a reachable landing, arrived after the moving truck had passed, or could not secure the objective and extraction sequence.
- Run 042 advanced farther along the experiment: the truck reached the planned intercept point and continued toward the objective area while the ferry landing probe returned route candidates. DEPOSITO was still incomplete when the policy stopped.
- Run 042 ended with exit code 2 and the adapter message `World target is outside the map or map size is unavailable`. Treat this as a policy/runtime error, not a mission failure signal from the game.
- Local automated suite: **48 tests passed**.
- Full mission completion and Nintendo Switch hardware behavior remain unverified.

## Next work

Trace the out-of-map target that reaches `move_to`, reject or clamp invalid world coordinates before dispatch, and make ferry route probing consume one completed batch before issuing another. Then repeat the clean-profile live run and verify objective completion and extraction independently.
