"""世界状态：一张每年更新的表，外加可复现的随机数。"""
from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping


def canonical_json(value: Any) -> str:
    """稳定的 JSON 文本：键排序、不转义中文。用于摘要和缓存键。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=repr)


def freeze(value: Any) -> Any:
    """把嵌套的 dict / list 包成只读视图，智能体在决策时改不了世界。"""
    if isinstance(value, dict):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(freeze(v) for v in value)
    return value


@dataclass
class AgentRecord:
    agent_id: str
    role: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class World:
    """所有可以被改变的东西都在这里，便于整体快照和回滚。

    - year：当前年份（一个回合 = 一年）
    - seed：随机种子；同一个种子、同样的决定，跑出来的结果一模一样
    - agents：每个角色的私有状态（预算、科研值、所在国……）
    - globals：全局状态（市场价格、科技值、规则……）
    """

    year: int
    seed: int = 0
    agents: dict[str, AgentRecord] = field(default_factory=dict)
    globals: dict[str, Any] = field(default_factory=dict)

    def add_agent(self, agent_id: str, role: str, **data: Any) -> AgentRecord:
        if agent_id in self.agents:
            raise ValueError(f"角色 {agent_id} 已存在")
        record = AgentRecord(agent_id, role, dict(data))
        self.agents[agent_id] = record
        return record

    def ids(self, role: str | None = None) -> list[str]:
        return sorted(a for a, r in self.agents.items() if role is None or r.role == role)

    def rng(self, *keys: Any) -> random.Random:
        """按 (种子, 年份, 键) 派生随机数。与调用顺序和线程无关，所以并行决策也能复现。"""
        material = canonical_json([self.seed, self.year, list(keys)]).encode("utf-8")
        return random.Random(int.from_bytes(hashlib.sha256(material).digest()[:8], "big"))

    def snapshot(self) -> "World":
        return copy.deepcopy(self)

    def restore(self, snap: "World") -> None:
        restored = copy.deepcopy(snap)
        self.year, self.seed = restored.year, restored.seed
        self.agents, self.globals = restored.agents, restored.globals

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "seed": self.seed,
            "agents": {a: {"role": r.role, "data": r.data} for a, r in sorted(self.agents.items())},
            "globals": self.globals,
        }

    def digest(self) -> str:
        """整个世界的指纹。两次运行的指纹相同，说明结果完全一致。"""
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Perception:
    """一个智能体在决策时能看到的东西，全部只读。"""

    agent_id: str
    role: str
    year: int
    observation: Mapping[str, Any]
    seed: int = 0  # 这个智能体今年专用的随机种子，规则策略用它保证可复现

    def to_dict(self) -> dict[str, Any]:
        def thaw(v: Any) -> Any:
            if isinstance(v, Mapping):
                return {k: thaw(x) for k, x in v.items()}
            if isinstance(v, tuple):
                return [thaw(x) for x in v]
            return v

        return {"agent_id": self.agent_id, "role": self.role, "year": self.year,
                "observation": thaw(self.observation)}

    def rng(self) -> random.Random:
        return random.Random(self.seed)
