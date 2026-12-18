"""Split markdown policy documents into chunks that can be searched and cited.

Chunk ids have the form ``<source>#<section-slug>:<n>``, for example
``fee_policy#5-hall-ticket-withholding:0``. The part before the colon is the
section id, which is what workflows and answers cite.
"""

from __future__ import annotations

from dataclasses import dataclass

from support_agent.rag.text import normalize_space, slugify, split_sentences


@dataclass(frozen=True)
class Chunk:
    id: str
    source: str
    source_title: str
    section: str
    text: str

    @property
    def section_id(self) -> str:
        return self.id.rsplit(":", 1)[0]


def document_title(text: str, source: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return source.replace("_", " ").title()


def _iter_sections(text: str, title: str) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    heading = title
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if lines:
                sections.append((heading, lines))
                lines = []
            heading = stripped.lstrip("#").strip() or title
            continue
        if stripped:
            lines.append(stripped)
    if lines:
        sections.append((heading, lines))
    return sections


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    words = sentence.split()
    if not words:
        return []
    parts: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars:
            if current:
                parts.append(current)
                current = ""
            for start in range(0, len(word), max_chars):
                parts.append(word[start : start + max_chars])
            continue
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            parts.append(current)
            current = word
    if current:
        parts.append(current)
    return parts


def _chunk_section(sentences: list[str], *, max_chars: int, overlap: int) -> list[str]:
    units: list[str] = []
    for sentence in sentences:
        if len(sentence) <= max_chars:
            units.append(sentence)
        else:
            units.extend(_split_long_sentence(sentence, max_chars))
    if not units:
        return []

    chunks_text: list[str] = []
    prev_units: list[str] = []
    idx = 0
    while idx < len(units):
        current: list[str] = []
        current_len = 0
        if prev_units and overlap > 0:
            next_unit_len = len(units[idx])
            ov: list[str] = []
            ov_len = 0
            for prev in reversed(prev_units):
                added = len(prev) if not ov else len(prev) + 1
                new_ov_len = ov_len + added
                if new_ov_len > overlap:
                    break
                # Leave room for at least one new sentence so every chunk advances.
                if new_ov_len + 1 + next_unit_len > max_chars:
                    break
                ov.append(prev)
                ov_len = new_ov_len
            if ov:
                current = list(reversed(ov))
                current_len = ov_len

        while idx < len(units):
            unit = units[idx]
            added = len(unit) if not current else len(unit) + 1
            if current and current_len + added > max_chars:
                break
            current.append(unit)
            current_len += added
            idx += 1

        chunks_text.append(" ".join(current))
        prev_units = current
    return chunks_text


def chunk_markdown(
    text: str,
    source: str,
    *,
    max_chars: int = 500,
    overlap: int = 80,
) -> list[Chunk]:
    """Return the chunks of one markdown document, in document order."""
    title = document_title(text, source)
    chunks: list[Chunk] = []
    for heading, lines in _iter_sections(text, title):
        body = normalize_space(" ".join(lines))
        sentences = split_sentences(body)
        for chunk_text in _chunk_section(sentences, max_chars=max_chars, overlap=overlap):
            chunks.append(_make_chunk(source, title, heading, chunk_text, chunks))
    return chunks


def _make_chunk(
    source: str, title: str, heading: str, text: str, existing: list[Chunk]
) -> Chunk:
    section_id = f"{source}#{slugify(heading)}"
    index = sum(1 for c in existing if c.section_id == section_id)
    return Chunk(
        id=f"{section_id}:{index}",
        source=source,
        source_title=title,
        section=heading,
        text=text,
    )
