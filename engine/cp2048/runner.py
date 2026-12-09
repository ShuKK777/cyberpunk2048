"""批量运行与复现：同一个设定换一千个种子重跑，或者按日志重放一次运行。"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Iterable

from .engine import Engine
from .policies import ReplayPolicy

Build = Callable[[int], Engine]              # 种子 → 一个新引擎
Summarize = Callable[[Engine], dict[str, Any]]


def _one(build: Build, summarize: Summarize, seed: int, last_year: int) -> dict[str, Any]:
    engine = build(seed)
    engine.run_until(last_year)
    return {"seed": seed, **summarize(engine)}


def run_many(build: Build, summarize: Summarize, seeds: Iterable[int], last_year: int,
             workers: int | None = None) -> list[dict[str, Any]]:
    """每个种子各跑一次，返回每次的摘要。

    workers > 1 时用多进程。此时 build 和 summarize 必须是模块顶层函数（或 functools.partial），
    才能被传到子进程。
    """
    seeds = list(seeds)
    if not workers or workers <= 1:
        return [_one(build, summarize, s, last_year) for s in seeds]
    workers = min(workers, os.cpu_count() or 1, len(seeds)) or 1
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_one, build, summarize, s, last_year) for s in seeds]
        return [f.result() for f in futures]


def replay(engine: Engine, original: Engine) -> list[tuple[int, str, str]]:
    """让 engine 的所有角色改为重放 original 的决定，逐年比较世界指纹。

    返回对不上的年份列表 (年份, 原指纹, 重放指纹)；空列表表示完全复现。
    engine 必须用与 original 相同的种子和初始状态构造。
    """
    player = ReplayPolicy(original.decisions_log())
    for agent_id in engine.world.ids():
        engine.take_over(agent_id, player)
    mismatches = []
    for record in original.history:
        got = engine.step()
        if got.digest != record.digest:
            mismatches.append((record.year, record.digest, got.digest))
    return mismatches
