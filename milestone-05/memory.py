"""Bounded, sanitized multi-turn conversation memory for MnemoLib M5."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MAX_TURNS = 6
DEFAULT_MAX_CONTEXT_CHARS = 4000
MAX_USER_TEXT_CHARS = 500
MAX_ASSISTANT_TEXT_CHARS = 700
MAX_ENTITIES_PER_TURN = 5

# Strip prior evidence tags so older turns never leak E-IDs into a new turn.
_EVIDENCE_TAG_RE = re.compile(r"\s*\[E\d+\]")
_SOURCES_FOOTER_RE = re.compile(r"\n+Sumber:\n.*$", re.DOTALL)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SECRET_RE = re.compile(
    r"(?:AIza[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{10,}|"
    r"(?:api[_-]?key|secret|token|password)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_INJECTION_RE = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
    r"system\s+prompt|developer\s+message|override\s+rules|"
    r"abaikan\s+(?:semua\s+)?instruksi\s+sebelumnya)\b",
    re.IGNORECASE,
)


def sanitize_history_text(text: Any, max_chars: int) -> str:
    """Normalize text for history storage while redacting secrets and control markers."""
    if not isinstance(text, str):
        return ""
    cleaned = _CONTROL_CHARS_RE.sub(" ", text)
    cleaned = _SECRET_RE.sub("[REDACTED]", cleaned)
    cleaned = _INJECTION_RE.sub("[FILTERED_DIRECTIVE]", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max(0, max_chars - 3)].rstrip() + "..."
    return cleaned


def _sanitize_assistant_answer(answer: Any) -> str:
    """Remove prior evidence IDs and source footers before storing as turn summary."""
    if not isinstance(answer, str):
        return ""
    without_footer = _SOURCES_FOOTER_RE.sub("", answer)
    without_tags = _EVIDENCE_TAG_RE.sub("", without_footer)
    return sanitize_history_text(without_tags, MAX_ASSISTANT_TEXT_CHARS)


def _extract_entities_from_trace(trace: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Extract safe, compact entity references (books, availability, SOP titles) from trace."""
    if not isinstance(trace, list):
        return []
    entities: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for step in trace:
        if not isinstance(step, dict):
            continue
        action = step.get("action")
        obs = step.get("observation")
        if not isinstance(obs, dict):
            continue

        if action == "search_books" and obs.get("status", "OK") == "OK":
            catalog_source = sanitize_history_text(obs.get("source", ""), 80)
            for idx, book in enumerate(obs.get("books", [])[:MAX_ENTITIES_PER_TURN], start=1):
                if not isinstance(book, dict):
                    continue
                book_id = sanitize_history_text(str(book.get("book_id") or ""), 64)
                title = sanitize_history_text(book.get("title") or "", 180)
                raw_authors = book.get("authors") or book.get("author") or []
                if isinstance(raw_authors, list):
                    authors = [sanitize_history_text(a, 80) for a in raw_authors[:4] if isinstance(a, str)]
                elif isinstance(raw_authors, str):
                    authors = [sanitize_history_text(raw_authors, 120)]
                else:
                    authors = []
                key = ("book", book_id or title)
                if (book_id or title) and key not in seen:
                    seen.add(key)
                    entities.append({
                        "type": "book",
                        "rank": idx,
                        "book_id": book_id or None,
                        "title": title,
                        "authors": [a for a in authors if a],
                        "publication_year": book.get("publication_year")
                        if isinstance(book.get("publication_year"), int) else None,
                        "catalog_source": catalog_source or None,
                    })

        elif action == "check_availability":
            book = obs.get("book")
            if isinstance(book, dict):
                book_id = sanitize_history_text(str(book.get("book_id") or ""), 64)
                title = sanitize_history_text(book.get("title") or "", 180)
                key = ("availability", book_id or title)
                if key not in seen:
                    seen.add(key)
                    entities.append({
                        "type": "availability",
                        "book_id": book_id or None,
                        "title": title or None,
                        "status": sanitize_history_text(obs.get("status", ""), 32),
                        "available_stock": book.get("available_stock")
                        if isinstance(book.get("available_stock"), int) else None,
                        "shelf_location": sanitize_history_text(book.get("shelf_location") or "", 64) or None,
                    })

        elif action == "rag_search" and obs.get("status", "OK") == "OK":
            for src in obs.get("sources", [])[:3]:
                if not isinstance(src, dict):
                    continue
                doc = sanitize_history_text(src.get("source") or "", 120)
                chunk = src.get("chunk_index")
                key = ("sop", f"{doc}#{chunk}")
                if doc and key not in seen:
                    seen.add(key)
                    entities.append({
                        "type": "sop",
                        "document": doc,
                        "chunk_index": chunk if isinstance(chunk, int) else None,
                    })

    return entities[:MAX_ENTITIES_PER_TURN]


@dataclass
class ConversationTurn:
    """Single sanitized turn stored in session memory."""
    user: str
    assistant: str
    status: str
    entities: list[dict[str, Any]] = field(default_factory=list)

    def to_prompt_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "user": self.user,
            "assistant_summary": self.assistant,
            "status": self.status,
        }
        if self.entities:
            payload["referenced_entities"] = self.entities
        return payload


class ConversationMemory:
    """Per-session bounded conversation history with injection and size guardrails."""

    def __init__(
        self,
        *,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
    ) -> None:
        if max_turns < 1 or max_context_chars < 200:
            raise ValueError("Invalid memory bounds")
        self.max_turns = max_turns
        self.max_context_chars = max_context_chars
        self._turns: list[ConversationTurn] = []

    def add_turn(self, query: str, response: dict[str, Any]) -> None:
        """Record a completed turn using sanitized text and structured entities only."""
        user_text = sanitize_history_text(query, MAX_USER_TEXT_CHARS)
        if not user_text:
            return
        status = str(response.get("status") or "ERROR")
        # Do not pollute conversation context with transient transport/rate-limit errors.
        if status in {"ERROR", "RATE_LIMITED", "BUSY", "CANCELLED"}:
            return
        assistant_text = _sanitize_assistant_answer(response.get("answer", ""))
        entities = _extract_entities_from_trace(response.get("trace"))
        self._turns.append(
            ConversationTurn(
                user=user_text,
                assistant=assistant_text,
                status=status,
                entities=entities,
            )
        )
        if len(self._turns) > self.max_turns:
            self._turns = self._turns[-self.max_turns :]

    def build_context(self) -> list[dict[str, Any]]:
        """Return recent turns ordered oldest-to-newest within max_context_chars."""
        if not self._turns:
            return []
        selected: list[dict[str, Any]] = []
        used_chars = 0
        for turn in reversed(self._turns):
            item = turn.to_prompt_dict()
            # Estimate serialized length conservatively.
            item_chars = len(str(item))
            if selected and used_chars + item_chars > self.max_context_chars:
                break
            if not selected and item_chars > self.max_context_chars:
                item["assistant_summary"] = item["assistant_summary"][:200]
                item.pop("referenced_entities", None)
            selected.append(item)
            used_chars += item_chars
        selected.reverse()
        return selected

    def snapshot(self) -> list[dict[str, Any]]:
        """Return a detached copy of stored turns for inspection/testing."""
        return [turn.to_prompt_dict() for turn in self._turns]

    def clear(self) -> None:
        """Remove all stored turns for this session."""
        self._turns.clear()

    def __len__(self) -> int:
        return len(self._turns)
