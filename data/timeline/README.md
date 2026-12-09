# 2018–2026 事实年表

AI 这九年里真实发生过的事，一条一条记下来：何时、谁、改变了什么、哪份原文可以证明。

这是模拟器的起点，也可以单独拿去用。数据截至 2026-12-04。**它是第一遍整理的结果**，一定有漏的、错的、分得不对的，欢迎来改（见 [CONTRIBUTING.md](../../CONTRIBUTING.md)）。

## 一眼看懂

| 内容 | 数量 |
|---|---|
| 事件 | 1182 |
| 原始来源 | 1204 |
| 事件与分类的对应 | 3096 |
| 事件之间的前后关系 | 210 |
| 带治理线标注的事件 | 496，覆盖 49 个辖区、17 个技术家族 |
| 分类 | 14 个学科、51 项技能、11 条产业主线、104 个技术方向、24 项企业治理能力 |

| 年份 | 事件 | 研究与技术 | 企业治理 | 政府与社会治理 |
|---|---|---|---|---|
| 2018 | 63 | 48 | 5 | 10 |
| 2019 | 88 | 65 | 13 | 10 |
| 2020 | 90 | 72 | 9 | 9 |
| 2021 | 94 | 75 | 10 | 9 |
| 2022 | 102 | 78 | 8 | 16 |
| 2023 | 188 | 121 | 18 | 49 |
| 2024 | 206 | 113 | 21 | 72 |
| 2025 | 187 | 75 | 29 | 83 |
| 2026 | 164 | 68 | 22 | 74 |
| 合计 | 1182 | 715 | 135 | 332 |

## 最快的看法

下载 [`viewer.html`](viewer.html)，双击打开。它是一个离线网页，不用装任何东西：可以按学科、产业方向、年份筛选，切到“治理线”可以按辖区和技术家族看，每个事件都能点开原文。

想用表格看，打开 [`timeline.xlsx`](timeline.xlsx)。想直接在 GitHub 上翻，看 [`tables/events.csv`](tables/events.csv)。

## 一个事件长什么样

```json
{
  "id": "EVE1681E7060",
  "date": "2022-11-30",
  "date_precision": "日",
  "title": "ChatGPT 开放公众对话测试",
  "actor": "OpenAI",
  "action": "经人类反馈强化学习训练的对话模型向公众开放研究预览，使用者可以连续追问并反馈回答质量。",
  "evidence": "发布页给出对话示例、训练方法和当时已知的局限。",
  "claim_tier": "系统",
  "access_state": "产品/API可用",
  "track": "研究与技术",
  "matches": [
    { "id": "M01", "level": "直接记录", "why": "对照“大语言与代码基础模型”：……" }
  ],
  "sources": [
    { "id": "REF41DA641F81", "title": "Introducing ChatGPT", "url": "https://openai.com/index/chatgpt/" }
  ]
}
```

治理类事件多一个 `governance` 字段，写明辖区、方向（约束、促进、回退）、治理工具和它管的技术家族。

## 文件

| 文件 | 内容 |
|---|---|
| `history.json` | 主表。全部事件和分类，其他文件都由它派生 |
| `event_relations.json` | 210 条事件之间的有向关系，例如一部法律的签署、推迟、被诉、废止 |
| `governance_codebook.json` | 治理线的代码表：17 个技术家族、辖区、事件线、方向系数、层级权重 |
| `tables/` | 同样的内容拆成 10 张 CSV，可以直接导入表格或数据库 |
| `timeline.xlsx` | Excel 工作簿，20 张表。统计和分值都是公式 |
| `graph.json` `history.graphml` | 图谱：2662 个节点、5987 条边。可以用 Gephi、yEd 或 NetworkX 打开 |
| `viewer.html` | 离线浏览器 |
| `read_history.py` | 按分类、年份、技术家族、辖区筛选的小脚本 |
| `from_xlsx.py` | 从 Excel 重建 `history.json` |
| `validate.py` | 检查数据是否自洽 |
| `examples/` | `read_history.py` 的示例输出 |

## 怎么用

只需要 Python 3，没有第三方依赖。

```bash
# 取某项技能或某个方向的全部事件
python read_history.py --id M01 --out llm.json

# 取某个技术家族在某个辖区的治理事件
python read_history.py --family X06 --jurisdiction 美国联邦 --out us_agents.json

# 取美国各州的治理回退
python read_history.py --jurisdiction 美国各州 --line 治理回退 --out rollback.json

# 改了 Excel 之后重建 JSON
python from_xlsx.py timeline.xlsx revised.json

# 改完数据后检查
python validate.py
```

用 pandas：

```python
import pandas as pd
events = pd.read_csv("tables/events.csv")
events.groupby(events["date"].str[:4])["id"].count()
```

## 记录规则

- **一个事件写清四件事**：何时、谁、改变了什么、哪份原文可以证明。
- **同一次发布只记一次。** 可得性变了、正式生效、被撤销、被执行，各记一个新的时间点。
- **日期按来源的精度写。** 只知道月或年，就写到月或年，`date_precision` 里注明。
- **只记已经公开发生的事。** 公告里说的“计划”“将要”，只记公告本身。
- **一个事件可以挂多个分类**，所以按分类统计的数字不能相加。

## 字段

| 字段 | 含义 |
|---|---|
| `date` `date_precision` | 公开日期和它的精度（日、月、年） |
| `actor` | 做这件事的机构或个人 |
| `action` | 发生了什么，一句话 |
| `evidence` | 原文里可以核对的内容 |
| `track` | 主轨：研究与技术、企业治理、政府与社会治理 |
| `claim_tier` | 层级。研究与技术分方法、系统、使用；治理分文本、生效/设立、执行 |
| `stage` `stage_std` | 动作类型，以及归并后的标准阶段 |
| `access_state` | 可得性：权重开放、产品/API可用、有限开放、已公布未可得、自用/内部 |
| `source_type` | 来源是原文还是二手报道。没有这个字段的事件，来源是论文、公告或制度文本的原件 |
| `matches` | 挂到哪些分类。`level` 是直接记录、方法例证或局部先例，`why` 是理由 |
| `sources` | 来源的编号、标题和链接 |
| `governance` | 治理线字段：事件线、辖区、主体类型、治理工具、方向、技术家族、相关性、作用明细 |
| `batch` `legacy_ids` | 整理过程留下的批次和旧编号，可以忽略 |

## 已知的缺口

- **几乎没有钱和人。** 融资、资本开支、裁员、人才流动这类事件还没有收。
- **治理线以美国联邦与各州、欧盟及成员国、英国、中国为主**，其他辖区只收了能检索到的重要节点。
- **179 个事件的来源是二手报道**（媒体或律所），`source_type` 里标了“二手”。
- **各分类的事件密度差别很大。** 治理合规类最密，一些技术方向只有三五个事件。
- **2026 年下半年的事件**以当时能检索到的公开材料为准。
- **分类里的 `scope` 字段**写的是每个分类最初的范围设想，带“原案”字样，不是定论。
