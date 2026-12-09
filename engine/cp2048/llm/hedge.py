"""对冲请求：一个请求迟迟不回，就再发一份一模一样的，谁先回用谁。

每年要等所有智能体都决定完才能结算，所以一年的耗时由最慢的那个请求决定。
对冲专门对付这种长尾。为了不把请求量翻倍，备份请求受预算限制：
每发出一个主请求，攒 budget 个令牌（默认 0.05，即最多多发 5%），最多攒 burst 个。

等待多久再发备份：固定的 delay，或者最近主请求耗时的某个分位数（默认 0.95），
样本不足 min_samples 时不对冲。
"""
from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Callable, TypeVar

T = TypeVar("T")


class Hedger:
    def __init__(self, delay: float | None = None, quantile: float = 0.95, min_samples: int = 30,
                 window: int = 500, budget: float = 0.05, burst: float = 20.0, max_workers: int = 512):
        self.delay, self.quantile, self.min_samples = delay, quantile, min_samples
        self.budget, self.burst = budget, burst
        self._latencies: deque[float] = deque(maxlen=window)
        self._tokens = 0.0
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="hedge")
        self.backups = self.backup_wins = 0

    def current_delay(self) -> float | None:
        if self.delay is not None:
            return self.delay
        with self._lock:
            if len(self._latencies) < self.min_samples:
                return None
            ordered = sorted(self._latencies)
        return ordered[min(len(ordered) - 1, int(self.quantile * len(ordered)))]

    def _take_token(self) -> bool:
        with self._lock:
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            return False

    def call(self, attempt: Callable[[], T]) -> T:
        delay = self.current_delay()
        started = time.monotonic()

        def primary() -> T:
            result = attempt()
            with self._lock:
                self._latencies.append(time.monotonic() - started)
            return result

        with self._lock:
            self._tokens = min(self.burst, self._tokens + self.budget)
        first: Future = self._pool.submit(primary)
        if delay is None:
            return first.result()
        done, _ = wait([first], timeout=delay)
        if done or not self._take_token():
            return first.result()

        self.backups += 1
        second: Future = self._pool.submit(attempt)
        pending = {first, second}
        error: BaseException | None = None
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for fut in done:
                exc = fut.exception()
                if exc is None:
                    if fut is second:
                        self.backup_wins += 1
                    return fut.result()
                error = exc
        assert error is not None
        raise error

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
