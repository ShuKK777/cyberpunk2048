"""一个能跑的小世界：2 个国家、6 家公司、3 项技能、3 个技术方向，从 2026 年跑到 2055 年。

它只用来演示引擎怎么拼起来，数字全是举例，不是标定结果。

    python examples/toy_world.py                 # 跑一局，逐年打印
    python examples/toy_world.py --seeds 200     # 有无出口管制各跑 200 个种子，比较结果
    python examples/toy_world.py --llm           # 让一家公司改由“大模型”决策（离线假模型）
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cp2048 import (ActionCatalog, ActionIntent, ActionSpec, Effect, EffectRegistry, Engine, Param,  # noqa: E402
                    RulePolicy, TickContext, World, add_to, run_many)

SKILLS = ("models", "agents", "safety")
# 技术方向 → 需要的技能及权重；三道门槛依次是“方法、系统、使用”
DIRECTIONS = {
    "assistant": {"models": 1.0},
    "autonomous_agents": {"models": 0.5, "agents": 0.5},
    "ai_research": {"models": 0.4, "agents": 0.6},
}
THRESHOLDS = (30.0, 120.0, 500.0)
COUNTRIES = ("US", "CN")
COMPANIES = {"A1": "US", "A2": "US", "A3": "US", "B1": "CN", "B2": "CN", "B3": "CN"}

# ---- 动作目录 ----------------------------------------------------------------

CATALOG = ActionCatalog([
    ActionSpec("spend", "把现金分给人才和算力两个市场出价", ("company",), {
        "talent": Param("number", "用于抢人才的现金比例", 0, 1),
        "compute": Param("number", "用于买算力的现金比例", 0, 1),
    }),
    ActionSpec("allocate", "把今年的研究力量分到三项技能上（会自动归一）", ("company",), {
        "models": Param("number", "", 0, 1), "agents": Param("number", "", 0, 1), "safety": Param("number", "", 0, 1),
    }),
    ActionSpec("export_control", "是否限制先进芯片卖给对手国", ("country",), {"on": Param("bool")}),
    ActionSpec("subsidy", "把一部分税收补贴给本国公司", ("country",), {"share": Param("number", "", 0, 0.5)}),
])

# ---- 效果 --------------------------------------------------------------------

EFFECTS = EffectRegistry()
EFFECTS.register("cash", add_to("agent.cash"))
EFFECTS.register("treasury", add_to("agent.treasury"))


@EFFECTS.on("set")
def _set(world: World, e: Effect) -> None:
    node = world.agents[e.target].data if e.target in world.agents else world.globals
    for key, value in e.data.items():
        node[key] = value


@EFFECTS.on("bid")
def _bid(world: World, e: Effect) -> None:
    world.globals["bids"].setdefault(e.data["market"], {})[e.target] = e.data["amount"]


@EFFECTS.on("event")
def _event(world: World, e: Effect) -> None:
    world.globals["events"].append({"year": world.year, **e.data})


# ---- 结算器：处理单个意图 ----------------------------------------------------

def resolve_spend(intent: ActionIntent, world: World):
    p = intent.kwargs
    if p["talent"] + p["compute"] > 1.0 + 1e-9:
        return "两项比例之和不能超过 1"
    cash = world.agents[intent.agent_id].data["cash"]
    return [Effect("bid", intent.agent_id, {"market": m, "amount": cash * p[m]}, intent.action)
            for m in ("talent", "compute")]


def resolve_allocate(intent: ActionIntent, world: World):
    weights = intent.kwargs
    total = sum(weights.values())
    if total <= 0:
        return "至少要给一项技能分配力量"
    return [Effect("set", intent.agent_id, {"focus": {k: weights[k] / total for k in SKILLS}}, intent.action)]


def resolve_export_control(intent: ActionIntent, world: World):
    return [Effect("set", intent.agent_id, {"export_control": intent.kwargs["on"]}, intent.action)]


def resolve_subsidy(intent: ActionIntent, world: World):
    return [Effect("set", intent.agent_id, {"subsidy_share": intent.kwargs["share"]}, intent.action)]


# ---- 系统：每年在意图之后运行 --------------------------------------------------

def markets(ctx: TickContext):
    """人才按国家出清；算力全球出清，但出口管制让被管制国只能买本国的少量产能。"""
    w, out = ctx.world, []
    g = w.globals
    for market in ("talent", "compute"):
        bids = g["bids"].get(market, {})
        for country in COUNTRIES:
            buyers = [c for c in bids if w.agents[c].data["country"] == country]
            supply = g["supply"][market][country]
            if market == "compute" and country == "CN" and w.agents["US"].data.get("export_control"):
                supply *= 0.35
            demand = sum(bids[c] for c in buyers)
            price = max(g["base_price"][market], demand / supply) if supply else float("inf")
            g["price"][market][country] = round(price, 4)
            for c in buyers:
                spent = bids[c]
                out.append(Effect("cash", c, {"amount": -spent}, f"market.{market}"))
                out.append(Effect("set", c, {market: spent / price}, f"market.{market}"))
    g["bids"] = {}
    # 产能逐年扩张、单位算力变便宜：算力快、人才慢
    g["base_price"]["compute"] *= 1.0 - g["compute_cost_decline"]
    for country in COUNTRIES:
        g["supply"]["compute"][country] *= 1.0 + g["compute_growth"]
        g["supply"]["talent"][country] *= 1.0 + g["talent_growth"]
    return out


def research(ctx: TickContext):
    """科研值：ΔS = A × 人才^a × 算力^b × 分配比例；A 随 AI 研发方向的等级上升（RSI）。"""
    w, out = ctx.world, []
    a, b, rho = w.globals["alpha"], w.globals["beta"], w.globals["rho"]
    for c in w.ids("company"):
        d = w.agents[c].data
        efficiency = 1.0 + rho * d["tier"]["ai_research"] ** 2
        base = efficiency * (d.get("talent", 0) ** a) * (d.get("compute", 0) ** b)
        skills = {k: d["skills"][k] + base * d["focus"][k] for k in SKILLS}
        out.append(Effect("set", c, {"skills": skills}, "research"))
    return out


def tech_tree(ctx: TickContext):
    """方向的科技值 = 所需技能科研值的加权几何平均；越过门槛就升一级。"""
    w, out = ctx.world, []
    for c in w.ids("company"):
        d = w.agents[c].data
        tiers = dict(d["tier"])
        for direction, need in DIRECTIONS.items():
            value = math.prod(max(d["skills"][k], 1e-9) ** wt for k, wt in need.items())
            tier = sum(value >= t for t in THRESHOLDS)
            if tier > tiers[direction]:
                out.append(Effect("event", c, {"kind": "breakthrough", "company": c,
                                               "direction": direction, "tier": tier}, "tech_tree"))
            tiers[direction] = tier
        out.append(Effect("set", c, {"tier": tiers}, "tech_tree"))
    return out


def product_market(ctx: TickContext):
    """技术领先换市场份额（logit），收入回到现金，按国家缴税；国家再拿出一部分补贴本国公司。"""
    w, out = ctx.world, []
    g = w.globals
    quality = {c: sum(t for t in w.agents[c].data["tier"].values()) for c in w.ids("company")}
    weights = {c: math.exp(g["logit_beta"] * q) for c, q in quality.items()}
    total = sum(weights.values())
    size = g["market_size"]
    for c in w.ids("company"):
        revenue = size * weights[c] / total
        country = w.agents[c].data["country"]
        tax = revenue * g["tax_rate"]
        out.append(Effect("cash", c, {"amount": revenue - tax}, "product_market"))
        out.append(Effect("treasury", country, {"amount": tax}, "product_market"))
        out.append(Effect("set", c, {"share": round(weights[c] / total, 4)}, "product_market"))
    for country in COUNTRIES:
        d = w.agents[country].data
        pot = (d["treasury"] + sum(e.data["amount"] for e in out
                                   if e.kind == "treasury" and e.target == country)) * d.get("subsidy_share", 0)
        mine = [c for c in w.ids("company") if w.agents[c].data["country"] == country]
        out.append(Effect("treasury", country, {"amount": -pot}, "subsidy"))
        out += [Effect("cash", c, {"amount": pot / len(mine)}, "subsidy") for c in mine]
    g["market_size"] = size * (1.0 + 0.03 + 0.04 * max(quality.values()) / 9)
    return out


def incidents(ctx: TickContext):
    """能力跑得比安全快，事故概率就上升。"""
    w, out = ctx.world, []
    for c in w.ids("company"):
        d = w.agents[c].data
        capability = d["skills"]["models"] + d["skills"]["agents"]
        gap = max(0.0, capability - 4 * d["skills"]["safety"])
        p = min(0.5, gap / 4000)
        if w.rng("incident", c).random() < p:
            out.append(Effect("event", c, {"kind": "incident", "company": c}, "incidents"))
            out.append(Effect("cash", c, {"amount": -0.3 * d["cash"]}, "incidents"))
    return out


def no_negative_cash(world: World):
    bad = [c for c in world.ids("company") if world.agents[c].data["cash"] < -1e-6]
    return f"现金为负：{bad}" if bad else None


# ---- 感知：智能体能看到什么 -----------------------------------------------------

def perceive(world: World, agent_id: str):
    g, me = world.globals, world.agents[agent_id]
    view = {"me": me.data, "prices": g["price"]}
    if me.role == "company":
        view["rivals"] = {c: {"share": world.agents[c].data["share"], "tier": world.agents[c].data["tier"]}
                          for c in world.ids("company") if c != agent_id}
    else:
        view["incidents_so_far"] = sum(1 for e in g["events"] if e["kind"] == "incident")
    return view


# ---- 规则策略 -----------------------------------------------------------------

def company_rule(p, rng):
    me = p.observation["me"]
    careful = me["style"] == "careful"
    talent = 0.25 + 0.2 * rng.random()
    return [
        ActionIntent.make(p.agent_id, "spend", {"talent": round(talent, 3), "compute": round(0.75 - talent, 3)},
                          reason="一部分钱抢人，其余买算力"),
        ActionIntent.make(p.agent_id, "allocate", {"models": 0.5, "agents": 0.35,
                                                   "safety": 0.25 if careful else 0.05},
                          reason="谨慎派多投安全" if careful else "先把能力做上去"),
    ]


def country_rule(p, rng, controls: bool):
    want_control = controls and p.agent_id == "US"
    return [ActionIntent.make(p.agent_id, "export_control", {"on": want_control}),
            ActionIntent.make(p.agent_id, "subsidy", {"share": 0.3 if p.agent_id == "CN" else 0.15})]


# ---- 搭世界 ------------------------------------------------------------------

def build(seed: int, controls: bool = True, rho: float = 0.25) -> Engine:
    world = World(year=2026, seed=seed, globals={
        "alpha": 0.35, "beta": 0.35, "rho": rho, "compute_growth": 0.30, "compute_cost_decline": 0.25, "talent_growth": 0.04, "logit_beta": 0.6, "tax_rate": 0.2,
        "market_size": 60.0, "bids": {}, "events": [],
        "supply": {"talent": {"US": 30.0, "CN": 30.0}, "compute": {"US": 60.0, "CN": 30.0}},
        "base_price": {"talent": 0.5, "compute": 0.2},
        "price": {"talent": {}, "compute": {}},
    })
    for country in COUNTRIES:
        world.add_agent(country, "country", treasury=0.0, export_control=False, subsidy_share=0.0)
    for i, (company, country) in enumerate(sorted(COMPANIES.items())):
        world.add_agent(company, "company", country=country, cash=10.0 + 2 * i, share=0.0,
                        style="careful" if company in ("A1", "B1") else "fast",
                        skills={k: 5.0 for k in SKILLS}, focus={k: 1 / 3 for k in SKILLS},
                        tier={d: 0 for d in DIRECTIONS})
    return Engine(
        world=world, catalog=CATALOG, effects=EFFECTS, perceive=perceive,
        policies={"company": RulePolicy(company_rule),
                  "country": RulePolicy(partial(country_rule, controls=controls), name="country")},
        resolvers={"spend": resolve_spend, "allocate": resolve_allocate,
                   "export_control": resolve_export_control, "subsidy": resolve_subsidy},
        systems=[markets, research, tech_tree, product_market, incidents],
        invariants=[no_negative_cash],
    )


def summarize(engine: Engine) -> dict:
    w = engine.world
    events = w.globals["events"]
    takeoff = {}
    for e in events:
        if e["kind"] == "breakthrough" and e["direction"] == "ai_research" and e["tier"] == 3:
            country = w.agents[e["company"]].data["country"]
            takeoff.setdefault(country, e["year"])
    us_share = sum(w.agents[c].data["share"] for c in w.ids("company") if w.agents[c].data["country"] == "US")
    return {"takeoff_US": takeoff.get("US"), "takeoff_CN": takeoff.get("CN"),
            "incidents": sum(1 for e in events if e["kind"] == "incident"),
            "us_share": round(us_share, 3), "digest": w.digest()}


# ---- 命令行 ------------------------------------------------------------------

def single_run(seed: int, use_llm: bool) -> None:
    engine = build(seed)
    llm_report = None
    if use_llm:
        from cp2048.llm import (AcceleratedModel, AdaptiveLimiter, FakeModel, LLMPolicy, ResponseCache,
                                rule_answerer)
        fake = FakeModel(rule_answerer(company_rule), latency=0.02)
        model = AcceleratedModel(fake, cache=ResponseCache(), limiter=AdaptiveLimiter(start=8))
        policy = LLMPolicy(model, fallback=RulePolicy(company_rule), agents_per_call=4)
        engine.take_over("B2", policy)
        llm_report = (fake, model, policy)
    while engine.world.year <= 2055:
        record = engine.step()
        if record.year % 5 == 0 or record.year == 2026:
            w = engine.world
            tiers = {c: "".join(str(t) for t in w.agents[c].data["tier"].values()) for c in w.ids("company")}
            print(f"{record.year}  等级(助手/智能体/AI研发) {tiers}  被拒 {len(record.rejected)}")
    print("\n里程碑：")
    for e in engine.world.globals["events"]:
        if e["kind"] == "breakthrough" and e["tier"] == 3:
            print(f"  {e['year']}  {e['company']} 的 {e['direction']} 进入大规模使用")
    print("\n结果：", summarize(engine))
    if llm_report:
        fake, model, policy = llm_report
        print(f"\nB2 由大模型策略决策：请求 {policy.requests} 次，解析成功 {policy.parsed}，回退 {policy.fallbacks}")
        print("加速层统计：", model.report(), f"｜假模型实际收到 {fake.calls} 次调用")


def compare(n: int, workers: int) -> None:
    def median_year(rows, key):
        years = [r[key] for r in rows if r[key]]
        return f"{statistics.median(years):.0f}（{len(years)}/{len(rows)} 局出现）" if years else "未出现"

    for controls in (False, True):
        t0 = time.time()
        rows = run_many(partial(build, controls=controls), summarize, range(n), 2055, workers=workers)
        print(f"{'有' if controls else '无'}出口管制：{n} 局，用时 {time.time() - t0:.1f} 秒")
        print(f"  AI 研发进入大规模使用  美国 {median_year(rows, 'takeoff_US')}  中国 {median_year(rows, 'takeoff_CN')}")
        print(f"  2055 年美国公司合计份额 中位数 {statistics.median(r['us_share'] for r in rows):.2f}")
        print(f"  事故次数 中位数 {statistics.median(r['incidents'] for r in rows):.0f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--seeds", type=int, default=0, help="大于 0 时做多种子比较")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--llm", action="store_true")
    args = ap.parse_args()
    if args.seeds:
        compare(args.seeds, args.workers)
    else:
        single_run(args.seed, args.llm)
