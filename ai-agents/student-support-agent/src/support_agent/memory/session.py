"""Short-term state for one conversation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from support_agent.guardrails.approval import PendingAction


@dataclass
class Session:
    student_id: str
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    history: list[dict[str, Any]] = field(default_factory=list)
    pending_action: PendingAction | None = None
    unclear_replies: int = 0
    active_route: str | None = None
