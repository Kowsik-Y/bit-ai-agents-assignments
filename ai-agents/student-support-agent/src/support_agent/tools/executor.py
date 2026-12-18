"""Run tool calls and turn the outcome into a structured result. See SPEC-06."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from typing import Any

from support_agent.messages import ToolCall
from support_agent.tools.errors import ToolError, ToolTimeout
from support_agent.tools.registry import Tool, ToolContext, ToolRegistry


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return True


def _validate_arguments(schema: dict[str, Any], arguments: Any) -> str | None:
    if not isinstance(arguments, dict):
        return "arguments must be an object"
    for field_name in schema.get("required", []):
        if field_name not in arguments or arguments[field_name] is None:
            return f"Missing required argument: {field_name}"
    properties = schema.get("properties", {})
    for key, value in arguments.items():
        prop = properties.get(key)
        if not prop:
            continue
        expected_type = prop.get("type")
        if expected_type and not _matches_type(value, expected_type):
            return f"Invalid type for {key}: expected {expected_type}"
        if "enum" in prop and value not in prop["enum"]:
            return f"Invalid value for {key}: must be one of {prop['enum']}"
        if "minimum" in prop and value < prop["minimum"]:
            return f"Value for {key} must be >= {prop['minimum']}"
        if "maximum" in prop and value > prop["maximum"]:
            return f"Value for {key} must be <= {prop['maximum']}"
    return None


@dataclass
class ToolResult:
    call_id: str
    name: str
    ok: bool
    data: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    attempts: int = 1
    latency_ms: float = 0.0
    events: list[dict[str, Any]] = field(default_factory=list)

    def content(self) -> str:
        """The JSON string sent back to the model as the tool message."""
        if self.ok:
            return json.dumps({"ok": True, "data": self.data}, ensure_ascii=False)
        return json.dumps({"ok": False, "error": self.error}, ensure_ascii=False)

    def to_trace(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "tool": self.name,
            "ok": self.ok,
            "attempts": self.attempts,
            "latency_ms": round(self.latency_ms, 1),
            "data": self.data,
            "error": self.error,
            "events": self.events,
        }


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        timeout_s: float = 5.0,
        max_retries: int = 2,
        backoff_s: Sequence[float] = (0.5, 1.0),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.registry = registry
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.backoff_s = tuple(backoff_s)
        self.sleep = sleep

    def _invoke_with_timeout(
        self, tool: Tool, ctx: ToolContext, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        if self.timeout_s <= 0:
            return tool.handler(ctx, arguments)
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(tool.handler, ctx, arguments)
        try:
            return future.result(timeout=self.timeout_s)
        except FuturesTimeoutError as exc:
            raise ToolTimeout(f"{tool.name} timed out after {self.timeout_s}s") from exc
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def execute(self, call: ToolCall, ctx: ToolContext) -> ToolResult:
        tool = self.registry.get(call.name)
        if tool is None:
            return ToolResult(
                call.id, call.name, ok=False,
                error={"code": "UNKNOWN_TOOL", "message": f"No tool named {call.name}",
                       "retryable": False},
                attempts=0,
            )
        validation_error = _validate_arguments(tool.parameters, call.arguments)
        if validation_error is not None:
            return ToolResult(
                call.id, call.name, ok=False,
                error={"code": "INVALID_ARGUMENTS", "message": validation_error,
                       "retryable": False},
                attempts=0,
            )

        started = time.perf_counter()
        events: list[dict[str, Any]] = []
        max_attempts = 1 + max(0, self.max_retries)
        for attempt in range(1, max_attempts + 1):
            try:
                data = self._invoke_with_timeout(tool, ctx, dict(call.arguments))
                return ToolResult(
                    call.id, call.name, ok=True, data=data,
                    attempts=attempt,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    events=events,
                )
            except ToolError as exc:
                if exc.retryable:
                    if attempt <= self.max_retries:
                        delay = (
                            self.backoff_s[min(attempt - 1, len(self.backoff_s) - 1)]
                            if self.backoff_s
                            else 0.0
                        )
                        events.append({
                            "type": "retry",
                            "attempt": attempt,
                            "reason": exc.code,
                            "delay_s": delay,
                        })
                        self.sleep(delay)
                        continue
                    return ToolResult(
                        call.id, call.name, ok=False,
                        error={
                            "code": "TOOL_UNAVAILABLE",
                            "message": f"{tool.name} is temporarily unavailable.",
                            "retryable": False,
                            "fallback": (
                                f"Tell the student that {tool.name} is currently unavailable "
                                "and suggest trying again or contacting the office."
                            ),
                        },
                        attempts=attempt,
                        latency_ms=(time.perf_counter() - started) * 1000,
                        events=events,
                    )
                return ToolResult(
                    call.id, call.name, ok=False,
                    error={"code": exc.code, "message": str(exc), "retryable": False},
                    attempts=attempt,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    events=events,
                )
            except Exception as exc:
                events.append({"type": "exception", "exception": type(exc).__name__})
                return ToolResult(
                    call.id, call.name, ok=False,
                    error={
                        "code": "INTERNAL_ERROR",
                        "message": f"An unexpected error occurred while running {tool.name}.",
                        "retryable": False,
                    },
                    attempts=attempt,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    events=events,
                )
        raise AssertionError("unreachable")
