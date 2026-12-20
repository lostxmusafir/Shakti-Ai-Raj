"""Live analysis events: one run, any number of listeners.

Each run keeps a short in-memory event history so a browser that reconnects (page
refresh, second tab, dropped connection) replays what it missed instead of
competing with other listeners for events on a single queue.
"""
import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Set

# Finished runs are kept briefly so a late subscriber still sees the ending.
MAX_FINISHED_RUNS = 100


class AnalysisCancelled(Exception):
    """Raised inside a run at the next checkpoint after the user stops it."""


class _Run:
    __slots__ = ("history", "subscribers", "closed")

    def __init__(self) -> None:
        self.history: List[Dict[str, Any]] = []
        self.subscribers: Set[asyncio.Queue] = set()
        self.closed = False


class AnalysisEventHub:
    def __init__(self, max_finished: int = MAX_FINISHED_RUNS) -> None:
        self._runs: "OrderedDict[str, _Run]" = OrderedDict()
        self._max_finished = max_finished

    def open(self, analysis_id: str) -> None:
        """Start (or restart, when a paused run resumes) the event stream for a run."""
        previous = self._runs.pop(analysis_id, None)
        if previous is not None:
            self._finish(previous)
        self._runs[analysis_id] = _Run()

    def has(self, analysis_id: str) -> bool:
        return analysis_id in self._runs

    def is_live(self, analysis_id: str) -> bool:
        run = self._runs.get(analysis_id)
        return run is not None and not run.closed

    def publish(self, analysis_id: str, event_type: str, data: Dict[str, Any]) -> None:
        run = self._runs.get(analysis_id)
        if run is None or run.closed:
            return
        event = {
            "type": event_type,
            "data": data,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        run.history.append(event)
        for queue in run.subscribers:
            queue.put_nowait(event)

    def close(self, analysis_id: str) -> None:
        run = self._runs.get(analysis_id)
        if run is None or run.closed:
            return
        self._finish(run)
        finished = [key for key, item in self._runs.items() if item.closed]
        for key in finished[: max(0, len(finished) - self._max_finished)]:
            del self._runs[key]

    @staticmethod
    def _finish(run: _Run) -> None:
        if run.closed:
            return
        run.closed = True
        for queue in run.subscribers:
            queue.put_nowait(None)

    async def subscribe(
        self, analysis_id: str, heartbeat_seconds: float = 15.0
    ) -> AsyncIterator[Optional[Dict[str, Any]]]:
        """Yield past then live events. Yields None as a heartbeat while idle."""
        run = self._runs.get(analysis_id)
        if run is None:
            return
        queue: asyncio.Queue = asyncio.Queue()
        for event in run.history:
            queue.put_nowait(event)
        if run.closed:
            queue.put_nowait(None)
        else:
            run.subscribers.add(queue)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                except asyncio.TimeoutError:
                    yield None
                    continue
                if event is None:
                    return
                yield event
        finally:
            run.subscribers.discard(queue)


event_hub = AnalysisEventHub()
