from __future__ import annotations

import asyncio
import threading


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def reset(self) -> None:
        self._event.clear()

    def wait_cancelled(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout=timeout)


current_token = CancelToken()

class ResponseStopped(Exception):
    """An authenticated stop or a local kill switch interrupted a response."""


class RunningResponses:
    """Cancel model/TTS work without cancelling its HTTP or WebSocket connection."""

    def __init__(self):
        self._lock = threading.Lock()
        self._active: dict[asyncio.Task, bool] = {}

    async def run(self, coroutine):
        task = asyncio.create_task(coroutine)
        with self._lock:
            self._active[task] = False
        try:
            return await task
        except asyncio.CancelledError:
            with self._lock:
                stopped = self._active[task]
            if stopped and not asyncio.current_task().cancelling():
                raise ResponseStopped from None
            raise
        finally:
            with self._lock:
                del self._active[task]

    def cancel(self):
        try:
            caller = asyncio.current_task()
        except RuntimeError:
            caller = None  # A local hotkey may fire on another thread.
        with self._lock:
            for task in self._active:
                if task is not caller and not self._active[task]:
                    self._active[task] = True
                    task.get_loop().call_soon_threadsafe(task.cancel)


running_responses = RunningResponses()
