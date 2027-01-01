"""Small deterministic state-machine runner for reusable game flows."""

from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Any, Protocol


class Adapter(Protocol):
    def locate(self, image: str) -> tuple[int, int, int, int] | None: ...
    def act(self, action: dict[str, Any]) -> None: ...


class RunError(RuntimeError):
    pass


def load_plan(path: str | Path) -> dict[str, Any]:
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_plan(plan)
    return plan


def validate_plan(plan: dict[str, Any]) -> None:
    if not isinstance(plan, dict):
        raise ValueError("Plan root must be a JSON object")
    if not isinstance(plan.get("states"), dict) or not plan["states"]:
        raise ValueError("Plan needs a non-empty 'states' object")
    if "name" in plan and (not isinstance(plan["name"], str) or not plan["name"].strip()):
        raise ValueError("'name' must be a non-empty string")
    for field in ("max_seconds", "max_transitions"):
        if field in plan:
            value = plan[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"'{field}' must be a positive finite number")
    start = plan.get("start")
    if not isinstance(start, str) or start not in plan["states"]:
        raise ValueError("'start' must name a declared state")
    for name, state in plan["states"].items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("State names must be non-empty strings")
        if not isinstance(state, dict):
            raise ValueError(f"State {name!r} must be an object")
        actions = state.get("actions", [])
        if not isinstance(actions, list):
            raise ValueError(f"State {name!r}: actions must be a list")
        for index, action in enumerate(actions):
            where = f"State {name!r}, action {index + 1}"
            if not isinstance(action, dict):
                raise ValueError(f"{where}: action must be an object")
            kind = action.get("type")
            required = {
                "click": ("x", "y"), "click_image": ("image",), "press": ("key",),
                "hotkey": ("keys",), "move": ("x", "y"),
                "scroll": ("x", "y", "amount"), "wait": ("seconds",),
            }
            if not isinstance(kind, str) or kind not in required:
                raise ValueError(f"State {name!r}: unsupported action {action!r}")
            missing = [field for field in required[kind] if field not in action]
            if missing:
                raise ValueError(f"{where} ({kind}): missing {', '.join(missing)}")
            for field in (("x", "y") if kind in {"click", "move", "scroll"} else ()):
                value = action[field]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"{where} ({kind}): '{field}' must be a finite number")
            if kind in {"click_image", "press"} and (not isinstance(action[required[kind][0]], str) or not action[required[kind][0]].strip()):
                raise ValueError(f"{where} ({kind}): '{required[kind][0]}' must be a non-empty string")
            if kind == "hotkey" and (not isinstance(action["keys"], list) or not action["keys"] or
                                       any(not isinstance(key, str) or not key.strip() for key in action["keys"])):
                raise ValueError(f"{where} (hotkey): 'keys' must be a non-empty list of strings")
            if kind == "wait" or (kind == "move" and "duration" in action):
                field = "seconds" if kind == "wait" else "duration"
                value = action[field]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                    raise ValueError(f"{where} ({kind}): '{field}' must be a non-negative finite number")
            if kind in {"click", "click_image"} and "clicks" in action:
                clicks = action["clicks"]
                if isinstance(clicks, bool) or not isinstance(clicks, int) or clicks < 1:
                    raise ValueError(f"{where} ({kind}): 'clicks' must be a positive integer")
            if kind == "scroll":
                amount = action["amount"]
                if isinstance(amount, bool) or not isinstance(amount, int):
                    raise ValueError(f"{where} (scroll): 'amount' must be an integer")
        condition = state.get("when", {"always": True})
        if not isinstance(condition, dict) or (("image" in condition) == ("always" in condition)):
            raise ValueError(f"State {name!r}: 'when' needs image or always")
        if "image" in condition and (not isinstance(condition["image"], str) or not condition["image"].strip()):
            raise ValueError(f"State {name!r}: 'when.image' must be a non-empty string")
        if "always" in condition and condition["always"] is not True:
            raise ValueError(f"State {name!r}: 'when.always' must be true")
        target = state.get("next")
        if target is not None and (not isinstance(target, str) or
                                   (target not in plan["states"] and target not in {"success", "failure"})):
            raise ValueError(f"State {name!r}: unknown next state {target!r}")
        timeout = state.get("timeout_seconds")
        if timeout is not None:
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
                raise ValueError(f"State {name!r}: 'timeout_seconds' must be a positive finite number")
            timeout_target = state.get("on_timeout")
            if not isinstance(timeout_target, str) or (timeout_target not in plan["states"] and
                                                        timeout_target not in {"success", "failure"}):
                raise ValueError(f"State {name!r}: 'on_timeout' must name a state, success, or failure")
        elif "on_timeout" in state:
            raise ValueError(f"State {name!r}: 'on_timeout' requires 'timeout_seconds'")


def run(plan: dict[str, Any], adapter: Adapter, *, dry_run: bool = False,
        log_path: str | Path | None = None, poll_ms: int = 500) -> dict[str, Any]:
    validate_plan(plan)
    started = time.monotonic()
    budget = float(plan.get("max_seconds", 600))
    state_name = plan["start"]
    state_started = started
    transitions = 0
    action_count = 0
    state_fired = False
    events: list[dict[str, Any]] = []

    def record(kind: str, **data: Any) -> None:
        event = {"t_ms": round((time.monotonic() - started) * 1000), "event": kind, **data}
        events.append(event)
        if log_path:
            with Path(log_path).open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")

    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text("", encoding="utf-8")
    record("run_started", plan=plan.get("name", "unnamed"), start=state_name, dry_run=dry_run)

    while True:
        now = time.monotonic()
        elapsed = now - started
        if elapsed > budget:
            record("run_ended", result="failure", reason="time_budget", state=state_name)
            return {"result": "failure", "reason": "time_budget", "state": state_name, "actions": action_count, "transitions": transitions}

        state = plan["states"][state_name]
        condition = state.get("when", {"always": True})
        matched = bool(condition.get("always"))
        if "image" in condition:
            matched = adapter.locate(condition["image"]) is not None
        if matched and not state_fired:
            record("state_entered", state=state_name)
            for action in state.get("actions", []):
                record("action", state=state_name, action=action)
                if action.get("type") == "wait":
                    if not dry_run:
                        adapter.act(action)
                else:
                    if not dry_run:
                        adapter.act(action)
                action_count += 1
            target = state.get("next")
            state_fired = True
            if target in {"success", "failure"}:
                record("run_ended", result=target, state=state_name, actions=action_count)
                return {"result": target, "state": state_name, "actions": action_count, "transitions": transitions}
            if target is not None:
                state_name = target
                state_started = time.monotonic()
                state_fired = False
                transitions += 1
                if transitions > int(plan.get("max_transitions", 100)):
                    record("run_ended", result="failure", reason="transition_budget", state=state_name)
                    return {"result": "failure", "reason": "transition_budget", "state": state_name, "actions": action_count, "transitions": transitions}
                continue
        timeout = state.get("timeout_seconds")
        if timeout is not None and now - state_started >= float(timeout):
            target = state.get("on_timeout")
            record("state_timeout", state=state_name, next=target)
            if target in {"success", "failure"}:
                record("run_ended", result=target, reason="state_timeout", state=state_name)
                return {"result": target, "reason": "state_timeout", "state": state_name, "actions": action_count, "transitions": transitions}
            if target in plan["states"]:
                state_name = target
                state_started = time.monotonic()
                state_fired = False
                transitions += 1
                continue
            record("run_ended", result="failure", reason="state_timeout", state=state_name)
            return {"result": "failure", "reason": "state_timeout", "state": state_name, "actions": action_count, "transitions": transitions}
        time.sleep(max(0.05, poll_ms / 1000))


def summarize_run(path: str | Path, limit: int = 20) -> dict[str, Any]:
    """Reduce a JSONL run to the information useful for the next debugging step."""
    source_bytes = Path(path).read_bytes()
    source_text = source_bytes.decode("utf-8", errors="replace")
    first_line = next((line for line in source_text.splitlines() if line.strip()), "")
    if first_line and not first_line.lstrip().startswith("{"):
        lines = source_text.splitlines()
        markers = re.compile(r"\b(pass|fail|error|warning|timeout|exception|crash|result=|under.fire|player ai)\b", re.I)
        highlights = [line.strip()[:320] for line in lines if markers.search(line)]
        result = "failure" if any(re.search(r"\b(fail|error|exception|crash)\b|result=failure", line, re.I) for line in highlights) else "success" if any(re.search(r"\bpass\b|result=pass", line, re.I) for line in highlights) else "incomplete"
        return {
            "source_format": "text",
            "result": result,
            "input_bytes": len(source_bytes),
            "line_count": len(lines),
            "highlight_count": len(highlights),
            "highlights": highlights[-max(1, limit):],
        }
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(source_text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
        if isinstance(event, dict):
            events.append(event)
    starts = [event for event in events if event.get("event") == "run_started"]
    ends = [event for event in events if event.get("event") == "run_ended"]
    state_events = [event for event in events if event.get("event") in {"state_entered", "state_timeout", "agent_step"}]
    actions = [event for event in events if event.get("event") == "action" or
               (event.get("event") == "agent_step" and event.get("action") is not None)]
    last = ends[-1] if ends else (events[-1] if events else {})

    # Keep repeated polling and retries legible without copying each frame's
    # identical JSON payload into the AI-facing summary.
    action_groups: dict[str, dict[str, Any]] = {}
    for event in actions:
        action = event.get("action")
        signature = json.dumps(action, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        group = action_groups.get(signature)
        if group is None:
            compact_action = dict(action) if isinstance(action, dict) else action
            if isinstance(compact_action, dict) and isinstance(compact_action.get("targets"), list):
                targets = compact_action.pop("targets")
                compact_action["target_count"] = len(targets)
                points = [point for point in targets
                          if isinstance(point, (list, tuple)) and len(point) >= 2 and
                          isinstance(point[0], (int, float)) and
                          isinstance(point[1], (int, float))]
                if points:
                    compact_action["target_bounds"] = {
                        "x": [round(min(point[0] for point in points), 1),
                              round(max(point[0] for point in points), 1)],
                        "y": [round(min(point[1] for point in points), 1),
                              round(max(point[1] for point in points), 1)],
                    }
            group = {
                "action": compact_action,
                "state": event.get("state"),
                "count": 0,
                "first_t_ms": event.get("t_ms"),
                "last_t_ms": event.get("t_ms"),
            }
            action_groups[signature] = group
        group["count"] += 1
        group["last_t_ms"] = event.get("t_ms")

    segments: list[dict[str, Any]] = []
    for event in state_events:
        signature_data = {key: event.get(key) for key in ("event", "state", "next", "summary", "trace") if key in event}
        signature = json.dumps(signature_data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if segments and segments[-1]["_signature"] == signature:
            segments[-1]["count"] += 1
            segments[-1]["last_t_ms"] = event.get("t_ms")
            if "step" in event:
                segments[-1]["last_step"] = event["step"]
        else:
            segment = {**signature_data, "count": 1,
                       "first_t_ms": event.get("t_ms"), "last_t_ms": event.get("t_ms"),
                       "_signature": signature}
            if "step" in event:
                segment["first_step"] = event["step"]
                segment["last_step"] = event["step"]
            segments.append(segment)
    for segment in segments:
        segment.pop("_signature", None)

    return {
        "source_format": "gamepilot-jsonl",
        "input_bytes": len(source_bytes),
        "plan": starts[0].get("plan") if starts else None,
        "mode": starts[0].get("mode") if starts else None,
        "result": last.get("result", "incomplete"),
        "reason": last.get("reason"),
        "duration_ms": last.get("t_ms"),
        "states": [
            {key: event[key] for key in ("t_ms", "event", "state", "next", "trace") if key in event}
            for event in state_events[-max(1, limit):]
        ],
        "summary_segments": segments[-max(1, limit):],
        "action_count": len(actions),
        "step_count": sum(event.get("event") == "agent_step" for event in events),
        "actions": sorted(action_groups.values(), key=lambda group: (group["last_t_ms"] or 0), reverse=True)[:max(1, limit)],
    }

