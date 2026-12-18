"""Keep the conversation sent to the model within a token budget. See SPEC-08."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Any

SUMMARY_PREFIX = "[Earlier conversation summary]"

Summarizer = Callable[[list[dict[str, Any]]], str]


def estimate_tokens(message: dict[str, Any]) -> int:
    """A rough, provider-neutral estimate: one token per four characters of JSON."""
    return math.ceil(len(json.dumps(message, ensure_ascii=False)) / 4)


def default_summarizer(messages: list[dict[str, Any]]) -> str:
    """Summarise dropped messages without calling a model."""
    lines: list[str] = []
    for message in messages:
        if message["role"] == "user":
            lines.append(f"- Student asked: {str(message['content'])[:120]}")
        elif message["role"] == "assistant" and message.get("tool_calls"):
            names = ", ".join(call["name"] for call in message["tool_calls"])
            lines.append(f"- Assistant used: {names}")
        elif message["role"] == "assistant" and message.get("content"):
            lines.append(f"- Assistant replied: {str(message['content'])[:120]}")
    return "\n".join(lines)


def _group_units(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    units: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            unit = [msg]
            i += 1
            while i < len(messages) and messages[i].get("role") == "tool":
                unit.append(messages[i])
                i += 1
            units.append(unit)
        else:
            units.append([msg])
            i += 1
    return units


def _summary_message(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    content = f"{SUMMARY_PREFIX}\n{cleaned}" if cleaned else SUMMARY_PREFIX
    return {"role": "user", "content": content}


def _total_tokens(messages: list[dict[str, Any]]) -> int:
    return sum(estimate_tokens(m) for m in messages)


def fit_history(
    history: list[dict[str, Any]],
    budget_tokens: int,
    summarizer: Summarizer = default_summarizer,
) -> list[dict[str, Any]]:
    """Return the messages to send to the model, within `budget_tokens`."""
    if not history or _total_tokens(history) <= budget_tokens:
        return list(history)

    last_user = 0
    for idx in range(len(history) - 1, -1, -1):
        if history[idx].get("role") == "user":
            last_user = idx
            break

    older = history[:last_user]
    current_turn = history[last_user:]
    if not older:
        return list(current_turn)

    units = _group_units(older)
    for drop_count in range(1, len(units) + 1):
        dropped = [m for unit in units[:drop_count] for m in unit]
        kept_older = [m for unit in units[drop_count:] for m in unit]
        summary_text = summarizer(dropped)
        summary_msg = _summary_message(summary_text)
        candidate = [summary_msg, *kept_older, *current_turn]
        if _total_tokens(candidate) <= budget_tokens:
            return candidate

    # All older units were dropped and it is still over budget: trim oldest summary lines.
    lines = summarizer([m for unit in units for m in unit]).splitlines()
    while lines:
        lines.pop(0)
        summary_msg = _summary_message("\n".join(lines))
        candidate = [summary_msg, *current_turn]
        if _total_tokens(candidate) <= budget_tokens:
            return candidate
    return [_summary_message(""), *current_turn]
