"""引擎：每年转一圈，要么整年生效，要么整年作废。

一年分六步：
1. 快照：先存一份世界，出错时回到这里。
2. 感知：给每个智能体生成它能看到的东西（只读）。
3. 决策：按策略分组，同一策略的智能体一次交给策略；不同策略可以并行。
4. 检查：按动作目录检查角色权限和参数；超出每年动作上限的意图丢弃。
5. 结算：按本年打乱后的固定顺序逐条结算意图，再运行各个系统（市场出清、科研产出、技术升级……）。
   结算器可以拒绝意图（返回一句原因），也可以产生效果；效果立即应用。
6. 提交：检查不变量（例如预算不能为负）。全部通过就提交，年份加一；否则回滚到第 1 步的快照。

同一个种子、同样的决定，跑出来的世界指纹（World.digest）完全一样。
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .actions import ActionCatalog, ActionIntent
from .effects import Effect, EffectRegistry
from .policies import Policy
from .world import Perception, World, freeze

Perceive = Callable[[World, str], Mapping[str, Any]]
Resolver = Callable[[ActionIntent, World], "list[Effect] | str"]


@dataclass
class TickContext:
    """系统在结算时能看到的本年信息。"""

    year: int
    accepted: list[ActionIntent]
    world: World

    def intents(self, action: str) -> list[ActionIntent]:
        return [i for i in self.accepted if i.action == action]


System = Callable[[TickContext], Iterable[Effect]]
Invariant = Callable[[World], "str | None"]


@dataclass
class TickRecord:
    year: int
    decisions: dict[str, list[dict[str, Any]]]
    accepted: list[dict[str, Any]]
    rejected: list[dict[str, Any]]
    effects: list[dict[str, Any]]
    digest: str

    def to_dict(self) -> dict[str, Any]:
        return {"year": self.year, "decisions": self.decisions, "accepted": self.accepted,
                "rejected": self.rejected, "effects": self.effects, "digest": self.digest}


class TickFailed(RuntimeError):
    """这一年没能提交，世界已经回滚到年初。"""

    def __init__(self, year: int, reason: str):
        super().__init__(f"{year} 年回滚：{reason}")
        self.year, self.reason = year, reason


@dataclass
class Engine:
    world: World
    catalog: ActionCatalog
    effects: EffectRegistry
    perceive: Perceive
    policies: Mapping[str, Policy]                 # 角色 → 策略
    resolvers: Mapping[str, Resolver] = field(default_factory=dict)   # 动作 → 结算器
    systems: Sequence[System] = ()                 # 每年在意图之后运行的规则
    invariants: Sequence[Invariant] = ()           # 提交前必须成立的条件
    overrides: dict[str, Policy] = field(default_factory=dict)        # 单个智能体改用别的策略，例如玩家接管
    max_intents_per_agent: int = 8
    parallel_policies: bool = True
    on_commit: list[Callable[[TickRecord, World], None]] = field(default_factory=list)
    history: list[TickRecord] = field(default_factory=list)

    # ---- 对外接口 -------------------------------------------------------

    def step(self) -> TickRecord:
        snap = self.world.snapshot()
        try:
            record = self._run_year()
        except TickFailed:
            self.world.restore(snap)
            raise
        except Exception as exc:  # 任何意外都整年回滚
            self.world.restore(snap)
            raise TickFailed(snap.year, f"{type(exc).__name__}: {exc}") from exc
        self.history.append(record)
        for hook in self.on_commit:
            hook(record, self.world)
        return record

    def run(self, years: int) -> list[TickRecord]:
        return [self.step() for _ in range(years)]

    def run_until(self, last_year: int) -> list[TickRecord]:
        out = []
        while self.world.year <= last_year:
            out.append(self.step())
        return out

    def take_over(self, agent_id: str, policy: Policy) -> None:
        """让某个智能体改由指定策略决策，例如人类玩家或大模型。"""
        if agent_id not in self.world.agents:
            raise KeyError(agent_id)
        self.overrides[agent_id] = policy

    def decisions_log(self) -> dict[int, dict[str, list[dict[str, Any]]]]:
        return {r.year: r.decisions for r in self.history}

    def save_log(self, path: str | Path) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for record in self.history:
                f.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")

    # ---- 一年的七步 -----------------------------------------------------

    def _run_year(self) -> TickRecord:
        world, year = self.world, self.world.year
        perceptions = self._perceive_all()
        decisions = self._decide_all(perceptions)

        rejected: list[dict[str, Any]] = []
        pending: dict[str, list[ActionIntent]] = {}
        for agent_id in world.ids():
            role = world.agents[agent_id].role
            mine = []
            for intent in decisions.get(agent_id, []):
                if intent.agent_id != agent_id:
                    rejected.append({**intent.to_dict(), "why": "不能替别人做决定"})
                    continue
                problem = self.catalog.validate(intent, role)
                if problem:
                    rejected.append({**intent.to_dict(), "why": problem})
                    continue
                mine.append(intent)
            mine.sort(key=lambda i: (-i.priority, i.action, repr(i.params)))
            for extra in mine[self.max_intents_per_agent:]:
                rejected.append({**extra.to_dict(), "why": "超出每年动作上限"})
            pending[agent_id] = mine[: self.max_intents_per_agent]

        order = world.ids()
        world.rng("order").shuffle(order)
        accepted: list[ActionIntent] = []
        applied: list[Effect] = []
        for agent_id in order:
            for intent in pending[agent_id]:
                resolver = self.resolvers.get(intent.action)
                outcome = resolver(intent, world) if resolver else []
                if isinstance(outcome, str):
                    rejected.append({**intent.to_dict(), "why": outcome})
                    continue
                accepted.append(intent)
                for effect in outcome:
                    self.effects.apply(world, effect)
                    applied.append(effect)

        ctx = TickContext(year, accepted, world)
        for system in self.systems:
            for effect in system(ctx):
                self.effects.apply(world, effect)
                applied.append(effect)

        for check in self.invariants:
            problem = check(world)
            if problem:
                raise TickFailed(year, problem)

        world.year += 1
        return TickRecord(
            year=year,
            decisions={a: [i.to_dict() for i in decisions.get(a, [])] for a in world.ids()},
            accepted=[i.to_dict() for i in accepted],
            rejected=rejected,
            effects=[e.to_dict() for e in applied],
            digest=world.digest(),
        )

    def _perceive_all(self) -> list[Perception]:
        world = self.world
        out = []
        for agent_id in world.ids():
            record = world.agents[agent_id]
            seed = world.rng("decide", agent_id).getrandbits(63)
            out.append(Perception(agent_id, record.role, world.year,
                                  freeze(dict(self.perceive(world, agent_id))), seed))
        return out

    def _decide_all(self, perceptions: list[Perception]) -> dict[str, list[ActionIntent]]:
        groups: dict[int, tuple[Policy, list[Perception]]] = {}
        for p in perceptions:
            policy = self.overrides.get(p.agent_id) or self.policies.get(p.role)
            if policy is None:
                raise TickFailed(self.world.year, f"角色 {p.role} 没有策略")
            groups.setdefault(id(policy), (policy, []))[1].append(p)

        jobs = list(groups.values())
        if self.parallel_policies and len(jobs) > 1:
            with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                results = list(pool.map(lambda job: job[0].decide(job[1], self.catalog), jobs))
        else:
            results = [policy.decide(batch, self.catalog) for policy, batch in jobs]

        merged: dict[str, list[ActionIntent]] = {}
        for result in results:
            for agent_id, intents in result.items():
                merged.setdefault(agent_id, []).extend(intents)
        return merged
