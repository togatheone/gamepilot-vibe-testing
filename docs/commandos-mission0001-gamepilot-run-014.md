# Commandos mission 0001 — GamePilot live follow-up (run 014)

Date: 2027-01-01

## Result

**Failed live acceptance. Mission 0001 was not completed.** This run tested startup from the title screen and a BALSA-to-CAMION capture probe through the native port's opt-in telemetry and SDL input bridge.

The policy started at the title screen and retried menu input until state transitions were observed. It reached the mission in the same GamePilot session. The title/menu and briefing transitions took a long time (the mission-select transition was retried after roughly 57 seconds); this was not a fast or clean startup.

After loading, the policy ordered LANCHERO and CONDUC to board the BALSA and sent the ferry toward the authored landing. At step 636 (policy elapsed time about 133 seconds), CONDUC had 10 HP, was at approximately (1154, 1127), and remained 754.2 map-scaled units from CAMION's driver-seat entry. CONDUC subsequently died before capture. The run ended after 795 steps and 27 actions.

## What is validated

- The 38-test local suite passes, including menu retry, same-session mission startup, dynamic driver-seat telemetry, and a boarding distance gate.
- The bridge exposed live seat-entry coordinates and the adapter parsed them.
- GamePilot can launch this policy at the title and observe its way through to the mission screen in a single session.

## What remains unvalidated or failed

- The policy does not capture CAMION in run 014.
- The current landing/route leaves CONDUC exposed long enough to lose health and die before intercept.
- The actual in-game menu/load timing is slow and differs across recent Ruzu runs; startup needs timing investigation.
- Full mission completion, stable emulator behavior, and hardware execution are unverified.

An older native diagnostic report described a capture after directly assigning routes to actors inside a compile-time game harness. That result is not a player-input run and must not be counted as GamePilot or normal gameplay success.

## Privacy and reproducibility

The emulator profile, save data, and full JSONL trace remain local and are not part of this repository. The published policy expects the separate Commandos port to provide an opt-in bridge under the SDMC path documented by `examples/commandos-sdmc-adapter.py`.
