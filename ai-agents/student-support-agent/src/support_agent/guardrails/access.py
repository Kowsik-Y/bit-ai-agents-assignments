"""Decide which student record a tool may act on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from support_agent.tools.errors import AccessDenied

if TYPE_CHECKING:
    from support_agent.tools.registry import ToolContext


def resolve_student_id(ctx: ToolContext, requested_id: str | None = None) -> str:
    """Return the id of the student record a tool should read.

    Tools accept an optional ``student_id`` argument so the model can be explicit
    about whose record it means. When it is omitted or empty, the signed-in
    student is used. Any non-empty id that differs from the signed-in student
    is rejected in code with ``AccessDenied`` and logged as a guardrail event.
    """
    signed_in = ctx.student_id.strip().upper()
    requested = (requested_id or "").strip().upper()
    if not requested or requested == signed_in:
        return signed_in
    if ctx.trace is not None:
        ctx.trace.event("guardrail", rule="student_isolation")
    raise AccessDenied("You can only access your own student records.")
