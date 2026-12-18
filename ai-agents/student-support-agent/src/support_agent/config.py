"""Runtime settings, read from environment variables and an optional .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding existing values."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    project_root: Path
    data_dir: Path
    docs_dir: Path
    prompts_dir: Path
    log_dir: Path
    memory_db: str
    llm_provider: str
    llm_model: str | None
    retriever: str
    faults: str
    today: date | None

    @classmethod
    def from_env(cls, root: Path = PROJECT_ROOT) -> Settings:
        load_dotenv(root / ".env")
        data_dir = Path(os.getenv("SUPPORT_AGENT_DATA_DIR", root / "data"))
        today_value = os.getenv("SUPPORT_AGENT_TODAY")
        return cls(
            project_root=root,
            data_dir=data_dir,
            docs_dir=data_dir / "documents",
            prompts_dir=Path(os.getenv("SUPPORT_AGENT_PROMPTS_DIR", root / "prompts")),
            log_dir=Path(os.getenv("SUPPORT_AGENT_LOG_DIR", root / "logs")),
            memory_db=os.getenv("SUPPORT_AGENT_MEMORY_DB", str(root / "memory.db")),
            llm_provider=os.getenv("LLM_PROVIDER", "offline").lower(),
            llm_model=os.getenv("NEXUS_MODEL") or None,
            retriever=os.getenv("SUPPORT_AGENT_RETRIEVER", "hybrid").lower(),
            faults=os.getenv("SUPPORT_AGENT_FAULTS", ""),
            today=date.fromisoformat(today_value) if today_value else None,
        )
