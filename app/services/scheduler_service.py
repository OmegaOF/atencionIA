import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, seconds: int, callback: Callable[[], Awaitable[object]]):
        self.seconds = seconds
        self.callback = callback
        self.task: asyncio.Task | None = None

    async def loop(self) -> None:
        while True:
            await asyncio.sleep(self.seconds)
            try:
                await self.callback()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error del scheduler")

    def start(self) -> None:
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self.loop())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
