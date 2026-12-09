"""效果：对世界的一次具体修改。只有效果能改世界，而且只在结算阶段统一应用。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .world import World


@dataclass(frozen=True)
class Effect:
    """kind 决定由哪个应用函数处理；target 是被改的对象；data 是改什么。"""

    kind: str
    target: str
    data: dict[str, Any] = field(default_factory=dict)
    source: str = ""  # 产生它的意图或系统，便于审计

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "target": self.target, "data": self.data, "source": self.source}


Applier = Callable[[World, Effect], None]


class EffectRegistry:
    """效果类型 → 应用函数。未登记的效果类型会让整年回滚，而不是被悄悄忽略。"""

    def __init__(self) -> None:
        self._appliers: dict[str, Applier] = {}

    def on(self, kind: str) -> Callable[[Applier], Applier]:
        def decorator(fn: Applier) -> Applier:
            self.register(kind, fn)
            return fn
        return decorator

    def register(self, kind: str, fn: Applier) -> None:
        if kind in self._appliers:
            raise ValueError(f"效果 {kind} 重复登记")
        self._appliers[kind] = fn

    def apply(self, world: World, effect: Effect) -> None:
        fn = self._appliers.get(effect.kind)
        if fn is None:
            raise KeyError(f"没有处理效果 {effect.kind} 的函数")
        fn(world, effect)


def add_to(path: str) -> Applier:
    """常用的应用函数：把 data['amount'] 加到某个数值上。

    path 以 agent. 开头时改 target 角色的私有状态，例如 agent.budget；
    以 global. 开头时改全局状态，例如 global.prices.compute。
    """
    scope, _, dotted = path.partition(".")
    keys = dotted.split(".")

    def apply(world: World, effect: Effect) -> None:
        if scope == "agent":
            node: dict[str, Any] = world.agents[effect.target].data
        elif scope == "global":
            node = world.globals
        else:
            raise ValueError(f"路径 {path} 应以 agent. 或 global. 开头")
        for key in keys[:-1]:
            node = node.setdefault(key, {})
        node[keys[-1]] = node.get(keys[-1], 0) + effect.data["amount"]

    return apply
