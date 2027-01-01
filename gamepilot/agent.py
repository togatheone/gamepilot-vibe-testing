"""Plugin runtime for policies backed by a game's own state or debug API."""

from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path
from typing import Any, Protocol


class StructuredAdapter(Protocol):
    def observe(self) -> dict[str, Any]: ...
    def act(self, action: dict[str, Any]) -> Any: ...


class Policy(Protocol):
    def __call__(self, observation: dict[str, Any], memory: dict[str, Any]) -> dict[str, Any]: ...


def load_plugin(path: str | Path) -> tuple[StructuredAdapter, Policy]:
    plugin_path = Path(path).resolve()
    spec = importlib.util.spec_from_file_location("gamepilot_user_agent", plugin_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not load agent module: {plugin_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    create_adapter = getattr(module, "create_adapter", None)
    decide = getattr(module, "decide", None)
    if not callable(create_adapter) or not callable(decide):
        raise ValueError("Agent module must define create_adapter() and decide(observation, memory)")
    adapter = create_adapter()
    if not callable(getattr(adapter, "observe", None)) or not callable(getattr(adapter, "act", None)):
        raise ValueError("Adapter must define observe() and act(action)")
    return adapter, decide


def run_policy(adapter: StructuredAdapter, decide: Policy, *, max_steps: int = 1000,
               max_seconds: float = 600, poll_ms: int = 250,
               log_path: str | Path | None = None,
               checkpoint_path: str | Path | None = None,
               checkpoint_identity: str | None = None) -> dict[str, Any]:
    if max_steps < 1 or max_seconds <= 0 or poll_ms < 0:
        raise ValueError("Budgets must be positive and poll_ms cannot be negative")
    started = time.monotonic()
    memory: dict[str, Any] = {}
    action_count = 0
    checkpoint = Path(checkpoint_path) if checkpoint_path is not None else None
    if checkpoint is not None and log_path is not None and checkpoint.resolve() == Path(log_path).resolve():
        raise ValueError("Checkpoint and run log must use different files")
    if checkpoint is not None and checkpoint.exists():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        if not isinstance(saved, dict) or saved.get("version") != 1 or not isinstance(saved.get("memory"), dict):
            raise ValueError(f"Invalid GamePilot checkpoint: {checkpoint}")
        if saved.get("identity") != checkpoint_identity:
            raise ValueError("Checkpoint identity does not match this policy; use a new checkpoint path")
        memory = saved["memory"]

    def save_checkpoint() -> None:
        if checkpoint is None:
            return
        payload = json.dumps({"version": 1, "identity": checkpoint_identity,
                              "memory": memory}, ensure_ascii=False,
                             separators=(",", ":"))
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        temp = checkpoint.with_name(checkpoint.name + ".tmp")
        temp.write_text(payload + "\n", encoding="utf-8")
        temp.replace(checkpoint)

    def record(event: dict[str, Any]) -> None:
        if log_path:
            with Path(log_path).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")

    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text("", encoding="utf-8")
    record({"t_ms": 0, "event": "run_started", "mode": "structured-policy"})

    for step in range(1, max_steps + 1):
        elapsed = time.monotonic() - started
        if elapsed > max_seconds:
            record({"t_ms": round(elapsed * 1000), "event": "run_ended", "result": "failure", "reason": "time_budget", "steps": step - 1})
            return {"result": "failure", "reason": "time_budget", "steps": step - 1, "actions": action_count}
        observation = adapter.observe()
        if not isinstance(observation, dict):
            raise ValueError("adapter.observe() must return a dictionary")
        decision = decide(observation, memory)
        if not isinstance(decision, dict):
            raise ValueError("decide() must return a dictionary")
        memory = decision.get("memory", memory)
        if not isinstance(memory, dict):
            raise ValueError("decision.memory must be a dictionary")
        action = decision.get("action")
        if action is not None:
            if not isinstance(action, dict):
                raise ValueError("decision.action must be a dictionary or null")
            adapter.act(action)
            action_count += 1
        summary = decision.get("summary", "")
        event = {
            "t_ms": round((time.monotonic() - started) * 1000),
            "event": "agent_step",
            "step": step,
            "summary": str(summary)[:240],
            "action": action,
            "done": decision.get("done"),
        }
        trace = getattr(adapter, "trace", None)
        if callable(trace):
            compact_trace = trace(observation)
            if compact_trace is not None:
                if not isinstance(compact_trace, dict):
                    raise ValueError("adapter.trace(observation) must return a dictionary or None")
                event["trace"] = compact_trace
        record(event)
        save_checkpoint()
        done = decision.get("done")
        if done is not None and done not in ("success", "failure"):
            raise ValueError("decision.done must be success, failure, or null")
        if done is not None:
            record({"t_ms": round((time.monotonic() - started) * 1000), "event": "run_ended", "result": done, "steps": step, "actions": action_count})
            return {"result": done, "steps": step, "actions": action_count, "summary": str(summary)[:240]}
        if poll_ms:
            time.sleep(poll_ms / 1000)

    elapsed = round((time.monotonic() - started) * 1000)
    record({"t_ms": elapsed, "event": "run_ended", "result": "failure", "reason": "step_budget", "steps": max_steps, "actions": action_count})
    return {"result": "failure", "reason": "step_budget", "steps": max_steps, "actions": action_count}

