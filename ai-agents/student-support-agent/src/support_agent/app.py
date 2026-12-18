"""Wire the components together. Tests and the CLI both build the agent here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from support_agent.agent_loop.loop import Agent
from support_agent.agent_loop.router import Router
from support_agent.campus_data import CampusData
from support_agent.config import Settings
from support_agent.llm.base import LLMClient
from support_agent.llm.factory import create_llm
from support_agent.logs.trace import Tracer
from support_agent.memory.store import MemoryStore
from support_agent.prompts import PromptLibrary
from support_agent.rag.index import build_retriever, source_titles
from support_agent.rag.retriever import Retriever
from support_agent.tools.builtin import build_registry
from support_agent.tools.executor import ToolExecutor
from support_agent.tools.faults import apply_faults


@dataclass
class AppComponents:
    agent: Agent
    memory: MemoryStore
    tracer: Tracer
    retriever: Retriever
    source_titles: dict[str, str]


def build_app(
    settings: Settings,
    *,
    llm: LLMClient | None = None,
    retriever: Retriever | None = None,
    memory: MemoryStore | None = None,
    log_dir: Path | None = None,
    today: date | None = None,
    use_router: bool = False,
    context_budget: int | None = None,
    executor_options: dict | None = None,
) -> AppComponents:
    llm = llm or create_llm(settings.llm_provider, settings.llm_model)
    registry = build_registry()
    if settings.faults:
        apply_faults(registry, settings.faults)
    retriever = retriever or build_retriever(settings.docs_dir, settings.retriever)
    memory = memory or MemoryStore(settings.memory_db)
    tracer = Tracer(log_dir if log_dir is not None else settings.log_dir)
    prompts = PromptLibrary(settings.prompts_dir)
    router = Router(llm, prompts.load("router_v2")) if use_router else None
    agent = Agent(
        llm,
        registry,
        ToolExecutor(registry, **(executor_options or {})),
        campus=CampusData.from_dir(settings.data_dir),
        memory=memory,
        retriever=retriever,
        system_prompt=prompts.load("system_v1"),
        tracer=tracer,
        today=today or settings.today,
        router=router,
        context_budget=context_budget,
    )
    return AppComponents(agent, memory, tracer, retriever, source_titles(settings.docs_dir))
