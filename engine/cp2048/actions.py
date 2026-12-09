"""动作目录：规则智能体和大模型智能体共用的同一套动作定义。

每个动作写明谁能用（角色）、有哪些参数、参数的取值范围。引擎在执行前按目录检查每个意图，
大模型的提示词也由目录生成，所以两种智能体看到的是同一份“规则书”。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class Param:
    """一个动作参数。kind 取 number、integer、string、choice、bool 之一。"""

    kind: str = "number"
    description: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    required: bool = True

    def check(self, name: str, value: Any) -> str | None:
        """合法时返回 None，否则返回一句原因。"""
        if self.kind in ("number", "integer"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return f"参数 {name} 应为数字"
            if self.kind == "integer" and int(value) != value:
                return f"参数 {name} 应为整数"
            if self.minimum is not None and value < self.minimum:
                return f"参数 {name}={value} 低于下限 {self.minimum}"
            if self.maximum is not None and value > self.maximum:
                return f"参数 {name}={value} 高于上限 {self.maximum}"
        elif self.kind == "string":
            if not isinstance(value, str):
                return f"参数 {name} 应为文本"
        elif self.kind == "choice":
            if value not in self.choices:
                return f"参数 {name}={value!r} 不在可选值 {list(self.choices)} 中"
        elif self.kind == "bool":
            if not isinstance(value, bool):
                return f"参数 {name} 应为 true 或 false"
        else:
            return f"参数 {name} 的类型 {self.kind} 未定义"
        return None

    def describe(self) -> str:
        parts = [self.kind]
        if self.minimum is not None or self.maximum is not None:
            parts.append(f"[{'' if self.minimum is None else self.minimum}, {'' if self.maximum is None else self.maximum}]")
        if self.choices:
            parts.append("|".join(self.choices))
        if not self.required:
            parts.append("可选")
        text = " ".join(parts)
        return f"{text}，{self.description}" if self.description else text


@dataclass(frozen=True)
class ActionSpec:
    """一个动作：名字、说明、哪些角色能用、参数表。"""

    name: str
    description: str
    roles: tuple[str, ...]
    params: Mapping[str, Param] = field(default_factory=dict)

    def to_prompt(self) -> str:
        lines = [f"- {self.name}：{self.description}"]
        for key, spec in self.params.items():
            lines.append(f"    · {key}（{spec.describe()}）")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "roles": list(self.roles),
            "params": {
                k: {"kind": p.kind, "description": p.description, "minimum": p.minimum,
                    "maximum": p.maximum, "choices": list(p.choices), "required": p.required}
                for k, p in self.params.items()
            },
        }


@dataclass(frozen=True, order=True)
class ActionIntent:
    """一个智能体想做的一件事。引擎检查通过后，才会变成改变世界的效果。"""

    agent_id: str
    action: str
    params: tuple[tuple[str, Any], ...] = ()
    priority: int = 0
    reason: str = field(default="", compare=False)

    @staticmethod
    def make(agent_id: str, action: str, params: Mapping[str, Any] | None = None,
             priority: int = 0, reason: str = "") -> "ActionIntent":
        items = tuple(sorted((params or {}).items()))
        return ActionIntent(agent_id, action, items, priority, reason)

    @property
    def kwargs(self) -> dict[str, Any]:
        return dict(self.params)

    def to_dict(self) -> dict[str, Any]:
        return {"agent_id": self.agent_id, "action": self.action, "params": self.kwargs,
                "priority": self.priority, "reason": self.reason}

    @staticmethod
    def from_dict(data: Mapping[str, Any]) -> "ActionIntent":
        return ActionIntent.make(data["agent_id"], data["action"], data.get("params") or {},
                                 int(data.get("priority", 0)), str(data.get("reason", "")))


class ActionCatalog:
    """所有动作的登记处。"""

    def __init__(self, specs: Iterable[ActionSpec] = ()):
        self._specs: dict[str, ActionSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: ActionSpec) -> "ActionCatalog":
        if spec.name in self._specs:
            raise ValueError(f"动作 {spec.name} 重复登记")
        self._specs[spec.name] = spec
        return self

    def get(self, name: str) -> ActionSpec | None:
        return self._specs.get(name)

    def for_role(self, role: str) -> list[ActionSpec]:
        return [s for s in self._specs.values() if role in s.roles]

    def validate(self, intent: ActionIntent, role: str) -> str | None:
        """只检查“能不能这样做”：动作存在、角色有权、参数合规。业务上的可行性由结算器判断。"""
        spec = self._specs.get(intent.action)
        if spec is None:
            return f"未知动作 {intent.action}"
        if role not in spec.roles:
            return f"角色 {role} 不能执行 {intent.action}"
        given = intent.kwargs
        for key in given:
            if key not in spec.params:
                return f"动作 {intent.action} 没有参数 {key}"
        for key, param in spec.params.items():
            if key not in given:
                if param.required:
                    return f"缺少参数 {key}"
                continue
            problem = param.check(key, given[key])
            if problem:
                return problem
        return None

    def to_prompt(self, role: str) -> str:
        return "\n".join(spec.to_prompt() for spec in self.for_role(role))

    def fingerprint(self) -> str:
        """目录内容的摘要。目录一变，摘要就变，可以用来让缓存失效。"""
        blob = json.dumps([s.to_dict() for s in self._specs.values()], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]

    def __contains__(self, name: str) -> bool:
        return name in self._specs

    def __iter__(self):
        return iter(self._specs.values())
