"""Non-Blocking Async Memory Consolidation & ADK ``AsyncMemoryCrystalPlugin``.

Decouples semantic memory generation from the user response path:
- ``AsyncMemoryConsolidator`` accepts session snapshots via a bounded
  ``asyncio.Queue`` (``put_nowait`` -> returns in <1ms without blocking the caller).
- Background ``asyncio.create_task`` worker scrubs EVERY session event and state
  value through ``PIIScrubber`` BEFORE writing to SQLite or Vertex AI Memory Bank.
- Executes ``await memory_service.add_session_to_memory(scrubbed_session)`` inside
  an OpenTelemetry child span ``memory.async_consolidate`` and emits structured
  JSON log ``memory.crystal_forged``.
- ``AsyncMemoryCrystalPlugin(BasePlugin)`` hooks ``after_agent_callback`` to
  enqueue consolidation transparently and drains cleanly on ``close()``.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Any, Final

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.events.event import Event
from google.adk.memory.base_memory_service import BaseMemoryService
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.sessions.session import Session
from google.genai import types

from starlight_steward.observability.logging import get_observability_logger
from starlight_steward.observability.tracing import (
    observatory_span,
    set_scrubbed_span_attributes,
)
from starlight_steward.security.pii_redactor import PIIScrubber

_LOGGER = get_observability_logger("starlight_steward.memory.async_consolidator")

SPAN_MEMORY_ASYNC_CONSOLIDATE: Final[str] = "memory.async_consolidate"


def _scrub_session_snapshot(
    session: Session,
    scrubber: PIIScrubber,
) -> tuple[Session, int, list[str]]:
    """Create a deep, PII-scrubbed copy of ``session`` before persistence."""
    total_redactions = 0
    redacted_types: set[str] = set()

    scrubbed_state, state_meta = scrubber.scrub_payload(
        dict(session.state),
        emit_audit_log=False,
    )
    total_redactions += state_meta.redaction_count
    redacted_types.update(state_meta.redacted_types)

    scrubbed_events: list[Event] = []
    for evt in session.events:
        if evt.content is None or not evt.content.parts:
            scrubbed_events.append(evt.model_copy(deep=True))
            continue

        new_parts: list[types.Part] = []
        for part in evt.content.parts:
            if isinstance(part.text, str) and part.text:
                cleaned_text, part_meta = scrubber.scrub_text(
                    part.text,
                    emit_audit_log=False,
                )
                total_redactions += part_meta.redaction_count
                redacted_types.update(part_meta.redacted_types)
                new_parts.append(part.model_copy(update={"text": cleaned_text}))
            else:
                new_parts.append(part.model_copy(deep=True))

        new_content = evt.content.model_copy(update={"parts": new_parts})
        scrubbed_events.append(evt.model_copy(update={"content": new_content}))

    scrubbed_session = session.model_copy(
        update={
            "state": scrubbed_state if isinstance(scrubbed_state, dict) else {},
            "events": scrubbed_events,
        }
    )
    return scrubbed_session, total_redactions, sorted(redacted_types)


class AsyncMemoryConsolidator:
    """Bounded-queue background worker consolidating PII-scrubbed sessions into memory."""

    def __init__(
        self,
        memory_service: BaseMemoryService,
        *,
        scrubber: PIIScrubber | None = None,
        max_queue_size: int = 128,
    ) -> None:
        self._memory_service = memory_service
        self._scrubber = scrubber or PIIScrubber()
        self._max_queue_size = max(1, max_queue_size)
        self._queue: asyncio.Queue[Session] | None = None
        self._worker_task: asyncio.Task[None] | None = None
        self._closed = False
        self._enqueued_count = 0
        self._forged_count = 0
        self._dropped_count = 0
        self._error_count = 0

    def _ensure_worker_started(self) -> asyncio.Queue[Session]:
        if self._queue is None:
            self._queue = asyncio.Queue(maxsize=self._max_queue_size)
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(
                self._worker_loop(),
                name="starlight_memory_consolidator",
            )
        return self._queue

    def enqueue_session_consolidation(self, session: Session) -> bool:
        """Non-blocking enqueue of ``session`` for background PII-scrubbed consolidation.

        Returns ``True`` if queued immediately, or ``False`` if closed, no running
        event loop exists, or the bounded queue is saturated.
        """
        if self._closed:
            return False
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            _LOGGER.warning(
                "memory_consolidation_skipped_no_event_loop",
                session_id=session.id,
            )
            return False

        queue = self._ensure_worker_started()
        # Capture shallow snapshot of events/state synchronously without blocking
        snapshot = session.model_copy(
            update={
                "events": list(session.events),
                "state": dict(session.state),
            }
        )
        try:
            queue.put_nowait(snapshot)
            self._enqueued_count += 1
            return True
        except asyncio.QueueFull:
            self._dropped_count += 1
            _LOGGER.warning(
                "memory_consolidation_queue_full",
                session_id=session.id,
                max_queue_size=self._max_queue_size,
            )
            return False

    async def _process_session(self, session: Session) -> None:
        started = time.monotonic()
        with observatory_span(
            SPAN_MEMORY_ASYNC_CONSOLIDATE,
            attributes={
                "observatory.session_id": session.id,
                "observatory.app_name": session.app_name,
                "observatory.memory.backend": type(self._memory_service).__name__,
                "observatory.event_count": len(session.events),
            },
            scrubber=self._scrubber,
        ) as span:
            scrubbed_session, redaction_count, redacted_types = _scrub_session_snapshot(
                session,
                self._scrubber,
            )
            await self._memory_service.add_session_to_memory(scrubbed_session)
            duration_ms = round((time.monotonic() - started) * 1000.0, 3)
            set_scrubbed_span_attributes(
                span,
                {
                    "observatory.pii_redaction_count": redaction_count,
                    "observatory.pii_redacted_types": redacted_types,
                    "observatory.duration_ms": duration_ms,
                },
                scrubber=self._scrubber,
            )
            self._forged_count += 1
            _LOGGER.info(
                "memory.crystal_forged",
                session_id=session.id,
                agent_name="async_memory_consolidator",
                execution_outcome="succeeded",
                duration_ms=duration_ms,
                backend=type(self._memory_service).__name__,
                events_processed=len(scrubbed_session.events),
                pii_redaction_count=redaction_count,
                pii_redacted_types=redacted_types,
            )

    async def _worker_loop(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            session = await queue.get()
            try:
                await self._process_session(session)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._error_count += 1
                _LOGGER.error(
                    "memory_consolidation_failed",
                    session_id=session.id,
                    execution_outcome="recovered_error",
                    error_type=type(exc).__name__,
                )
            finally:
                queue.task_done()

    async def drain_and_close(self, timeout_s: float = 5.0) -> None:
        """Wait up to ``timeout_s`` for queued consolidations to finish, then stop worker."""
        self._closed = True
        if self._queue is not None:
            with suppress(TimeoutError):
                await asyncio.wait_for(self._queue.join(), timeout=timeout_s)
        if self._worker_task is not None and not self._worker_task.done():
            self._worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker_task
        self._worker_task = None

    def stats(self) -> dict[str, Any]:
        """Return non-sensitive queue and consolidation counters."""
        return {
            "enqueued_count": self._enqueued_count,
            "forged_count": self._forged_count,
            "dropped_count": self._dropped_count,
            "error_count": self._error_count,
            "pending_queue_size": self._queue.qsize() if self._queue is not None else 0,
            "closed": self._closed,
        }


class AsyncMemoryCrystalPlugin(BasePlugin):
    """ADK ``BasePlugin`` enqueueing non-blocking background memory consolidation after agent turns."""

    def __init__(
        self,
        consolidator: AsyncMemoryConsolidator,
        *,
        name: str = "async_memory_crystal_plugin",
    ) -> None:
        super().__init__(name=name)
        self._consolidator = consolidator

    @property
    def consolidator(self) -> AsyncMemoryConsolidator:
        return self._consolidator

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        _ = agent
        session = getattr(callback_context, "session", None)
        if isinstance(session, Session):
            self._consolidator.enqueue_session_consolidation(session)
        return None

    async def close(self) -> None:
        await self._consolidator.drain_and_close()
