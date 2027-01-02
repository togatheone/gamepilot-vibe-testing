# GamePilot

GamePilot is a local runtime for building, running, and debugging small, repeatable game test agents. It offers a visual flow mode based on screen states and a plugin mode built around a game adapter and a Python policy. A generative AI can help write or review a policy; the policy runs locally without a model call on every frame.

**Languages:** [Português (Brasil)](README.pt-BR.md) · [Español](README.es.md)

## Install

Requires Python 3.11 or later.

```powershell
python -m pip install -e ".[desktop]"
```

## Visual flow

Use this mode for simple menu and screen flows with small image markers:

```powershell
gamepilot init my-game --name "My game" --mode visual
gamepilot check my-game/agent.json
gamepilot run my-game/agent.json --assets my-game/assets --log my-game/runs/first-run.jsonl
gamepilot summarize my-game/runs/first-run.jsonl --output my-game/runs/summary.json
```

Add small, distinct screen crops under `assets/`, then edit the states, actions, timeouts, and success/failure conditions. `gamepilot check` validates a plan before the game is opened. `--dry-run` walks the plan without sending input.

## Game adapter and policy

Use plugin mode when a game exposes an API, telemetry, a debug socket, or an input bridge:

```powershell
gamepilot init my-agent --name "My game" --mode plugin
```

Implement `observe()`, `act(action)`, and `decide(observation, memory)` in `my-agent/agent.py`. Return only facts needed for the decision, such as phase, health, objective, and nearby threats. The policy returns an action, short memory, and a concise summary.

```powershell
gamepilot play my-agent/agent.py --log my-agent/runs/session.jsonl --max-seconds 600
gamepilot summarize my-agent/runs/session.jsonl --output my-agent/runs/summary.json
```

The optional `--checkpoint` preserves policy memory between sessions. It does not pause or restore the game itself.

## Reduce debugging context

When asking an AI to help with a run, share the adapter contract, relevant policy code, and compact failure summary. Keep the full JSONL locally. The summarizer groups repeated actions and trims large route-probe payloads. Its token savings are estimates based on bytes divided by four, not tokenizer counts.

## Commandos example

`examples/commandos-mission0000-policy.py` uses `examples/commandos-sdmc-adapter.py` with an opt-in telemetry and SDL input bridge. A recorded run of mission 0000 completed the radio objective, detonated BARRIL1, and kept COMANDO alive at 10 HP after 1,806 steps and 117 actions. The policy and adapter are examples; they require the separate native port bridge, which is not included here.

The adapter also reads per-actor `planting_bomb` and `extracting` states. Compact traces include ARTIFIC, FRANCOT, CAMION, and every mission objective with completion and interaction flags. These signals support policies for bomb objectives and extraction; the included Commandos policy still covers mission 0000 only.

`examples/commandos-mission0001-policy.py` is an experimental first policy for mission 0001. It uses authored waypoints to intercept CAMION, probes nearby navmesh routes to reduce hostile exposure, ferries ARTIFIC to DEPOSITO, places the charge, and plans extraction using ordinary SDL inputs. Twenty-four unit tests cover its main transitions, including duplicate vehicle telemetry, restart recovery, movement-aware boarding, and fatal-state reporting. Live Ruzu runs ferried CONDUC across the river, but the navmesh returned no reachable truck approach from the landing point and active patrols killed him. The policy now stops with a failure result when a required actor dies; full-mission completion remains unverified.

## Included examples

- `plugin-demo.py`: minimal local policy contract.
- `grid-collect-game.py`: a small self-contained game with a key and an exit.
- `commandos-mission0000-policy.py` and `commandos-sdmc-adapter.py`: a real-game integration example for one specific port.
- `commandos-mission0001-policy.py`: experimental mission strategy, not yet validated in a full emulator run.
- `template.json`: starter visual plan.
- `authoring-checklist.pt-BR.md`: policy authoring checklist.

The grid example completes in 13 steps. It demonstrates the policy contract in a self-contained game; it is not evidence of compatibility with another external game.

## Limits

The visual adapter uses local image matching and desktop input. Plugin mode depends on the game-specific adapter and interfaces. Commandos has been validated with the native port bridge; this package has not yet been validated against a second external game.

## Update: Commandos mission 0001 live run 054

Run 054 reached the ferry rendezvous, but the pilot stalled before disembarking CONDUC and did not complete the mission. We found two causes: defensive actions could take priority while CONDUC was aboard BALSA, and the telemetry trace could select a duplicate dummy BALSA record at `(0, 0)`. The policy now suppresses those defensive orders during the ferry ride, and trace resolution picks the BALSA closest to LANCHERO. A regression test covers the duplicate-record case. The full unit suite passes (61 tests); these follow-up changes still need a fresh live Ruzu run. See [the run 054 report](docs/commandos-mission0001-gamepilot-run-054-followup.md).


## Latest live validation (2027-01-02)

The Commandos mission 0001 policy now resumes from live driver telemetry and keeps truck driving ahead of combat actions while CONDUC is in CAMION. The suite passes **65 tests**. Live run 057 reached `BALSA returning for ARTIFIC` after 349 decisions and 12 actions, then hit its 45-second time budget. The mission is not complete yet. Details: [runs 055–057](docs/commandos-mission0001-gamepilot-runs-055-058.md).

## Latest live validation (2027-01-02)

The Commandos mission 0001 policy now resumes from live driver telemetry and keeps truck driving ahead of combat actions while CONDUC is in CAMION. The suite passes **66 tests**. Run 058 planted the DEPOSITO charge and ferried ARTIFIC toward CAMION, but the native runtime ended with both `complete` and `failed` set after the commandos died; this was a mission failure, not a win. The policy now gives `failed` precedence. Details: [runs 055–058](docs/commandos-mission0001-gamepilot-runs-055-058.md).


## Latest live validation (2027-01-02)

The policy passes **66 tests**, but mission 0001 is not yet complete. A clean live run captured CAMION, then telemetry showed CONDUC outside it and the truck stationary after the first driving order; hostile fire ended the run. The policy now also treats the native `failed` flag as authoritative over a simultaneous `complete` flag. Details: [runs 055–059](docs/commandos-mission0001-gamepilot-runs-055-059.md).



### Latest Mission 0001 live validation

The policy and regression suite now contain 68 passing unit tests. In Ruzu run 064, crawling before the first exposed move let CONDUC reach and board CAMION, and the truck started its extraction route. The run still failed: CONDUC and CAMION were destroyed before extraction completed. Mission 0001 is not yet passed. See the [060–064 run report](docs/commandos-mission0001-gamepilot-runs-060-064.md).


## Latest Mission 0001 GamePilot update (2027-01-02)

The complete local suite passes **73 tests**. Run 074 still failed after 338 decisions: CONDUC took heavy damage between the crawl command and telemetry confirming the stance. The policy now waits for confirmed crawling before route or bomb actions, including while the key command is in its reissue cooldown. This code change has not yet been validated in a new live Ruzu run; mission completion remains unverified. See [the run 074 report](docs/commandos-mission0001-gamepilot-run-074-and-crawl-ack.md).

## Commandos mission 0001 update (2027-01-02)

The experimental GamePilot policy now sends CAMION first to the native diagnostic's interior route waypoint `(960, 800)`. The full local suite passes **76 tests**. Live run 082 could not validate the route because the bridge timed out acknowledging command 4 during menu startup; mission completion remains unverified. [Run 082 details](docs/commandos-mission0001-gamepilot-run-082-safe-truck-route-point.md).

## Live Commandos test — run 083

Run 083 entered mission 0001 but failed during the moving CAMION intercept: hostile fire reduced the truck to 30 HP before CONDUC boarded. The new `(960, 800)` driving waypoint was not reached or validated. The 76-test suite passes. [Run 083 report](docs/commandos-mission0001-gamepilot-run-083-live-intercept-failure.md).


## Live Commandos test — run 088

The policy suite passes **82 tests**. Run 088 failed before the objective: enemy fire killed CONDUC while he approached CAMION, and DEPOSITO was not completed. The updated foot-commando exit handling therefore remains untested in live play. [Run 088 report](docs/commandos-mission0001-gamepilot-run-088-foot-exit-attempt.md).
