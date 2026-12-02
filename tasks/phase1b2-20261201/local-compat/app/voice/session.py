"""Submit backend-owned voice turns on the application's event loop."""
import asyncio
from collections.abc import Awaitable, Callable


class VoiceSession:
    def __init__(self, submit: Callable[[str], Awaitable[str]]):
        self.loop = asyncio.get_running_loop()
        self.submit = submit
        self.closed = False
        self.active = set()

    async def reply(self, text, stopped):
        # Capture and transcription run on a separate thread. Conversation
        # reservations, model cancellation and shutdown belong to the ASGI loop.
        future = asyncio.run_coroutine_threadsafe(self._turn(text, stopped), self.loop)
        return await asyncio.wrap_future(future)

    async def _turn(self, text, stopped):
        if self.closed or stopped.is_set():
            raise asyncio.CancelledError()
        task = asyncio.current_task()
        self.active.add(task)
        try:
            return await self.submit(text)
        finally:
            self.active.discard(task)

    def interrupt(self):
        if not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._cancel_active)

    def _cancel_active(self):
        for task in tuple(self.active):
            if not task.cancelling():
                task.cancel()

    async def close(self):
        self.closed = True
        self._cancel_active()
        await asyncio.gather(*self.active, return_exceptions=True)
