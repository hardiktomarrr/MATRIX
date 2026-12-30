import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock, Thread

from matrix.core.assistant import Assistant
from matrix.core.events import EventBus, HealthChanged, SessionStateChanged
from matrix.core.health import check_health
from matrix.core.session import Session, State
from matrix.security.redaction import Code
from matrix.tools.runtime import Runtime


class Orchestrator:
    """Own the asyncio loop and admit only one diagnostic job at a time."""

    def __init__(
        self,
        session: Session,
        bus: EventBus,
        path: Path,
        logger: logging.LoggerAdapter,
        *,
        deadline: float = 3.0,
        voice=None,
    ):
        self.assistant = Assistant(
            bus,
            path.with_name("primary-ai.json"),
            voice=voice,
            tools=Runtime(session, path.with_name("primary-actions.json")),
            logger=logger,
        )
        self.session = session
        self._bus = bus
        self._path = path
        self._logger = logger
        self._deadline = deadline
        self._lock = Lock()
        self._closed = False
        self._busy = True
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread = Thread(target=self._run, name="matrix-session")

    def start(self) -> None:
        self._thread.start()

    def refresh(self) -> bool:
        with self._lock:
            if self._closed or self._busy or self._loop is None:
                return False
            self._busy = True
            self._loop.call_soon_threadsafe(self._requested.set)
            return True

    def stop(self) -> None:
        with self._lock:
            self._closed = True
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._task.cancel)

    def join(self, timeout: float = 4.0) -> bool:
        """Only after the Qt event loop exits."""
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self) -> None:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="matrix-health") as pool:
            asyncio.run(self._serve(pool))

    async def _serve(self, pool: ThreadPoolExecutor) -> None:
        loop = asyncio.get_running_loop()
        self._requested = asyncio.Event()
        self._requested.set()
        with self._lock:
            if self._closed:
                return
            self._loop = loop
            self._task = asyncio.current_task()
        opening = asyncio.create_task(self.assistant.open())
        try:
            while True:
                await self._requested.wait()
                self._requested.clear()
                self._bus.publish(SessionStateChanged(State.CHECKING))
                work = loop.run_in_executor(
                    pool, check_health, self._path, self.session.capabilities
                )
                try:
                    rows = await asyncio.wait_for(asyncio.shield(work), self._deadline)
                except Exception:
                    self._logger.error(Code.FAILED)
                    if not work.done():
                        # Keep admission closed until the system call returns. Discard
                        # late data and never queue behind a blocked worker.
                        self._bus.publish(
                            HealthChanged((("Diagnostics", "Waiting for the local check to stop"),))
                        )
                        self._bus.publish(SessionStateChanged(State.TIMED_OUT))
                        await asyncio.gather(work, return_exceptions=True)
                    rows = (("Diagnostics", "Unavailable · Retry checks"),)
                    state = State.ERROR
                else:
                    self._logger.info(Code.CHECKED)
                    state = State.IDLE
                with self._lock:
                    self._busy = False
                self._bus.publish(HealthChanged(rows))
                self._bus.publish(SessionStateChanged(state))
        except asyncio.CancelledError:
            pass
        finally:
            await opening
            await self.assistant.close()
            with self._lock:
                self._loop = None
