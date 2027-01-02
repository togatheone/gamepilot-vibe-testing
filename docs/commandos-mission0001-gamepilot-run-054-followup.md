# Commandos mission 0001: GamePilot run 054 and follow-up

## Outcome

Run 054 reached the authored ferry rendezvous near `(1155, 1128)` with CONDUC still aboard BALSA. It then stalled in a loop of defensive attack and hold actions; it did not disembark, capture CAMION, or complete the mission. The live trace also reported BALSA at `(0, 0)` because the adapter selected a duplicate dummy vehicle record instead of the live BALSA record near LANCHERO.

## Follow-up changes

- Mission policy now suppresses CONDUC evasion and defensive attacks while he is aboard BALSA, allowing the ferry disembark action to proceed.
- Adapter trace resolution now selects the BALSA record closest to LANCHERO when duplicate BALSA entries occur, matching the policy's existing actor resolution.
- Added a regression test for duplicate BALSA trace records.

## Verification

`python -m unittest discover -s tests` passed: 61 tests, including a regression test that confirms hostile fire does not prevent CONDUC from disembarking BALSA. The live emulator run 054 predates these follow-up changes, so the fix still needs a fresh Ruzu run. No full mission completion is claimed.


