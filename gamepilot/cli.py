from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agent import load_plugin, run_policy
from .runner import load_plan, run, summarize_run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gamepilot", description="Run a local, rule-based game test agent.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("init", help="Create a starter agent folder for a game")
    create.add_argument("folder", help="New or existing folder for this game's agent")
    create.add_argument("--name", default="meu-jogo")
    create.add_argument("--mode", choices=("visual", "plugin"), default="visual")
    check = commands.add_parser("check", help="Validate a plan without opening a game")
    check.add_argument("plan")
    execute = commands.add_parser("run", help="Run a plan against the desktop")
    execute.add_argument("plan")
    execute.add_argument("--assets", default=".", help="Folder containing image markers")
    execute.add_argument("--log", default="gamepilot-run.jsonl")
    execute.add_argument("--poll-ms", type=int, default=500)
    execute.add_argument("--dry-run", action="store_true")
    summary = commands.add_parser("summarize", help="Condense a run log for debugging")
    summary.add_argument("log")
    summary.add_argument("--limit", type=int, default=20, help="Maximum states/actions to include")
    summary.add_argument("--output", help="Write compact JSON to this file instead of stdout")
    play = commands.add_parser("play", help="Run a Python policy against a structured game adapter")
    play.add_argument("agent", help="Agent Python file defining create_adapter() and decide()")
    play.add_argument("--log", default="gamepilot-agent-run.jsonl")
    play.add_argument("--poll-ms", type=int, default=250)
    play.add_argument("--max-steps", type=int, default=100000,
                      help="Hard decision cap (default: 100000); max-seconds also applies")
    play.add_argument("--max-seconds", type=float, default=600)
    play.add_argument("--checkpoint", help="Persist policy memory here to resume a later play session")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            folder = Path(args.folder)
            folder.mkdir(parents=True, exist_ok=True)
            if args.mode == "visual":
                assets = folder / "assets"
                assets.mkdir(exist_ok=True)
                plan_path = folder / "agent.json"
                if plan_path.exists():
                    parser.exit(2, f"gamepilot: refusing to overwrite {plan_path}\n")
                starter = {
                    "name": args.name,
                    "start": "observa_inicio",
                    "max_seconds": 300,
                    "max_transitions": 20,
                    "states": {
                        "observa_inicio": {
                            "when": {"image": "home.png"},
                            "actions": [],
                            "timeout_seconds": 30,
                            "on_timeout": "failure"
                        }
                    }
                }
                plan_path.write_text(json.dumps(starter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"Created {plan_path} and {assets}; add a home.png marker, then edit the states.")
            else:
                agent_path = folder / "agent.py"
                if agent_path.exists():
                    parser.exit(2, f"gamepilot: refusing to overwrite {agent_path}\n")
                source = '''"""Game-specific adapter and deterministic policy scaffold."""


class MyGameAdapter:
    def observe(self) -> dict:
        # Return only useful, structured game facts. Do not return full frame dumps.
        return {"phase": "TODO", "health": None}

    def act(self, action: dict) -> None:
        # Map one policy action to the game's API, debug socket, or local input.
        raise NotImplementedError("Connect this adapter to your game")


def create_adapter():
    return MyGameAdapter()


def decide(observation: dict, memory: dict) -> dict:
    # Keep decisions local and deterministic. Use memory for small state only.
    if observation.get("phase") == "won":
        return {"done": "success", "summary": "victory state observed", "memory": memory}
    return {"action": None, "summary": "TODO: decide from observed facts", "memory": memory}
'''
                agent_path.write_text(source, encoding="utf-8")
                print(f"Created {agent_path}; implement observe(), act(), and decide().")
            return 0
        if args.command == "play":
            adapter, decide = load_plugin(args.agent)
            result = run_policy(adapter, decide, max_steps=args.max_steps,
                max_seconds=args.max_seconds, poll_ms=args.poll_ms, log_path=args.log,
                checkpoint_path=args.checkpoint,
                checkpoint_identity=str(Path(args.agent).resolve()) if args.checkpoint else None)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["result"] == "success" else 1
        if args.command == "summarize":
            summary_data = summarize_run(args.log, args.limit)
            base_size = len(json.dumps(summary_data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            compact_mode = False
            if base_size >= summary_data.get("input_bytes", 0):
                # Detailed per-step metadata helps with long runs, but can
                # cost more than a short source log. Keep the outcome and
                # grouped actions while dropping redundant timestamps/states.
                segments = summary_data.get("summary_segments", [])
                action_groups = summary_data.get("actions", [])
                action_types: dict[str, int] = {}
                for group in action_groups:
                    action = group.get("action") or {}
                    action_type = str(action.get("type", "unknown"))
                    action_types[action_type] = action_types.get(action_type, 0) + group.get("count", 0)
                summary_data = {
                    "result": summary_data.get("result"),
                    "steps": summary_data.get("step_count", 0),
                    "action_count": summary_data.get("action_count", 0),
                    "last": segments[-1].get("summary") if segments else None,
                    "action_types": action_types,
                    "input_bytes": summary_data.get("input_bytes"),
                }
                compact_mode = True
            base_size = len(json.dumps(summary_data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            estimated_input_tokens = round(summary_data["input_bytes"] / 4)
            estimated_summary_tokens = round(base_size / 4)
            if compact_mode:
                summary_data["summary_bytes"] = base_size
                summary_data["tokens_saved"] = max(0, estimated_input_tokens - estimated_summary_tokens)
            else:
                summary_data["estimated_summary_bytes"] = base_size
                summary_data["estimated_input_tokens"] = estimated_input_tokens
                summary_data["estimated_summary_tokens"] = estimated_summary_tokens
                summary_data["estimated_tokens_saved"] = max(0, estimated_input_tokens - estimated_summary_tokens)
                summary_data["estimated_token_reduction_pct"] = round((1 - estimated_summary_tokens / max(1, estimated_input_tokens)) * 100, 1)
            # Include the estimate fields themselves in the reported size.
            # A few iterations settle the small digit-count change from the
            # size and token values without relying on a tokenizer library.
            for _ in range(4):
                final_size = len(json.dumps(summary_data, ensure_ascii=False,
                                            separators=(",", ":")).encode("utf-8"))
                final_tokens = round(final_size / 4)
                if compact_mode:
                    summary_data["summary_bytes"] = final_size
                    summary_data["tokens_saved"] = max(0, estimated_input_tokens - final_tokens)
                else:
                    summary_data["estimated_summary_bytes"] = final_size
                    summary_data["estimated_summary_tokens"] = final_tokens
                    summary_data["estimated_tokens_saved"] = max(0, estimated_input_tokens - final_tokens)
                    summary_data["estimated_token_reduction_pct"] = round((1 - final_tokens / max(1, estimated_input_tokens)) * 100, 1)
            compact = json.dumps(summary_data, ensure_ascii=False, separators=(",", ":"))
            if args.output:
                output = Path(args.output)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(compact + "\n", encoding="utf-8")
                print(output)
            else:
                print(compact)
            return 0
        plan = load_plan(args.plan)
        if args.command == "check":
            print(json.dumps({"valid": True, "name": plan.get("name"), "states": len(plan["states"])}))
            return 0
        from .desktop import DesktopAdapter
        result = run(plan, DesktopAdapter(args.assets), dry_run=args.dry_run, log_path=args.log, poll_ms=args.poll_ms)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["result"] == "success" else 1
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        parser.exit(2, f"gamepilot: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

