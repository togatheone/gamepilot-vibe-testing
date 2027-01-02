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

`examples/commandos-mission0001-policy.py` is an experimental first policy for mission 0001. It uses authored waypoints to intercept CAMION, probes nearby navmesh routes to reduce hostile exposure, ferries ARTIFIC to DEPOSITO, places the charge, and plans extraction using ordinary SDL inputs. The local suite has 38 tests across the two mission 0001 policies and adapter, covering transitions, vehicle telemetry, restart recovery, and fatal-state reporting. `commandos-mission0001-boat-capture-probe.py` separately tests a BALSA–CAMION rendezvous using the port's observed landing point and foot waypoint. In recent live Ruzu runs, CONDUC crossed the river but arrived after the truck had passed; patrols killed him. GamePilot has not completed mission 0001.

The trace now records CAMION's angle, the world-space entry point for seat 0, and CONDUC's current distance to that seat. In Ruzu runs 008 and 009, the distance grew as the truck advanced and the capture still failed. In run 012, the probe chased the moving seat, but CONDUC reached that phase with 10 HP and died on the next observation, 492.9 units from the seat. Run 014 tested menu-to-mission startup in one policy session: the retry logic reached the mission, but CONDUC later died at 10 HP while the truck seat was still 754.2 units away. A separate earlier native diagnostic that reported a capture assigned routes directly inside the game harness; it is not evidence that normal player inputs or GamePilot captured the truck. Based on run 014, the local probe now stages CONDUC at the earlier truck waypoint (1474, 1449) and skips the slow BALSA return order. This is a hypothesis; its live retest is pending.

## Included examples

- `plugin-demo.py`: minimal local policy contract.
- `grid-collect-game.py`: a small self-contained game with a key and an exit.
- `commandos-mission0000-policy.py` and `commandos-sdmc-adapter.py`: a real-game integration example for one specific port.
- `commandos-mission0001-policy.py`: experimental mission strategy, not yet validated in a full emulator run.
- `commandos-mission0001-boat-capture-probe.py`: experimental BALSA–CAMION interception probe; live test still fails.
- `template.json`: starter visual plan.
- `authoring-checklist.pt-BR.md`: policy authoring checklist.

The grid example completes in 13 steps. It demonstrates the policy contract in a self-contained game; it is not evidence of compatibility with another external game.

## Limits

The visual adapter uses local image matching and desktop input. Plugin mode depends on the game-specific adapter and interfaces. Commandos has been validated with the native port bridge; this package has not yet been validated against a second external game.

