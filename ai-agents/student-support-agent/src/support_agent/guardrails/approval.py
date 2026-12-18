"""Human-in-the-loop approval for actions that change state."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from support_agent.messages import ToolCall

Decision = Literal["approve", "deny", "unclear"]

APPROVE_WORDS = (
    "yes",
    "yeah",
    "yep",
    "ok",
    "okay",
    "sure",
    "confirm",
    "go ahead",
    "proceed",
    "approve",
    "approved",
)
DENY_WORDS = (
    "no",
    "nope",
    "nah",
    "cancel",
    "stop",
    "don't",
    "do not",
    "decline",
    "reject",
    "never mind",
    "nevermind",
    "abort",
)

_DENY_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in DENY_WORDS) + r")\b", re.IGNORECASE)
_APPROVE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in APPROVE_WORDS) + r")\b", re.IGNORECASE
)


def parse_decision(text: str) -> Decision:
    """Interpret the student's reply to an approval question."""
    if not text or not text.strip():
        return "unclear"
    if _DENY_RE.search(text):
        return "deny"
    if _APPROVE_RE.search(text):
        return "approve"
    return "unclear"


@dataclass
class PendingAction:
    call_id: str
    tool: str
    arguments: dict[str, Any]
    summary: str
    action_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @classmethod
    def from_call(cls, call: ToolCall, summary: str) -> PendingAction:
        return cls(
            call_id=call.id,
            tool=call.name,
            arguments=copy.deepcopy(dict(call.arguments)),
            summary=summary,
        )

    @property
    def fingerprint(self) -> str:
        canonical = json.dumps({"tool": self.tool, "arguments": self.arguments}, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_call(self) -> ToolCall:
        return ToolCall(self.call_id, self.tool, copy.deepcopy(dict(self.arguments)))


def describe_action(tool: str, arguments: dict[str, Any]) -> str:
    if tool == "create_ticket":
        category = arguments.get("category", "support")
        department = arguments.get("department", "the relevant office")
        article = "an" if str(category)[:1].lower() in "aeiou" else "a"
        summary = arguments.get("summary", "")
        return f'raise {article} {category} ticket for {department}: "{summary}"'
    if tool == "request_leave":
        return (
            f"submit a leave request from {arguments.get('from_date')} to "
            f"{arguments.get('to_date')} (reason: {arguments.get('reason', '')})"
        )
    if tool == "request_bonafide_certificate":
        return f"request a bonafide certificate for: {arguments.get('purpose', '')}"
    return f"run {tool} with {json.dumps(arguments)}"


def approval_question(action: PendingAction) -> str:
    return f"Before I continue: shall I {action.summary}? Please reply yes or no."


class ApprovalGate:
    """Enforces explicit, single-use approval for every state-changing tool call."""

    def needs_approval(self, call: ToolCall, requires_approval: bool) -> bool:
        return requires_approval

    def record_approval(self, action: PendingAction) -> None:
        # Approvals are single-use for the stored PendingAction and are never cached across calls.
        _ = action
