# Commandos mission 0001 — GamePilot runs 096–097

Date: 2027-01-02  
Runtime: native Commandos bridge in an isolated Ruzu profile (`run-023`)  
Build: `build-gamepilot-exit-fix-2027-01-02/commandos-native.nro`

## Run 096: live play

GamePilot drove the mission through the DEPOSITO objective and the extraction phase. The native state at the end showed `DEPOSITO.completed=true` and `OBJECTIVES COMPLETE - PRESS X TO EXIT`. COMANDO, FRANCOT, and ARTIFIC were extracted. LANCHERO and CONDUC were dead, and CAMION was destroyed. The runner kept polling because the policy treated the HUD prompt as pending even though the required team had already reached a terminal state; the run was stopped after 5,201 decisions.

This is a mission failure, not a full clear. The native `complete` and `failed` flags were both false in the captured final state, so relying on those flags alone would leave the agent stuck indefinitely.

## Run 097: terminal-state check

The policy now checks required commandos at the objective-complete prompt. Any dead commando makes the run a failure; success requires every living commando to be extracted. Replaying the saved final state returned `failure` in one decision with the summary `mission 0001 extraction blocked by a dead commando`.

The mission policy test module passes **64 tests**. Run 097 validates terminal-state classification against the saved state; it does not represent a second full playthrough.

## Changes

- Added the per-actor `extracted` flag to compact adapter traces.
- Added explicit terminal classification after objective completion, preventing an infinite no-action loop.
- Added regression coverage for successful extraction and required-commando death.
- Kept the active-hostile outcome visible as a failure so progress reporting does not overstate completion.

## Next work

Improve survival on the final truck and ferry approaches, then run the entire mission again from a clean profile. Acceptance requires the native runtime to report mission completion with required commandos alive; a terminal policy classification alone is not a mission clear.

