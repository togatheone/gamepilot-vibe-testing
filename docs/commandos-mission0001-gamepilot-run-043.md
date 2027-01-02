# Commandos mission 0001 GamePilot run 043

Date: 2027-01-02

## Scope

Run 043 used the local Commandos native-port bridge in a separate Ruzu profile. It was an experimental live run, not a Switch hardware test.

## Changes and evidence

- Clamped the nine candidate ferry landing points to the observed map bounds. In the live run, the route batch used valid x coordinates at or below 1828, returned reachable paths, and BALSA carried CONDUC to the north bank.
- Added a policy fallback for a CAMION that remains stationary for more than three seconds: CONDUC now switches from waiting at the predicted crossing to approach the live driver-seat position.
- Added regression coverage for map bounds and the stationary-truck fallback. The local suite passes **50 tests**.

## Result

The ferry transfer succeeded. CAMION stayed at approximately (754, 692) while CONDUC waited at the predicted interception point near (1474, 1449). CONDUC took hostile damage and died before the truck capture; DEPOSITO remained incomplete. The stationary-truck fallback is covered by unit tests, but still needs a fresh live run.

## Next work

Repeat mission 0001 from a clean profile with this policy. Verify that CONDUC follows the live seat when the truck is stationary, then test truck capture, DEPOSITO, and extraction. Full mission completion and Switch hardware remain unverified.
