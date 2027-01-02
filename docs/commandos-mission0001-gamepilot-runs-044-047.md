# Commandos mission 0001 GamePilot runs 044–047

Date: 2027-01-02

## Scope

These experimental runs used isolated Ruzu profiles with the local Commandos bridge. They do not verify the Nintendo Switch hardware build.

## Findings

- Run 044 exposed a no-op route choice: a reachable point at the actor's current position beat candidates that made progress toward the landing.
- Run 045 confirmed the ferry could reach the north bank, but a stationary CAMION left CONDUC exposed. The new fallback started an approach to the live driver seat, but direct movement did not avoid hostile fire.
- Run 046 exposed a second stall: Commandos kept an actor marked as moving after its position stopped changing. A three-second no-progress detector issued a fresh route probe and found movement again.
- Run 047 exercised the route-progress filter and stuck recovery. CONDUC advanced toward the stationary truck, but hostile guards kept attacking and killed him before capture. The latest local change asks CONDUC to attack nearby hostiles already targeting him; that response has unit coverage but has not yet been validated live.

## Verification

- Local automated suite: **53 tests passed**.
- DEPOSITO was not completed in these runs.
- Full mission completion and Switch hardware remain unverified.

## Next work

Run the defensive policy from a clean profile, confirm that CONDUC can suppress nearby attackers without being killed, then verify truck capture, DEPOSITO, and extraction in one continuous run.
