"""微批：把同一时刻排队的请求凑成一批发出去。

适合本地部署、自己支持批量接口的模型服务（一次前向算多条）。每个调用者仍然只拿到自己那条结果，
结果按批内的键对回，不按位置。远端按条计费、延迟本来就高的服务，批量往往更慢，不要开。

send_many(requests) 必须返回与 requests 等长的列表，每一项是回答文本或一个异常。
"""
from __future__ import annotations

import queue
import threading
import time
from concurrent.futures import Future
from typing import Any, Callable, Mapping, Sequence

SendMany = Callable[[Sequence[Mapping[str, Any]]], Sequence["str | BaseException"]]


class MicroBatcher:
    def __init__(self, send_many: SendMany, max_items: int = 16, max_wait: float = 0.005, senders: int = 2):
        if max_items < 1:
            raise ValueError("max_items 至少为 1")
        self.send_many, self.max_items, self.max_wait = send_many, max_items, max_wait
        self._queue: "queue.Queue[tuple[Mapping[str, Any], Future] | None]" = queue.Queue()
        self._threads = [threading.Thread(target=self._loop, daemon=True, name=f"batcher-{i}")
                         for i in range(senders)]
        self.batches = 0
        self.items = 0
        for t in self._threads:
            t.start()

    def complete(self, request: Mapping[str, Any]) -> str:
        fut: Future = Future()
        self._queue.put((request, fut))
        return fut.result()

    def _loop(self) -> None:
        while True:
            first = self._queue.get()
            if first is None:
                return
            batch = [first]
            deadline = time.monotonic() + self.max_wait
            while len(batch) < self.max_items:
                remaining = deadline - time.monotonic()
                try:
                    item = self._queue.get(timeout=max(0.0, remaining)) if remaining > 0 else self._queue.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    self._queue.put(None)  # 让其他发送线程也退出
                    break
                batch.append(item)
            self._send(batch)

    def _send(self, batch: list[tuple[Mapping[str, Any], Future]]) -> None:
        self.batches += 1
        self.items += len(batch)
        try:
            results = list(self.send_many([req for req, _ in batch]))
            if len(results) != len(batch):
                raise RuntimeError(f"批量接口返回 {len(results)} 条，应为 {len(batch)} 条")
        except BaseException as exc:
            for _, fut in batch:
                fut.set_exception(exc)
            return
        for (_, fut), result in zip(batch, results):
            if isinstance(result, BaseException):
                fut.set_exception(result)
            else:
                fut.set_result(result)

    def close(self) -> None:
        for _ in self._threads:
            self._queue.put(None)
