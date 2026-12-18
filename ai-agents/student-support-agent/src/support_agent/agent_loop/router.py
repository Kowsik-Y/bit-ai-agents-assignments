"""Classify a message before the main loop runs. See SPEC-10."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal, cast

from support_agent.llm.base import LLMClient
from support_agent.prompts import Prompt

Route = Literal["academic", "admin", "escalate", "clarify"]
ROUTES: tuple[str, ...] = ("academic", "admin", "escalate", "clarify")
MIN_CONFIDENCE = 0.6

# The tools the main agent may use for each route.
ROUTE_TOOLS: dict[str, tuple[str, ...]] = {
    "academic": (
        "search_policy", "get_student_profile", "check_timetable", "check_lab_records",
        "check_exam_eligibility", "create_ticket",
    ),
    "admin": (
        "search_policy", "get_student_profile", "check_fee_status", "list_my_tickets",
        "create_ticket", "request_leave", "request_bonafide_certificate",
    ),
}

CLARIFY_REPLY = (
    "I can help with exams, attendance, lab records, fees, certificates, leave and "
    "support tickets. Could you tell me a little more about what you need?"
)
ESCALATION_REPLY = (
    "This needs a member of staff, so I've passed your request to a human advisor "
    "(reference {escalation_id}). They will contact you within one working day."
)


@dataclass
class RouteDecision:
    route: Route
    confidence: float
    reason: str
    attempts: int = 1


_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _extract_json_object(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    candidates = [stripped]
    for match in _CODE_FENCE_RE.finditer(stripped):
        candidates.append(match.group(1).strip())

    decoder = json.JSONDecoder()
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        for idx, ch in enumerate(candidate):
            if ch != "{":
                continue
            try:
                parsed, _ = decoder.raw_decode(candidate, idx)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return None


def _validate_payload(payload: dict[str, Any] | None) -> tuple[RouteDecision | None, str]:
    if payload is None:
        return None, "Reply did not contain a valid JSON object"
    route = payload.get("route")
    if not isinstance(route, str) or route not in ROUTES:
        return None, f"'route' must be one of {ROUTES}"
    confidence = payload.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None, "'confidence' must be a number between 0 and 1"
    if not 0.0 <= float(confidence) <= 1.0:
        return None, "'confidence' must be between 0 and 1"
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return None, "'reason' must be a non-empty string"

    final_route: Route = cast(Route, route)
    conf_val = float(confidence)
    if conf_val < MIN_CONFIDENCE:
        final_route = "clarify"
    return RouteDecision(route=final_route, confidence=conf_val, reason=reason.strip()), ""


class Router:
    def __init__(self, llm: LLMClient, prompt: Prompt) -> None:
        self.llm = llm
        self.prompt = prompt

    def route(self, user_text: str) -> RouteDecision:
        system = self.prompt.render()
        first_messages = [{"role": "user", "content": user_text}]
        response = self.llm.complete(system, first_messages, [])
        raw_reply = response.text or ""
        decision, error = _validate_payload(_extract_json_object(raw_reply))
        if decision is not None:
            decision.attempts = 1
            return decision

        repair_messages = [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": raw_reply},
            {
                "role": "user",
                "content": (
                    f"Your previous reply was invalid ({error}). "
                    "Reply with one JSON object only: "
                    '{"route": "<academic|admin|escalate|clarify>", '
                    '"confidence": <number from 0 to 1>, "reason": "<one short sentence>"}.'
                ),
            },
        ]
        repair_response = self.llm.complete(system, repair_messages, [])
        repaired_raw = repair_response.text or ""
        decision, _ = _validate_payload(_extract_json_object(repaired_raw))
        if decision is not None:
            decision.attempts = 2
            return decision
        return RouteDecision(
            route="clarify",
            confidence=0.0,
            reason="Router output remained invalid after repair.",
            attempts=2,
        )
