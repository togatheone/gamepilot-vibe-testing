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

`examples/commandos-mission0001-policy.py` is an experimental GamePilot policy for mission 0001. It plans ferry transport, truck capture, the explosive objective, and extraction. The local suite passes 54 tests. Runs 044–047 improved ferry route selection and recovered from blocked movement. Run 048 exercised defensive fire; run 049 tested persistent attacker focus, but CONDUC died at step 156 before truck capture. The policy now prioritizes active machine-gun threats; the 55-test suite passes, but this adjustment still needs live verification. DEPOSITO, full mission completion, and Switch hardware remain unverified. See the [run 049 report](docs/commandos-mission0001-gamepilot-run-049.md), [run 048 report](docs/commandos-mission0001-gamepilot-run-048.md), and [runs 044–047](docs/commandos-mission0001-gamepilot-runs-044-047.md).

## Included examples

- `plugin-demo.py`: minimal local policy contract.
- `grid-collect-game.py`: a small self-contained game with a key and an exit.
- `commandos-mission0000-policy.py` and `commandos-sdmc-adapter.py`: a real-game integration example for one specific port.
- `commandos-mission0001-policy.py`: experimental mission strategy; live truck capture and bomb planting are verified separately, while full-mission completion remains unverified.
- `template.json`: starter visual plan.
- `authoring-checklist.pt-BR.md`: policy authoring checklist.

The grid example completes in 13 steps. It demonstrates the policy contract in a self-contained game; it is not evidence of compatibility with another external game.

## Limits

The visual adapter uses local image matching and desktop input. Plugin mode depends on the game-specific adapter and interfaces. Commandos has been validated with the native port bridge; this package has not yet been validated against a second external game.

