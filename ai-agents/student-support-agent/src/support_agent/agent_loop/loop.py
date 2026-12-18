"""The reasoning-and-action loop.

One call to `run_turn` handles one message from the student:

1. If an action is waiting for approval, interpret the reply as yes or no.
2. Otherwise add the message to the history.
3. Ask the model what to do next. If it calls tools, run them and repeat.
4. When the model answers in text, return that answer.
"""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from datetime import date

from support_agent.agent_loop.router import (
    CLARIFY_REPLY,
    ESCALATION_REPLY,
    ROUTE_TOOLS,
    Router,
)
from support_agent.campus_data import CampusData
from support_agent.guardrails.approval import (
    ApprovalGate,
    PendingAction,
    approval_question,
    describe_action,
    parse_decision,
)
from support_agent.guardrails.grounding import verify_citations
from support_agent.llm.base import LLMClient, llm_info
from support_agent.logs.trace import Tracer, TurnTrace
from support_agent.memory.context import fit_history
from support_agent.memory.session import Session
from support_agent.memory.store import MemoryStore
from support_agent.messages import assistant_message, tool_message, user_message
from support_agent.prompts import Prompt
from support_agent.rag.retriever import Retriever
from support_agent.tools.executor import ToolExecutor
from support_agent.tools.registry import ToolContext, ToolRegistry

STEP_LIMIT_REPLY = (
    "I'm sorry, this is taking longer than expected. Could you rephrase your question, "
    "or would you like me to raise a support ticket?"
)


@dataclass
class AgentResult:
    reply: str
    status: str
    run_id: str
    pending_action: PendingAction | None = None
    tools_used: list[str] = field(default_factory=list)


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        executor: ToolExecutor,
        *,
        campus: CampusData,
        memory: MemoryStore,
        retriever: Retriever,
        system_prompt: Prompt,
        tracer: Tracer,
        today: date | None = None,
        max_steps: int = 6,
        router: Router | None = None,
        context_budget: int | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.executor = executor
        self.campus = campus
        self.memory = memory
        self.retriever = retriever
        self.system_prompt = system_prompt
        self.tracer = tracer
        self.today = today or date.today()
        self.max_steps = max_steps
        self.router = router  # SPEC-10: not wired in yet
        self.context_budget = context_budget
        self.approval_gate = ApprovalGate()

    def new_session(self, student_id: str) -> Session:
        if self.campus.get_student(student_id) is None:
            raise ValueError(f"Unknown student id {student_id}")
        return Session(student_id=student_id)

    # ------------------------------------------------------------------ turn

    def run_turn(self, session: Session, user_text: str) -> AgentResult:
        trace = self.tracer.start(
            student_id=session.student_id,
            session_id=session.session_id,
            user_input=user_text,
            prompt_version=self.system_prompt.version,
            llm=llm_info(self.llm),
        )
        ctx = self._tool_context(session, trace)
        tools_used: list[str] = []
        allowed_citations: set[str] = set()

        if session.pending_action is not None:
            early = self._resolve_pending(session, user_text, ctx, trace, tools_used)
            if early is not None:
                return early
        else:
            session.history.append(user_message(user_text))
            if self.router is not None:
                decision = self.router.route(user_text)
                trace.set("route", asdict(decision))
                session.active_route = decision.route
                if decision.route == "clarify":
                    session.history.append({"role": "assistant", "content": CLARIFY_REPLY})
                    return self._finish(trace, CLARIFY_REPLY, "clarify", tools_used=tools_used)
                if decision.route == "escalate":
                    esc = self.memory.create_escalation(
                        session.student_id, decision.reason, user_text
                    )
                    reply_text = ESCALATION_REPLY.format(escalation_id=esc["escalation_id"])
                    session.history.append({"role": "assistant", "content": reply_text})
                    return self._finish(trace, reply_text, "escalated", tools_used=tools_used)
            else:
                session.active_route = None

        system = self._render_system(session)
        if self.router is not None and session.active_route in ROUTE_TOOLS:
            tools = self.registry.schemas(list(ROUTE_TOOLS[session.active_route]))
        else:
            tools = self.registry.schemas()
        trace.event("tools_offered", tools=[t["name"] for t in tools])

        for step in range(self.max_steps):
            messages = (
                session.history
                if self.context_budget is None
                else fit_history(session.history, self.context_budget)
            )
            response = self.llm.complete(system, messages, tools)
            trace.event(
                "llm_call",
                step=step,
                text=response.text,
                tool_calls=[c.to_dict() for c in response.tool_calls],
                usage=response.usage,
                response_id=response.response_id,
                model=response.model,
            )
            if not response.tool_calls:
                raw_reply = response.text or ""
                grounding = verify_citations(raw_reply, allowed_citations)
                reply = grounding.answer
                trace.event(
                    "grounding",
                    valid_citations=grounding.valid_citations,
                    invalid_citations=grounding.invalid_citations,
                    replaced=grounding.replaced,
                )
                session.history.append({"role": "assistant", "content": reply})
                return self._finish(trace, reply, "answered", tools_used=tools_used)

            session.history.append(assistant_message(response))
            for idx, call in enumerate(response.tool_calls):
                tool = self.registry.get(call.name)
                requires_approval = bool(tool and tool.requires_approval)
                if self.approval_gate.needs_approval(call, requires_approval):
                    for skipped in response.tool_calls[idx + 1 :]:
                        session.history.append(
                            tool_message(
                                skipped.id,
                                skipped.name,
                                json.dumps({
                                    "ok": False,
                                    "error": {
                                        "code": "SKIPPED_AWAITING_APPROVAL",
                                        "message": "Skipped while awaiting student approval.",
                                        "retryable": False,
                                    },
                                }),
                            )
                        )
                    pending = PendingAction.from_call(
                        call, describe_action(call.name, call.arguments)
                    )
                    session.pending_action = pending
                    session.unclear_replies = 0
                    trace.event("approval_requested", action=pending.__dict__)
                    return self._finish(
                        trace, approval_question(pending), "awaiting_approval",
                        pending=pending, tools_used=tools_used,
                    )
                result = self.executor.execute(call, ctx)
                tools_used.append(call.name)
                if call.name == "search_policy" and result.ok and result.data:
                    for item in result.data.get("results", []):
                        if isinstance(item, dict) and "citation" in item:
                            allowed_citations.add(str(item["citation"]))
                trace.event("tool_call", **result.to_trace())
                session.history.append(tool_message(call.id, call.name, result.content()))

        session.history.append({"role": "assistant", "content": STEP_LIMIT_REPLY})
        return self._finish(trace, STEP_LIMIT_REPLY, "step_limit", tools_used=tools_used)

    # --------------------------------------------------------------- helpers

    def _resolve_pending(
        self,
        session: Session,
        user_text: str,
        ctx: ToolContext,
        trace: TurnTrace,
        tools_used: list[str],
    ) -> AgentResult | None:
        pending = session.pending_action
        assert pending is not None
        decision = parse_decision(user_text)
        trace.event("approval_decision", decision=decision, action_id=pending.action_id)
        if decision == "unclear":
            session.unclear_replies += 1
            if session.unclear_replies < 3:
                return self._finish(
                    trace, approval_question(pending), "awaiting_approval",
                    pending=pending, tools_used=tools_used,
                )
            session.history.append(tool_message(
                pending.call_id, pending.tool,
                json.dumps({
                    "ok": False,
                    "error": {
                        "code": "NO_CONFIRMATION",
                        "message": "The student did not confirm after three prompts.",
                        "retryable": False,
                    },
                }),
            ))
            session.pending_action = None
            session.unclear_replies = 0
            return None
        if decision == "approve":
            self.approval_gate.record_approval(pending)
            result = self.executor.execute(pending.to_call(), ctx)
            tools_used.append(pending.tool)
            trace.event("tool_call", **result.to_trace())
            session.history.append(tool_message(pending.call_id, pending.tool, result.content()))
        else:
            session.history.append(tool_message(
                pending.call_id, pending.tool,
                '{"ok": false, "error": {"code": "DECLINED_BY_STUDENT", '
                '"message": "The student chose not to go ahead.", "retryable": false}}',
            ))
        session.pending_action = None
        session.unclear_replies = 0
        return None

    def _tool_context(self, session: Session, trace: TurnTrace) -> ToolContext:
        return ToolContext(
            student_id=session.student_id,
            campus=self.campus,
            memory=self.memory,
            retriever=self.retriever,
            today=self.today,
            session=session,
            trace=trace,
        )

    def _render_system(self, session: Session) -> str:
        student = self.campus.get_student(session.student_id) or {}
        tickets = self.memory.recent_tickets(session.student_id)
        memory_lines = [
            f"- Ticket {t['ticket_id']} ({t['status']}): {t['summary']}" for t in tickets
        ] or ["- No previous tickets."]
        return self.system_prompt.render(
            student_name=student.get("name", "Student"),
            student_id=session.student_id,
            department=student.get("department", "unknown"),
            year=student.get("year", "unknown"),
            today=self.today.isoformat(),
            memory="\n".join(memory_lines),
        )

    def _finish(
        self,
        trace: TurnTrace,
        reply: str,
        status: str,
        *,
        pending: PendingAction | None = None,
        tools_used: list[str] | None = None,
    ) -> AgentResult:
        trace.finish(reply, status)
        return AgentResult(
            reply=reply,
            status=status,
            run_id=trace.run_id,
            pending_action=copy.deepcopy(pending) if pending is not None else None,
            tools_used=list(tools_used or []),
        )

