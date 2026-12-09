"""策略：决定一个智能体今年做什么。

所有策略都按“一批”决策：引擎把同一策略下所有智能体的感知一次交过去，策略返回每个智能体的意图。
规则策略逐个处理；大模型策略可以把多个智能体塞进一次请求，或者并发发请求。
"""
from __future__ import annotations

import random
from typing import Any, Callable, Mapping, Protocol, Sequence

from .actions import ActionCatalog, ActionIntent
from .world import Perception

Decisions = dict[str, list[ActionIntent]]


class Policy(Protocol):
    def decide(self, perceptions: Sequence[Perception], catalog: ActionCatalog) -> Decisions: ...


RuleFn = Callable[[Perception, random.Random], Sequence[ActionIntent]]


class RulePolicy:
    """用一个普通函数写规则。函数拿到感知和本年专用的随机数，返回意图列表。"""

    def __init__(self, fn: RuleFn, name: str = ""):
        self.fn = fn
        self.name = name or getattr(fn, "__name__", "rule")

    def decide(self, perceptions: Sequence[Perception], catalog: ActionCatalog) -> Decisions:
        return {p.agent_id: list(self.fn(p, p.rng())) for p in perceptions}


class IdlePolicy:
    """什么都不做。用来占位，或者让某一方“躺平”做对照。"""

    def decide(self, perceptions: Sequence[Perception], catalog: ActionCatalog) -> Decisions:
        return {p.agent_id: [] for p in perceptions}


class ReplayPolicy:
    """按日志重放过去的决定。配合 World.digest() 可以检查一次运行能否被完整复现。"""

    def __init__(self, decisions_by_year: Mapping[int, Mapping[str, Sequence[Mapping[str, Any]]]]):
        self._log = decisions_by_year

    def decide(self, perceptions: Sequence[Perception], catalog: ActionCatalog) -> Decisions:
        out: Decisions = {}
        for p in perceptions:
            rows = self._log.get(p.year, {}).get(p.agent_id, [])
            out[p.agent_id] = [ActionIntent.from_dict(r) for r in rows]
        return out
