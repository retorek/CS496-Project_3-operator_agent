"""One graph run per browser tab, moved forward through its pauses (stages 7 and 9).

The graph runs in a worker thread (`run.io_bound`) so the page stays live while it works.
Log lines from that run are copied into this tab's live log, and only this tab's.
"""
import contextvars
import logging
import uuid
from collections import deque

from langgraph.types import Command

from core import log
from core.config import get_settings
from graph.graph import build_graph

_current = contextvars.ContextVar("session_id", default=None)  # which tab a log line belongs to


class _TabHandler(logging.Handler):
    """Keeps the log lines emitted while this tab's run is working."""

    def __init__(self, session_id: str, lines: deque):
        super().__init__()
        self.session_id, self.lines = session_id, lines

    def emit(self, record: logging.LogRecord) -> None:
        if _current.get() == self.session_id:
            self.lines.append((getattr(record, "owner", "SYSTEM"), record.getMessage()))


class Session:
    def __init__(self):
        self.id = uuid.uuid4().hex
        self.lines: deque = deque(maxlen=500)  # drained into the page by a timer
        self.handler = _TabHandler(self.id, self.lines)
        logging.getLogger("operator").addHandler(self.handler)
        self.reset()

    def reset(self) -> None:
        self.graph = self.config = self.pending = None
        self.state: dict | None = None
        self.busy = False

    def close(self) -> None:
        logging.getLogger("operator").removeHandler(self.handler)

    def user(self, message: str) -> None:
        """A user action: to the terminal and to this tab's log."""
        token = _current.set(self.id)
        log.user(message)
        _current.reset(token)

    # --- called in a worker thread ---
    def start(self, state: dict) -> None:
        settings = get_settings(dry=True)
        self.graph = build_graph(settings)  # its checkpointer keeps the run
        self.config = {"configurable": {"thread_id": self.id},
                       "recursion_limit": settings.max_steps + 20}
        self._run(state)

    def resume(self, answer: dict) -> None:
        self._run(Command(resume=answer))

    def _run(self, value) -> None:
        _current.set(self.id)  # LangGraph copies the context into its own threads
        paused = self.graph.invoke(value, self.config).get("__interrupt__")
        self.state = self.graph.get_state(self.config).values
        self.pending = paused[0].value if paused else None
        if not paused:
            log.system(f"run ended: {self.state.get('stop_reason')}")

    @property
    def stage(self) -> str | None:
        """"user_decides", "review", or None (no run, or run ended)."""
        return (self.pending or {}).get("stage")
