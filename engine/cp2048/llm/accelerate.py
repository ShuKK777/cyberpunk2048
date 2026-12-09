"""把各种加速手段套在一个模型外面，对外仍然只有 complete(request)。

一次调用依次经过：
    缓存命中？→ 相同请求在路上？（合并）→ 并发许可 →（对冲）→ 模型
模型说过载时退避重发；成功的回答写进缓存。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .cache import ResponseCache, SingleFlight, request_key
from .client import ChatModel, Overloaded
from .hedge import Hedger
from .limiter import AdaptiveLimiter


def deterministic_only(request: Mapping[str, Any]) -> bool:
    """默认只缓存确定性请求：temperature 为 0 或没给。采样请求每次结果本来就该不同。"""
    return request.get("temperature") in (None, 0, 0.0)


@dataclass
class Stats:
    calls: int = 0
    cache_hits: int = 0
    merged: int = 0
    sent: int = 0
    overloads: int = 0
    retries: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, **kw: int) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(self, k, getattr(self, k) + v)

    def to_dict(self) -> dict[str, int]:
        return {k: getattr(self, k) for k in ("calls", "cache_hits", "merged", "sent", "overloads", "retries")}


class AcceleratedModel:
    def __init__(self, model: ChatModel, *, cache: ResponseCache | None = None,
                 limiter: AdaptiveLimiter | None = None, hedger: Hedger | None = None,
                 merge_identical: bool = True, retries: int = 4, backoff: float = 0.5,
                 cacheable: Callable[[Mapping[str, Any]], bool] = deterministic_only,
                 permit_timeout: float | None = 300.0):
        self.model, self.cache, self.limiter, self.hedger = model, cache, limiter, hedger
        self.flight = SingleFlight() if merge_identical else None
        self.retries, self.backoff, self.cacheable = retries, backoff, cacheable
        self.permit_timeout = permit_timeout
        self.stats = Stats()

    def complete(self, request: Mapping[str, Any]) -> str:
        self.stats.add(calls=1)
        key = request_key(request)
        use_cache = self.cache is not None and self.cacheable(request)
        if use_cache:
            hit = self.cache.get(key)
            if hit is not None:
                self.stats.add(cache_hits=1)
                return hit
        if self.flight is None:
            return self._fetch(request, key, use_cache)
        return self.flight.do(key, lambda: self._fetch(request, key, use_cache))

    def _call_model(self, request: Mapping[str, Any]) -> str:
        self.stats.add(sent=1)
        if self.hedger is None:
            return self.model.complete(request)
        # 对冲放在许可之内：延迟样本只量模型本身，备份请求也不用排在长队后面
        return self.hedger.call(lambda: self.model.complete(request))

    def _attempt(self, request: Mapping[str, Any]) -> str:
        if self.limiter is None:
            return self._call_model(request)
        with self.limiter.permit(self.permit_timeout) as permit:
            try:
                return self._call_model(request)
            except Overloaded:
                permit.mark("overload")
                raise

    def _fetch(self, request: Mapping[str, Any], key: str, use_cache: bool) -> str:
        for i in range(self.retries + 1):
            try:
                text = self._attempt(request)
            except Overloaded as exc:
                self.stats.add(overloads=1)
                if i == self.retries:
                    raise
                self.stats.add(retries=1)
                time.sleep(exc.retry_after if exc.retry_after is not None else self.backoff * (2 ** i))
                continue
            if use_cache:
                self.cache.put(key, text)
            return text
        raise AssertionError("unreachable")

    def report(self) -> dict[str, Any]:
        out: dict[str, Any] = self.stats.to_dict()
        if self.flight is not None:
            out["merged"] = self.flight.shared
        if self.limiter is not None:
            out["limit"] = round(self.limiter.limit, 2)
            out["peak_inflight"] = self.limiter.peak_inflight
        if self.hedger is not None:
            out["backups"] = self.hedger.backups
            out["backup_wins"] = self.hedger.backup_wins
        return out
