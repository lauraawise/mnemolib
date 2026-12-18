"""Per-session isolation, gr.State helpers, bounded LRU/TTL eviction, and reset cancellation."""
from __future__ import annotations

import asyncio
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable

from memory import ConversationMemory, DEFAULT_MAX_CONTEXT_CHARS, DEFAULT_MAX_TURNS

DEFAULT_MAX_SESSIONS = 256
DEFAULT_SESSION_TTL_SECONDS = 3600.0


@dataclass
class RequestHandle:
    """Tracks one in-flight backend request for safe reset/cancellation handling."""

    session_id: str
    generation: int
    context: list[dict[str, Any]]
    cancel_event: asyncio.Event | None = None
    task: asyncio.Task[Any] | None = None

    @property
    def is_cancelled(self) -> bool:
        return self.cancel_event is not None and self.cancel_event.is_set()


@dataclass
class SessionRecord:
    """Isolated state for a single user/browser session."""

    session_id: str
    memory: ConversationMemory
    generation: int = 0
    last_accessed: float = field(default_factory=time.monotonic)
    _handles: dict[int, RequestHandle] = field(default_factory=dict)


class SessionManager:
    """Thread-safe, bounded session registry preventing cross-user history leakage."""

    def __init__(
        self,
        *,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        ttl_seconds: float = DEFAULT_SESSION_TTL_SECONDS,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_sessions < 1 or ttl_seconds <= 0:
            raise ValueError("Invalid session manager limits")
        self.max_sessions = max_sessions
        self.ttl_seconds = ttl_seconds
        self.max_turns = max_turns
        self.max_context_chars = max_context_chars
        self._clock = clock
        self._lock = threading.RLock()
        self._sessions: OrderedDict[str, SessionRecord] = OrderedDict()

    def _prune_locked(self, now: float) -> None:
        expired = [
            sid
            for sid, rec in self._sessions.items()
            if (now - rec.last_accessed) > self.ttl_seconds and not rec._handles
        ]
        for sid in expired:
            self._sessions.pop(sid, None)

        while len(self._sessions) >= self.max_sessions:
            # Prefer evicting oldest idle session first.
            evict_sid = next(
                (sid for sid, rec in self._sessions.items() if not rec._handles),
                None,
            )
            if evict_sid is None:
                evict_sid = next(iter(self._sessions))
            self._sessions.pop(evict_sid, None)

    def _new_memory(self) -> ConversationMemory:
        return ConversationMemory(
            max_turns=self.max_turns,
            max_context_chars=self.max_context_chars,
        )

    def _get_or_create_locked(self, session_id: str | None) -> SessionRecord:
        now = self._clock()
        if session_id and session_id in self._sessions:
            rec = self._sessions[session_id]
            if (now - rec.last_accessed) <= self.ttl_seconds or rec._handles:
                rec.last_accessed = now
                self._sessions.move_to_end(session_id)
                return rec
            self._sessions.pop(session_id, None)

        self._prune_locked(now)
        sid = session_id if (isinstance(session_id, str) and session_id.strip()) else secrets.token_urlsafe(16)
        rec = SessionRecord(session_id=sid, memory=self._new_memory(), last_accessed=now)
        self._sessions[sid] = rec
        return rec

    @staticmethod
    def extract_session_id(session: str | dict[str, Any] | None) -> str | None:
        """Accept either a raw session_id string or a gr.State dict {'session_id': ...}."""
        if isinstance(session, str):
            cleaned = session.strip()
            return cleaned or None
        if isinstance(session, dict):
            sid = session.get("session_id")
            if isinstance(sid, str) and sid.strip():
                return sid.strip()
        return None

    def create_session(self) -> str:
        """Allocate and register a fresh isolated session ID."""
        with self._lock:
            rec = self._get_or_create_locked(None)
            return rec.session_id

    def ensure_session_state(self, state: dict[str, Any] | str | None = None) -> dict[str, str]:
        """Return a gr.State-compatible dict backed by a valid session record."""
        sid = self.extract_session_id(state)
        with self._lock:
            rec = self._get_or_create_locked(sid)
            return {"session_id": rec.session_id}

    def begin_request(self, session: str | dict[str, Any] | None) -> RequestHandle:
        """Snapshot current session context and generation for an incoming request."""
        sid = self.extract_session_id(session)
        with self._lock:
            rec = self._get_or_create_locked(sid)
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            cancel_event = asyncio.Event() if loop is not None else None
            try:
                current_task = asyncio.current_task()
            except RuntimeError:
                current_task = None
            handle = RequestHandle(
                session_id=rec.session_id,
                generation=rec.generation,
                context=rec.memory.build_context(),
                cancel_event=cancel_event,
                task=current_task,
            )
            rec._handles[id(handle)] = handle
            return handle

    def is_current(self, handle: RequestHandle) -> bool:
        """Return True iff the session has not been reset since this request started."""
        with self._lock:
            rec = self._sessions.get(handle.session_id)
            if rec is None:
                return False
            return rec.generation == handle.generation and not handle.is_cancelled

    def commit_turn(self, handle: RequestHandle, query: str, response: dict[str, Any]) -> bool:
        """Persist turn to session memory only if the session was not reset mid-flight."""
        with self._lock:
            rec = self._sessions.get(handle.session_id)
            if rec is None or rec.generation != handle.generation or handle.is_cancelled:
                return False
            rec.last_accessed = self._clock()
            rec.memory.add_turn(query, response)
            self._sessions.move_to_end(handle.session_id)
            return True

    def end_request(self, handle: RequestHandle) -> None:
        """Detach an in-flight handle after request completion or cancellation."""
        with self._lock:
            rec = self._sessions.get(handle.session_id)
            if rec is not None:
                rec._handles.pop(id(handle), None)

    def reset_session(self, session: str | dict[str, Any] | None) -> str:
        """Clear session memory immediately and cancel any in-flight request for this session."""
        sid = self.extract_session_id(session)
        with self._lock:
            rec = self._get_or_create_locked(sid)
            rec.generation += 1
            rec.memory.clear()
            rec.last_accessed = self._clock()
            handles = list(rec._handles.values())
            for handle in handles:
                if handle.cancel_event is not None:
                    try:
                        loop = handle.task.get_loop() if handle.task is not None else None
                        if loop is not None and loop.is_running():
                            loop.call_soon_threadsafe(handle.cancel_event.set)
                        else:
                            handle.cancel_event.set()
                    except RuntimeError:
                        pass
            return rec.session_id

    def get_history(self, session: str | dict[str, Any] | None) -> list[dict[str, Any]]:
        """Return a detached snapshot of stored turns for the given session."""
        sid = self.extract_session_id(session)
        if not sid:
            return []
        with self._lock:
            rec = self._sessions.get(sid)
            if rec is None:
                return []
            rec.last_accessed = self._clock()
            self._sessions.move_to_end(sid)
            return rec.memory.snapshot()

    def session_count(self) -> int:
        with self._lock:
            return len(self._sessions)


_DEFAULT_SESSION_MANAGER = SessionManager()


def get_session_manager() -> SessionManager:
    """Return the process-wide isolated SessionManager registry."""
    return _DEFAULT_SESSION_MANAGER


def create_session_state(manager: SessionManager | None = None) -> dict[str, str]:
    """Create a new gr.State-compatible session dict: {'session_id': ...}."""
    mgr = manager or _DEFAULT_SESSION_MANAGER
    return {"session_id": mgr.create_session()}


def reset_session_state(
    session: str | dict[str, Any] | None = None,
    manager: SessionManager | None = None,
) -> dict[str, str]:
    """Reset the session's conversation state and return a clean gr.State dict."""
    mgr = manager or _DEFAULT_SESSION_MANAGER
    sid = mgr.reset_session(session)
    if isinstance(session, dict):
        session["session_id"] = sid
    return {"session_id": sid}
