"""Check that citations in a final answer come from this turn's retrieval. See SPEC-05."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CITATION_PATTERN = re.compile(r"\[([a-z0-9_]+#[a-z0-9-]+:\d+)\]")

NOT_FOUND_REPLY = (
    "I couldn't find this in the institute documents, so I won't guess. "
    "Please check with the Office of Student Affairs, or I can raise a support ticket for you."
)


@dataclass
class GroundingResult:
    answer: str
    valid_citations: list[str] = field(default_factory=list)
    invalid_citations: list[str] = field(default_factory=list)
    replaced: bool = False


def verify_citations(answer: str, allowed_ids: set[str]) -> GroundingResult:
    valid: list[str] = []
    invalid: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        cid = match.group(1)
        if cid in allowed_ids:
            if cid not in valid:
                valid.append(cid)
            return match.group(0)
        if cid not in invalid:
            invalid.append(cid)
        return ""

    cleaned = re.sub(r" ?\[([a-z0-9_]+#[a-z0-9-]+:\d+)\]", _replace, answer)
    if invalid and not valid:
        return GroundingResult(
            answer=NOT_FOUND_REPLY,
            valid_citations=[],
            invalid_citations=invalid,
            replaced=True,
        )
    if not answer.startswith(" "):
        cleaned = cleaned.lstrip()
    return GroundingResult(
        answer=cleaned,
        valid_citations=valid,
        invalid_citations=invalid,
        replaced=False,
    )
