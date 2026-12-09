"""赛博朋克2048 引擎：按年推进的多智能体模拟内核。

- actions：动作目录，规则智能体和大模型智能体共用
- world：世界状态、快照、可复现的随机数
- effects：对世界的修改
- policies：决策方式（规则、重放、空转）
- engine：一年六步，要么整年生效，要么整年回滚
- runner：多种子批量运行、按日志重放
- llm：大模型策略与推理加速
"""
from .actions import ActionCatalog, ActionIntent, ActionSpec, Param
from .effects import Effect, EffectRegistry, add_to
from .engine import Engine, TickContext, TickFailed, TickRecord
from .policies import IdlePolicy, Policy, ReplayPolicy, RulePolicy
from .runner import replay, run_many
from .world import AgentRecord, Perception, World, canonical_json

__version__ = "0.1.0"

__all__ = [
    "ActionCatalog", "ActionIntent", "ActionSpec", "AgentRecord", "Effect", "EffectRegistry", "Engine",
    "IdlePolicy", "Param", "Perception", "Policy", "ReplayPolicy", "RulePolicy", "TickContext", "TickFailed",
    "TickRecord", "World", "add_to", "canonical_json", "replay", "run_many",
]
