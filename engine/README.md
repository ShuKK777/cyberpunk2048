# cp2048 · 推演引擎

把 [`docs/systems.md`](../docs/systems.md) 里那一圈“钱 → 投入 → 科研值 → 突破 → 钱”变成能跑、能复现、能换人决策的代码。

- **零依赖**：只用 Python 标准库，3.10 及以上。
- **同一套动作给规则和大模型用**：规则策略、大模型策略、人类玩家、回放，提交的都是同一种“意图”，过同一道校验。
- **可复现**：同一个种子跑出同一个世界，每年记一个摘要（digest），日志可以逐年回放核对。
- **大模型跑得起**：几百个智能体每年都要问一次模型，所以自带缓存、合并、限流、对冲和打包。

```bash
cd engine
python examples/toy_world.py                # 一个 2 国 6 公司的小世界，从 2026 跑到 2055
python examples/toy_world.py --seeds 200    # 有无出口管制各跑 200 局，比较结果
python examples/toy_world.py --llm          # 让一家公司改由“大模型”决策（离线假模型）
python examples/llm_acceleration.py         # 加速层各模块的效果
python -m unittest discover -s tests
```

> [!NOTE]
> 例子里的参数全是举例，只为把机制跑通，不是标定后的结果。

## 一年怎么过

```
感知 → 决策 → 校验 → 结算 → 系统 → 检查 → 提交
                                         └─ 任何一步出错：整年回滚
```

| 步骤 | 做什么 | 对应代码 |
|---|---|---|
| 感知 | 每个智能体拿到自己能看到的那部分世界（只读） | `perceive(world, agent_id)` → `Perception` |
| 决策 | 按角色交给策略，同一策略的智能体一起决定 | `Policy.decide()`：`RulePolicy` / `LLMPolicy` / `ReplayPolicy` |
| 校验 | 动作存不存在、这个角色能不能用、参数在不在范围、每年最多几条 | `ActionCatalog.validate()` |
| 结算 | 按种子打乱顺序，逐条把意图变成效果并落地；不合理的意图被拒，不影响别人 | `resolvers[action](intent, world)` → `Effect` |
| 系统 | 市场出清、科研生产、技术树、产品市场、事故……每年固定跑一遍 | `systems: list[System]` |
| 检查 | 不变量，例如现金不能为负 | `invariants` |
| 提交 | 年份加一，记下这一年的决策、被拒原因、效果和世界摘要 | `TickRecord` |

## 四个概念

| 概念 | 是什么 | 例子 |
|---|---|---|
| **动作** `ActionSpec` | 智能体能做的事，带参数范围；同一份目录也会写进大模型的提示词 | `spend(talent, compute)`、`export_control(on)` |
| **意图** `ActionIntent` | 某个智能体今年想做的一件事，不可变，可序列化 | `A1 想把 30% 现金拿去抢人` |
| **效果** `Effect` | 对世界的一次具体改动，只能通过注册过的处理函数生效 | `A1 现金 -3.2` |
| **系统** `System` | 不属于任何单个智能体的规律 | 市场按出价分配算力 |

意图和效果分开，是为了让“想做什么”和“世界怎么变”各自可检查：意图可以被拒、可以记日志、可以回放；效果只能是登记过的几种，世界不会被随手改坏。

## 换人决策

```python
from cp2048 import RulePolicy
from cp2048.llm import AcceleratedModel, AdaptiveLimiter, Hedger, LLMPolicy, OpenAICompatibleModel, ResponseCache

engine = build(seed=7)                                     # 先用规则搭好世界

model = AcceleratedModel(
    OpenAICompatibleModel("https://your-endpoint/v1", api_key="...", model="..."),
    cache=ResponseCache(path="runs/cache.jsonl"),         # 相同请求只问一次，重跑免费
    limiter=AdaptiveLimiter(start=16),                     # 模型说忙就减半，顺利时慢慢加
    hedger=Hedger(),                                       # 太慢的请求补发一次，谁先回来用谁
)
engine.take_over("B2", LLMPolicy(model, agents_per_call=8, fallback=RulePolicy(company_rule)))
engine.run_until(2055)
```

`take_over` 可以接管任意一个智能体：大模型、人类玩家（写一个读输入的策略）、或者 `ReplayPolicy` 按日志重放。模型答错格式、漏了某家公司、或者调用失败，都会退回到 `fallback`，不会让这一年失败。

## 推理加速

| 模块 | 解决什么 | 怎么做 |
|---|---|---|
| `ResponseCache` | 重跑、换参数做对照时，大量请求一模一样 | 对请求内容取哈希；只缓存温度为 0 的请求；可以落盘 |
| `SingleFlight` | 同一时刻有多个一模一样的请求 | 只发一个，其余等它的结果 |
| `AdaptiveLimiter` | 一口气发几百个请求，对方大量回“忙” | 加性增、乘性减；同一批请求的过载只减一次；先来先得 |
| `Hedger` | 少数请求特别慢，一年要等最慢的那个 | 超过最近延迟的 95 分位还没回来就补发一次；补发有预算，默认不超过 5% |
| `MicroBatcher` | 后端支持批量接口 | 几毫秒内攒一批一起发，再按原顺序分回去 |
| `LLMPolicy(agents_per_call=k)` | 每个智能体单独问一次太贵 | 同一角色的 k 个智能体打包成一次请求 |
| 稳定的系统提示 | 服务端的前缀缓存 | 规则、动作目录、回答格式放在系统提示里且逐年不变，变化的只有用户消息 |

`examples/llm_acceleration.py` 在本机的一次结果（120 家公司 × 3 年；假模型 50 毫秒一次，5% 额外慢 1 秒，超过 24 个并发就回“忙”）：

| 接法 | 用时 | 模型收到 | 退回规则 |
|---|---:|---:|---:|
| 直接并发调用 | 3.2 秒 | 360 次 | 288 家次 |
| + 自适应并发 | 4.5 秒 | 361 次 | 0 |
| + 长尾对冲 | 3.4 秒 | 388 次 | 0 |
| + 每次问 8 家 | 2.3 秒 | 49 次 | 0 |
| 同一局重放 | 0.02 秒 | 0 次 | 0 |

“直接并发调用”看起来快，是因为八成请求被拒后直接退回了规则，等于没用上模型。

## 多种子与回放

```python
from cp2048 import run_many, replay

rows = run_many(build, summarize, seeds=range(1000), last_year=2055, workers=8)   # 多进程
diffs = replay(build(7), original_engine)    # 逐年比对摘要，空表示完全复现
```

## 目录

```
engine/
├── cp2048/
│   ├── actions.py     动作目录、参数、意图
│   ├── world.py       世界状态、种子派生、快照、摘要
│   ├── effects.py     效果及其处理函数
│   ├── policies.py    规则 / 空闲 / 回放策略
│   ├── engine.py      一年的七步，回滚
│   ├── runner.py      多种子、回放
│   └── llm/           模型客户端、缓存、限流、对冲、批处理、大模型策略、假模型
├── examples/
│   ├── toy_world.py          2 国 6 公司的小世界
│   └── llm_acceleration.py   加速层演示
└── tests/
```

## 还没做的

- [ ] 用 `data/timeline/` 的 2018–2026 年表初始化世界，并对历史做回测
- [ ] 按个人建模的科学家，以及人才市场里的流动
- [ ] 数据和实验设备两种生产要素
- [ ] 治理线、地缘政治事件
- [ ] 终局判定
