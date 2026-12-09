"""离线假模型：测试和演示用，不需要任何密钥或网络。"""
from __future__ import annotations

import json
import random
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from ..actions import ActionIntent
from ..world import Perception
from .client import Overloaded


class FakeModel:
    """按给定函数作答，可以模拟延迟、长尾和过载。

    - latency：每次调用的基础延迟（秒）
    - tail：以 tail_prob 的概率额外慢 tail 秒，用来演示对冲
    - capacity：同时在处理的请求超过它，就回答过载，用来演示自适应并发
    """

    def __init__(self, answer: Callable[[Mapping[str, Any]], str], latency: float = 0.0,
                 tail: float = 0.0, tail_prob: float = 0.0, capacity: int | None = None, seed: int = 0):
        self.answer, self.latency, self.tail, self.tail_prob, self.capacity = answer, latency, tail, tail_prob, capacity
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self.calls = 0
        self.inflight = 0
        self.rejected = 0

    def complete(self, request: Mapping[str, Any]) -> str:
        with self._lock:
            self.calls += 1
            if self.capacity is not None and self.inflight >= self.capacity:
                self.rejected += 1
                raise Overloaded("假模型过载")
            self.inflight += 1
            slow = self._rng.random() < self.tail_prob
        try:
            time.sleep(self.latency + (self.tail if slow else 0.0))
            return self.answer(request)
        finally:
            with self._lock:
                self.inflight -= 1


def rule_answerer(rule: Callable[[Perception, random.Random], Sequence[ActionIntent]]) -> Callable[[Mapping[str, Any]], str]:
    """把一个规则函数包装成“模型”：读出提示词里的感知，用规则作答，再按模型的格式写回。

    这样不用真模型也能把大模型策略的整条链路（提示词、解析、回退）跑通。
    """

    def answer(request: Mapping[str, Any]) -> str:
        payload = json.loads(request["messages"][-1]["content"])
        decisions = []
        for row in payload["agents"]:
            p = Perception(row["agent_id"], row["role"], row["year"], row["observation"])
            rng = random.Random(f"{p.agent_id}:{p.year}")
            intents = rule(p, rng)
            decisions.append({"agent_id": p.agent_id, "actions": [
                {"action": i.action, "params": i.kwargs, "reason": i.reason} for i in intents]})
        return "好的，这是我的决定：\n```json\n" + json.dumps({"decisions": decisions}, ensure_ascii=False) + "\n```"

    return answer
