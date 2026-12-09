"""检查年表数据是否自洽。只用标准库。改完数据后运行：python validate.py"""
import csv, json, re, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEVELS = {"直接记录", "方法例证", "局部先例"}
TRACKS = {"研究与技术", "企业治理", "政府与社会治理"}


def main():
    hist = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
    code = json.loads((HERE / "governance_codebook.json").read_text(encoding="utf-8"))
    rels = json.loads((HERE / "event_relations.json").read_text(encoding="utf-8"))
    events, desc = hist["events"], {d["id"]: d for d in hist["descriptors"]}
    fams = {f["id"] for f in code["families"]}
    jurs = {j["id"] for j in code["jurisdictions"]}
    dirs = set(code["directions"])
    errors = []
    err = lambda eid, msg: errors.append(f"{eid}: {msg}")

    ids = Counter(e["id"] for e in events)
    for eid, n in ids.items():
        if n > 1:
            err(eid, f"事件 ID 重复 {n} 次")
    index = {e["id"]: e for e in events}

    for e in events:
        eid = e["id"]
        if not re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", e["date"]) or not ("2018" <= e["date"] <= hist["as_of"]):
            err(eid, f"日期不合规：{e['date']}")
        for key in ("title", "actor", "action", "evidence"):
            if not e.get(key, "").strip():
                err(eid, f"缺少字段 {key}")
        if e["track"] not in TRACKS:
            err(eid, f"未知主轨：{e['track']}")
        if not e["sources"]:
            err(eid, "没有来源")
        for s in e["sources"]:
            if not re.match(r"https?://", s.get("url", "")):
                err(eid, f"来源链接不合规：{s.get('url')!r}")
        if not e["matches"]:
            err(eid, "没有分类对应")
        for m in e["matches"]:
            if m["id"] not in desc:
                err(eid, f"未知分类 {m['id']}")
            if m["level"] not in LEVELS:
                err(eid, f"未知证据层级 {m['level']}")
        g = e.get("governance")
        if g:
            if g["jurisdiction"] not in jurs:
                err(eid, f"未知辖区 {g['jurisdiction']}")
            if g["direction"] and g["direction"] not in dirs:
                err(eid, f"未知方向 {g['direction']}")
            for f in g["families"]:
                if f not in fams:
                    err(eid, f"未知技术家族 {f}")

    for r in rels:
        a, b = index.get(r["source"]), index.get(r["target"])
        if not a or not b:
            err(r["source"], f"关系指向不存在的事件：{r['source']} → {r['target']}")
        elif a["date"][:7] > b["date"][:7]:
            err(r["source"], f"关系在时间上倒置：{a['date']} → {b['date']}")

    with open(HERE / "tables" / "events.csv", encoding="utf-8-sig", newline="") as f:
        rows = sum(1 for _ in csv.DictReader(f))
    if rows != len(events):
        errors.append(f"tables/events.csv 有 {rows} 行，history.json 有 {len(events)} 个事件")

    sources = {s["id"] for e in events for s in e["sources"]}
    print(f"事件 {len(events)} · 分类对应 {sum(len(e['matches']) for e in events)} · 来源 {len(sources)} · "
          f"关系 {len(rels)} · 带治理线字段 {sum(1 for e in events if e.get('governance'))}")
    if errors:
        print(f"\n发现 {len(errors)} 个问题：")
        for line in errors[:50]:
            print("  -", line)
        sys.exit(1)
    print("没有发现问题。")


if __name__ == "__main__":
    main()
