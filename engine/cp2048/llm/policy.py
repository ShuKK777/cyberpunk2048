"""大模型策略：让模型扮演国家、公司或科学家，按动作目录给出今年的决定。

两个提速的设计：
- 一次请求可以决定多个智能体（agents_per_call）。几百家公司时，请求数能降一个数量级。
- 系统提示词只取决于角色和动作目录，同一角色的所有请求前缀相同，模型端的前缀缓存可以命中。

模型答错格式、超时或报错时，这几个智能体改用 fallback 策略（通常是规则策略），这一年照常结算。
"""
from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Sequence

from ..actions import ActionCatalog, ActionIntent
from ..policies import Decisions, IdlePolicy, Policy
from ..world import Perception
from .client import ChatModel

DEFAULT_BRIEF = (
    "你在一个关于 AI 时代的多智能体推演里扮演一个角色。每一回合是一年。"
    "根据你看到的情况，为每个由你负责的角色选出今年要做的事。只能使用下面列出的动作和参数范围。"
)

ANSWER_FORMAT = (
    "只输出一个 JSON 对象，不要输出其他文字：\n"
    '{"decisions": [{"agent_id": "...", "actions": '
    '[{"action": "动作名", "params": {"参数": 值}, "reason": "一句话理由"}]}]}'
)


def extract_json(text: str) -> Any:
    """从模型回答里取出第一个完整的 JSON 对象，容忍前后的说明文字和代码块标记。"""
    start = text.find("{")
    if start < 0:
        raise ValueError("回答里没有 JSON")
    depth, in_str, escape = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("JSON 不完整")


class LLMPolicy:
    def __init__(self, model: ChatModel, *, model_name: str = "", brief: str = DEFAULT_BRIEF,
                 persona: Callable[[str], str] | None = None, fallback: Policy | None = None,
                 agents_per_call: int = 1, max_workers: int = 32, temperature: float = 0.0,
                 max_tokens: int = 1024, extra: dict[str, Any] | None = None):
        self.model, self.model_name, self.brief, self.persona = model, model_name, brief, persona
        self.fallback = fallback or IdlePolicy()
        self.agents_per_call = max(1, agents_per_call)
        self.max_workers, self.temperature, self.max_tokens = max_workers, temperature, max_tokens
        self.extra = extra or {}
        self._lock = threading.Lock()
        self.requests = self.parsed = self.fallbacks = 0
        self.errors: list[str] = []

    # ---- 提示词 ---------------------------------------------------------

    def build_request(self, role: str, batch: Sequence[Perception], catalog: ActionCatalog) -> dict[str, Any]:
        system = "\n\n".join(filter(None, [
            self.brief,
            self.persona(role) if self.persona else "",
            f"你的角色类型：{role}\n可用动作：\n{catalog.to_prompt(role)}",
            ANSWER_FORMAT,
        ]))
        user = json.dumps({"year": batch[0].year, "agents": [p.to_dict() for p in batch]},
                          ensure_ascii=False, sort_keys=True)
        request = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                   "temperature": self.temperature, "max_tokens": self.max_tokens, **self.extra}
        if self.model_name:
            request["model"] = self.model_name
        return request

    # ---- 决策 -----------------------------------------------------------

    def decide(self, perceptions: Sequence[Perception], catalog: ActionCatalog) -> Decisions:
        by_role: dict[str, list[Perception]] = {}
        for p in perceptions:
            by_role.setdefault(p.role, []).append(p)
        chunks = [(role, group[i:i + self.agents_per_call])
                  for role, group in sorted(by_role.items())
                  for i in range(0, len(group), self.agents_per_call)]
        out: Decisions = {}
        workers = max(1, min(self.max_workers, len(chunks)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(lambda c: self._decide_chunk(c[0], c[1], catalog), chunks):
                out.update(result)
        return out

    def _decide_chunk(self, role: str, batch: Sequence[Perception], catalog: ActionCatalog) -> Decisions:
        wanted = {p.agent_id for p in batch}
        got: Decisions = {}
        with self._lock:
            self.requests += 1
        try:
            answer = extract_json(self.model.complete(self.build_request(role, batch, catalog)))
            for row in answer.get("decisions", []):
                agent_id = row.get("agent_id")
                if agent_id not in wanted:
                    continue
                got[agent_id] = [
                    ActionIntent.make(agent_id, str(a["action"]), a.get("params") or {},
                                      reason=str(a.get("reason", ""))[:300])
                    for a in row.get("actions", []) if isinstance(a, dict) and "action" in a
                ]
        except Exception as exc:  # 模型出错不应让一年失败
            with self._lock:
                self.errors.append(f"{type(exc).__name__}: {exc}"[:300])
        missing = [p for p in batch if p.agent_id not in got]
        with self._lock:
            self.parsed += len(got)
            self.fallbacks += len(missing)
        if missing:
            got.update(self.fallback.decide(missing, catalog))
        return got
