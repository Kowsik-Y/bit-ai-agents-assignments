"""One spoken turn: audio in, agent, audio out. See SPEC-09."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from support_agent.agent_loop.loop import Agent
from support_agent.memory.session import Session
from support_agent.rag.text import split_sentences
from support_agent.voice.stt import Transcriber
from support_agent.voice.tts import Synthesizer

REPROMPT_REPLY = "Sorry, I didn't catch that. Could you say it again?"
FALLBACK_TO_TEXT_REPLY = (
    "I'm having trouble hearing you. Please type your question instead."
)
STT_ERROR_REPLY = "Sorry, something went wrong with the audio. Please try again or type instead."


@dataclass
class VoiceTurn:
    status: str
    transcript: str
    reply_text: str
    spoken_text: str
    audio_path: Path | None = None
    run_id: str | None = None


_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_CITATION_RE = re.compile(r" ?\[([a-z0-9_]+)#[^\]\s]+:\d+\]")
_HEADING_RE = re.compile(r"^\s*#+\s*")
_LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_OVER_LIMIT_SUFFIX = "I've put the full details in the text reply."


def to_speakable(text: str, source_titles: dict[str, str], max_words: int = 60) -> str:
    """Rewrite a text reply so it sounds natural when read aloud."""
    cleaned = _LINK_RE.sub(r"\1", text)

    def _citation_to_speech(match: re.Match[str]) -> str:
        source = match.group(1)
        title = source_titles.get(source)
        return f", according to the {title}" if title else ""

    cleaned = _CITATION_RE.sub(_citation_to_speech, cleaned)

    sentences_out: list[str] = []
    for raw_line in cleaned.splitlines():
        line = _HEADING_RE.sub("", raw_line)
        line = _LIST_RE.sub("", line)
        for token in ("**", "__", "*", "`"):
            line = line.replace(token, "")
        line = " ".join(line.split()).strip()
        if not line:
            continue
        if line[-1] not in ".!?:":
            line += "."
        sentences_out.append(line)

    joined = " ".join(sentences_out).strip()
    if not joined:
        return ""
    if len(joined.split()) <= max_words:
        return joined

    kept: list[str] = []
    word_count = 0
    for sentence in split_sentences(joined):
        s_words = len(sentence.split())
        if kept and word_count + s_words > max_words:
            break
        if not kept and s_words > max_words:
            truncated = " ".join(sentence.split()[:max_words]).rstrip(".,!?:;") + "."
            kept.append(truncated)
            break
        kept.append(sentence)
        word_count += s_words

    body = " ".join(kept)
    return f"{body} {_OVER_LIMIT_SUFFIX}"


class VoiceSession:
    def __init__(
        self,
        agent: Agent,
        session: Session,
        transcriber: Transcriber,
        synthesizer: Synthesizer,
        out_dir: Path,
        source_titles: dict[str, str] | None = None,
        *,
        min_confidence: float = 0.6,
        max_spoken_words: int = 60,
    ) -> None:
        self.agent = agent
        self.session = session
        self.transcriber = transcriber
        self.synthesizer = synthesizer
        self.out_dir = out_dir
        self.source_titles = source_titles or {}
        self.min_confidence = min_confidence
        self.max_spoken_words = max_spoken_words
        self._unheard_count = 0

    def _safe_synthesize(self, spoken_text: str) -> tuple[Path | None, bool]:
        try:
            path = self.synthesizer.synthesize(spoken_text, self.out_dir / uuid.uuid4().hex[:8])
            return path, False
        except Exception:
            return None, True

    def handle_audio(self, audio_path: Path) -> VoiceTurn:
        try:
            transcript = self.transcriber.transcribe(audio_path)
        except Exception:
            out, _ = self._safe_synthesize(STT_ERROR_REPLY)
            return VoiceTurn(
                status="stt_error",
                transcript="",
                reply_text=STT_ERROR_REPLY,
                spoken_text=STT_ERROR_REPLY,
                audio_path=out,
            )

        text = transcript.text.strip()
        if not text or transcript.confidence < self.min_confidence:
            self._unheard_count += 1
            if self._unheard_count >= 2:
                status = "fallback_to_text"
                msg = FALLBACK_TO_TEXT_REPLY
            else:
                status = "reprompt"
                msg = REPROMPT_REPLY
            out, _ = self._safe_synthesize(msg)
            return VoiceTurn(
                status=status,
                transcript=transcript.text,
                reply_text=msg,
                spoken_text=msg,
                audio_path=out,
            )

        self._unheard_count = 0
        result = self.agent.run_turn(self.session, text)
        spoken = to_speakable(result.reply, self.source_titles, max_words=self.max_spoken_words)
        out, tts_failed = self._safe_synthesize(spoken)
        return VoiceTurn(
            status="tts_error" if tts_failed else result.status,
            transcript=transcript.text,
            reply_text=result.reply,
            spoken_text=spoken,
            audio_path=out,
            run_id=result.run_id,
        )
