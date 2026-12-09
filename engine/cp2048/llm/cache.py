"""两种省掉重复推理的办法。

- ResponseCache：完全相同的请求直接用上次的回答。可以写到磁盘，重跑一千个种子时复用。
- SingleFlight：同一时刻有多个相同请求在路上时，只真正发一次，其余等着拿同一个结果。
"""
from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable, Mapping, TypeVar

T = TypeVar("T")

# 这些字段不影响模型输出，不参与缓存键
_IGNORED_FIELDS = {"stream", "user", "timeout"}


def request_key(request: Mapping[str, Any]) -> str:
    """请求的稳定指纹：字段排序后取 sha256。"""
    material = {k: v for k, v in request.items() if k not in _IGNORED_FIELDS}
    blob = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=repr)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ResponseCache:
    """线程安全的 LRU 缓存；给了 path 就在磁盘上追加一份 JSONL，下次启动时读回。"""

    def __init__(self, capacity: int = 100_000, path: str | Path | None = None):
        self.capacity = capacity
        self.path = Path(path) if path else None
        self._data: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = self.misses = 0
        if self.path and self.path.exists():
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # 上次写到一半的行，跳过
                    self._remember(row["key"], row["value"])

    def get(self, key: str) -> str | None:
        with self._lock:
            value = self._data.get(key)
            if value is None:
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return value

    def put(self, key: str, value: str) -> None:
        with self._lock:
            is_new = key not in self._data
            self._remember(key, value)
            if is_new and self.path:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"key": key, "value": value}, ensure_ascii=False) + "\n")

    def _remember(self, key: str, value: str) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)


class SingleFlight:
    """同一个键同时只执行一次 fn；后来的调用者共享第一个调用的结果或异常。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inflight: dict[str, Future] = {}
        self.shared = 0

    def do(self, key: str, fn: Callable[[], T]) -> T:
        with self._lock:
            fut = self._inflight.get(key)
            leader = fut is None
            if leader:
                fut = Future()
                self._inflight[key] = fut
            else:
                self.shared += 1
        if not leader:
            return fut.result()
        try:
            result = fn()
        except BaseException as exc:
            fut.set_exception(exc)
            raise
        else:
            fut.set_result(result)
            return result
        finally:
            with self._lock:
                self._inflight.pop(key, None)
