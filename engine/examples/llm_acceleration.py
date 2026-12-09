"""推理加速层的离线演示：同样 120 家公司、跑 3 年，比较几种接法要多久、要打几次模型。

用的是假模型：每次 50 毫秒，5% 的请求会额外慢 1 秒（长尾），同时超过 24 个请求就回答过载。
数字只说明各模块各管什么，不代表真实服务的表现。

    python examples/llm_acceleration.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cp2048 import Perception, RulePolicy  # noqa: E402
from cp2048.llm import AcceleratedModel, AdaptiveLimiter, FakeModel, Hedger, LLMPolicy, ResponseCache, rule_answerer  # noqa: E402
from toy_world import CATALOG, company_rule  # noqa: E402

AGENTS, YEARS = 120, 3


def perceptions(year: int) -> list[Perception]:
    return [Perception(f"C{i:03d}", "company", year,
                       {"me": {"style": "careful" if i % 3 == 0 else "fast", "cash": 10.0 + i % 7}})
            for i in range(AGENTS)]


def fake() -> FakeModel:
    return FakeModel(rule_answerer(company_rule), latency=0.05, tail=1.0, tail_prob=0.05, capacity=24, seed=1)


def run(label: str, policy: LLMPolicy, model: FakeModel, accel: AcceleratedModel | None = None) -> None:
    calls0 = model.calls
    before = accel.report() if accel else {}
    t0 = time.time()
    for year in range(2030, 2030 + YEARS):
        policy.decide(perceptions(year), CATALOG)
    took = time.time() - t0
    extra = ""
    if accel is not None:
        r = {k: v - before.get(k, 0) if isinstance(v, int) else v for k, v in accel.report().items()}
        extra = f"｜缓存命中 {r['cache_hits']:2d}  过载重试 {r['retries']:2d}"
        if "backups" in r:
            extra += f"  备份请求 {r['backups']:2d}（先返回 {r['backup_wins']:2d}）"
    print(f"{label:<14}{took:6.2f} 秒  模型收到 {model.calls - calls0:3d} 次  回退到规则 {policy.fallbacks:3d} 家次{extra}")


def main() -> None:
    fallback = RulePolicy(company_rule)
    print(f"{AGENTS} 家公司 × {YEARS} 年，每家每年做一次决策\n")

    m = fake()
    run("直接并发调用", LLMPolicy(m, fallback=fallback, max_workers=64), m)

    m = fake()
    a = AcceleratedModel(m, limiter=AdaptiveLimiter(start=16, maximum=64))
    run("+ 自适应并发", LLMPolicy(a, fallback=fallback, max_workers=64), m, a)

    m = fake()
    a = AcceleratedModel(m, limiter=AdaptiveLimiter(start=16, maximum=64), hedger=Hedger(delay=0.15, budget=0.1))
    run("+ 长尾对冲", LLMPolicy(a, fallback=fallback, max_workers=64), m, a)

    m = fake()
    cache = ResponseCache()
    a = AcceleratedModel(m, cache=cache, limiter=AdaptiveLimiter(start=16, maximum=64),
                         hedger=Hedger(delay=0.15, budget=0.1))
    run("+ 每次问 8 家", LLMPolicy(a, fallback=fallback, max_workers=64, agents_per_call=8), m, a)

    run("同一局重放", LLMPolicy(a, fallback=fallback, max_workers=64, agents_per_call=8), m, a)


if __name__ == "__main__":
    main()
