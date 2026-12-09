"""自适应并发上限：模型端说“忙”就减半，顺利时慢慢加。

几百个智能体同时决策时，一口气把请求全发出去，模型端会大量返回 429。这里用 AIMD
（加性增、乘性减）找一个合适的并发数：

- 收到过载回答，上限减半。同一批在旧上限下发出的请求，再多的过载也只算一次。
- 上限确实被用满（排队或在途过半）时，每成功一次加 increase / 上限，相当于每轮加 increase。
- 等待按先来后到，超时就放弃。
"""
from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator


@dataclass
class Permit:
    epoch: int
    outcome: str = "ok"  # ok / overload / error

    def mark(self, outcome: str) -> None:
        self.outcome = outcome


class AdaptiveLimiter:
    def __init__(self, start: int = 16, minimum: int = 1, maximum: int = 256, increase: float = 1.0,
                 adaptive: bool = True):
        if not (1 <= minimum <= start <= maximum):
            raise ValueError("需要 1 <= minimum <= start <= maximum")
        self.limit = float(start)
        self.minimum, self.maximum, self.increase, self.adaptive = minimum, maximum, increase, adaptive
        self.inflight = 0
        self.epoch = 0
        self._queue: deque[object] = deque()
        self._cond = threading.Condition()
        self.peak_inflight = 0
        self.decreases = 0

    def acquire(self, timeout: float | None = None) -> Permit | None:
        deadline = None if timeout is None else time.monotonic() + timeout
        ticket = object()
        with self._cond:
            self._queue.append(ticket)
            try:
                while not (self._queue[0] is ticket and self.inflight < int(self.limit)):
                    remaining = None if deadline is None else deadline - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        return None
                    self._cond.wait(remaining)
                self.inflight += 1
                self.peak_inflight = max(self.peak_inflight, self.inflight)
                return Permit(self.epoch)
            finally:
                self._queue.remove(ticket)
                self._cond.notify_all()

    def release(self, permit: Permit) -> None:
        with self._cond:
            self.inflight -= 1
            if self.adaptive:
                if permit.outcome == "overload":
                    if permit.epoch == self.epoch:
                        self.limit = max(float(self.minimum), self.limit / 2)
                        self.epoch += 1
                        self.decreases += 1
                elif permit.outcome == "ok":
                    busy = self.inflight + 1 + len(self._queue) >= self.limit / 2
                    if busy:
                        self.limit = min(float(self.maximum), self.limit + self.increase / self.limit)
            self._cond.notify_all()

    @contextmanager
    def permit(self, timeout: float | None = None) -> Iterator[Permit]:
        p = self.acquire(timeout)
        if p is None:
            raise TimeoutError("等待并发许可超时")
        try:
            yield p
        except BaseException:
            if p.outcome == "ok":
                p.mark("error")
            raise
        finally:
            self.release(p)
