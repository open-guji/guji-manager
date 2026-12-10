#!/usr/bin/env python3
"""参校不一致格（ref_ocr_diff）「机器字 vs 参校字」二选一盲判：分流几何、盲化任务、两路判官、汇总与金标回测。

口径：guji-agent knowledge/3-文意与知识/参校不一致格二选一盲判流程.md（GM3 12-10 定，v1）。

    # 0 先用 guji text crops 出图（清单列：册 u [key]），得 items.tsv（含 机器首选、ref、bbox、字框外墨、裁图）
    # 1 prep：几何分流＋盲化出两路任务（图上不写候选字；甲乙按 (册,u) 哈希随机，V2 与 V1 相反序）
    python ref_blind_ab.py prep --items out/items.tsv --crops out --prod /tmp/gm3_cache/prod/995ejelvk0 -o run1 [--gold gold.tsv]
    # 2 judge：V1 只看图；V2 看图＋上下文（不标来源）。两路必须用独立会话/不同模型；backend=glm 走免费 GLM 视觉
    python ref_blind_ab.py judge run1/tasks_V1.jsonl --model glm-4v-flash -o run1/res_V1.jsonl
    python ref_blind_ab.py judge run1/tasks_V2.jsonl --model glm-4.6v-flash -o run1/res_V2.jsonl
    #   也可由别的判官（会话子代理）直接写 res_*.jsonl：每行 {"id","char":"判官认为红框里的字｜看不清｜无字","conf":"high|mid|low","why"}
    # 3 merge：机判汇总（脚本机判，不人判）＋ 有 --gold 时报金标回测
    python ref_blind_ab.py merge run1 [--gold gold.tsv]

私有映射（哪个字是机器、哪个是参校）只在 cells.jsonl/_map 里，任务文件里没有。
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ASPECT_WIDE = 1.6      # 宽高比 >1.6：夹注双字并格
ASPECT_NARROW = 0.35   # 宽高比 <0.35：窄条半字
RING_MAX = 0.15        # 框外 3px 环墨 >0.15：框偏/切字
NEI = 8                # V2 上下文：左右各取几个机器读字
CHOICES = ("甲", "乙", "都不是", "看不清", "无字")


def _h(vol: str, u: int) -> int:
    return int(hashlib.sha1(f"{vol}|{u}".encode()).hexdigest(), 16) & 1


def _char(s: str) -> str:
    """'欽(0.99)' → '欽'"""
    return re.sub(r"\(.*$", "", s or "").strip()


def _read_tsv(p) -> list[dict]:
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _ctx(prod: Path, vol: str, key: str, n: int = NEI):
    """同列左右各 n 个机器读字（glyph_match 首选；未识别用□），目标格遮成【　】。顺序即列内读序（夹注列只作参考）。"""
    pg = int(key.split(":")[1])
    f = prod / vol / "glyph_match" / f"p{pg:04d}.json"
    if not f.exists():
        return None
    j = json.load(open(f, encoding="utf-8"))
    for c in j.get("glyph_match", {}).get("columns", []):
        ids = [ch["id"] for ch in c["chars"]]
        if key in ids:
            i = ids.index(key)
            t = [(ch.get("char") or (ch["candidates"][0][0] if ch.get("candidates") else "□")) for ch in c["chars"]]
            return "".join(t[max(0, i - n):i]) + "【　】" + "".join(t[i + 1:i + 1 + n])
    return None


def cmd_prep(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    items = _read_tsv(a.items)
    gold = {(r["册"], int(r["u"])): r for r in _read_tsv(a.gold)} if a.gold else {}
    excl_pairs = set()
    if a.exclude_pairs:  # 每行「甲乙」两字；或 carve_pairs/<书>.tsv（表头 pair a b …）
        for ln in open(a.exclude_pairs, encoding="utf-8"):
            f = ln.rstrip("\n").split("\t")
            if len(f) >= 3 and len(f[1]) == 1 and len(f[2]) == 1:
                excl_pairs.add(frozenset((f[1], f[2])))
            elif len(f) == 1 and len(f[0].strip()) == 2:
                excl_pairs.add(frozenset(f[0].strip()))
    cells, t1, t2 = [], [], []
    for it in items:
        vol, u = it["册"], int(it["u"])
        c = {"id": f"{vol}-u{u}", "vol": vol, "u": u, "key": it.get("key", ""), "machine": _char(it.get("机器首选", "")),
             "ref": it.get("ref", "").strip(), "img": it.get("裁图", "")}
        if (vol, u) in gold:
            c["gold"] = gold[(vol, u)]["人裁字"]
        # 几何
        route = ""
        if not c["img"] or not c["key"]:
            route = "无图:" + it.get("备注", "")
        else:
            bb = json.loads(it["bbox"])
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            ring = json.loads(it["字框外墨(上下左右)"])
            c["aspect"], c["ring"] = round(w / max(h, 1e-6), 3), max(ring)
            if c["aspect"] > ASPECT_WIDE:
                route = "切分:宽高比>1.6(并格)"
            elif c["aspect"] < ASPECT_NARROW:
                route = "切分:窄条半字"
            elif c["ring"] > RING_MAX:
                route = "切分:框外环墨>0.15(框偏切字)"
        if not route:
            if not c["machine"] or not c["ref"]:
                route = "缺机器首选或参校字"
            elif c["machine"] == c["ref"] or len(c["ref"]) != 1:
                route = "两字相同或参校非单字"
            elif frozenset((c["machine"], c["ref"])) in excl_pairs:
                route = "排除:刻形字对/混用字组"
        c["route"] = route or "二选一"
        cells.append(c)
        if c["route"] != "二选一":
            continue
        c["ctx"] = _ctx(Path(a.prod), vol, c["key"]) if a.prod else None
        for rname, tl in (("V1", t1), ("V2", t2)):
            first_machine = (_h(vol, u) == 0) if rname == "V1" else (_h(vol, u) == 1)
            A, B = (c["machine"], c["ref"]) if first_machine else (c["ref"], c["machine"])
            c[f"map_{rname}"] = {"甲": "机器" if first_machine else "参校", "乙": "参校" if first_machine else "机器"}
            t = {"id": c["id"], "img": str((Path(a.crops) / c["img"]).resolve()), "甲": A, "乙": B}
            if rname == "V2":
                t["ctx"] = c["ctx"]
            tl.append(t)
    with open(out / "cells.jsonl", "w", encoding="utf-8") as f:
        for c in cells:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    for n, tl in (("V1", t1), ("V2", t2)):
        with open(out / f"tasks_{n}.jsonl", "w", encoding="utf-8") as f:
            for t in tl:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
    cnt = Counter(c["route"].split(":")[0] if c["route"].startswith("切分") else c["route"] for c in cells)
    print(f"共 {len(cells)} 格：", dict(cnt), f"→ {out}/（tasks_V1/V2 各 {len(t1)}）")
    return 0


PROMPT = ("这是一张刻本古籍的单字图：红框里是要判的那个字，红框上下的是相邻的字。\n"
          "请只看红框里的字形（笔画结构），判断它是下面两个候选字中的哪一个：\n"
          "甲：{甲}\n乙：{乙}\n"
          "如果两个都不是，写出你看到的字；如果看不清、或红框切坏了字（框里是半个字或两个字），char 写「看不清」；红框里没有字，char 写「无字」。\n"
          "{ctx}"
          "只输出一行 JSON：{{\"char\":\"你认为红框里的那个字\",\"conf\":\"high|mid|low\",\"why\":\"一句话，写图上看到的笔画\"}}")


def _ask_glm(model: str, img: Path, text: str, retries: int = 4) -> str:
    b = base64.b64encode(img.read_bytes()).decode()
    body = json.dumps({"model": model, "max_tokens": 1500 if "think" in model else 200, "temperature": 0.1,
                       "messages": [{"role": "user", "content": [
                           {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b}},
                           {"type": "text", "text": text}]}]})
    err = ""
    for k in range(retries):
        r = subprocess.run(["curl", "-s", "-m", "180", "https://open.bigmodel.cn/api/paas/v4/chat/completions",
                            "-H", "Content-Type: application/json", "-H", "Authorization: Bearer x", "-d", body],
                           capture_output=True, text=True)
        try:
            j = json.loads(r.stdout)
            if "choices" in j:
                return j["choices"][0]["message"]["content"]
            err = json.dumps(j.get("error"), ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            err = f"{e}: {r.stdout[:100]}"
        time.sleep(3 * (k + 1))
    raise RuntimeError(err)


def parse_reply(s: str) -> dict:
    """判官回复 → {char, conf, why}；char 是它认为红框里的字（或 看不清/无字）。"""
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S)
    m = re.findall(r"\{[^{}]*\"char\"[^{}]*\}", s, flags=re.S)
    if m:
        try:
            j = json.loads(m[-1])
            return {"char": str(j.get("char", "")).strip()[:4], "conf": str(j.get("conf", "low")).lower(),
                    "why": str(j.get("why", ""))[:120]}
        except Exception:  # noqa: BLE001
            pass
    mc = re.search(r'"char"\s*:\s*"([^"]{1,4})"', s)
    if mc:  # 回复里 why 的引号坏了，JSON 解析不过，退回逐字段取
        mf = re.search(r'"conf"\s*:\s*"(high|mid|low)"', s)
        return {"char": mc.group(1).strip(), "conf": mf.group(1) if mf else "low", "why": s[:120]}
    return {"char": "解析失败", "conf": "low", "why": s[:80]}


def cmd_judge(a) -> int:
    tasks = [json.loads(x) for x in open(a.tasks, encoding="utf-8") if x.strip()]
    done = set()
    outp = Path(a.out)
    if outp.exists():
        done = {json.loads(x)["id"] for x in open(outp, encoding="utf-8") if x.strip()}
    todo = [t for t in tasks if t["id"] not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"待判 {len(todo)}（已有 {len(done)}）model={a.model}")

    def one(t):
        ctx = f"这个字所在的一句话（【　】是红框里的字，其余字为机读，可能有错）：{t['ctx']}\n" if t.get("ctx") else ""
        txt = PROMPT.format(甲=t["甲"], 乙=t["乙"], ctx=ctx)
        try:
            r = parse_reply(_ask_glm(a.model, Path(t["img"]), txt))
        except Exception as e:  # noqa: BLE001
            r = {"char": "调用失败", "conf": "low", "why": str(e)[:100]}
        r["id"] = t["id"]
        r["model"] = a.model
        return r

    with open(outp, "a", encoding="utf-8") as f, cf.ThreadPoolExecutor(a.workers) as ex:
        for n, r in enumerate(ex.map(one, todo), 1):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            if n % 50 == 0:
                print(f"  {n}/{len(todo)}")
    return 0


def _resolve(c: dict, res: dict, rname: str):
    """判官答的字 → (机器|参校|其他|看不清|无字|缺|解析失败|调用失败, 字)。甲乙只用来盲化，答案按字落实。"""
    if not res:
        return ("缺", "")
    w = res.get("char", "")
    if w in ("看不清", "无字", "解析失败", "调用失败"):
        return (w, "")
    if w == c["machine"]:
        return ("机器", w)
    if w == c["ref"]:
        return ("参校", w)
    return ("都不是", w)


def classify(c: dict, r1: dict, r2: dict) -> tuple[str, str]:
    """两路汇总 → (类别, 说明)。类别：候选放行 / 同字待审 / 两路不同 / 都不是 / 候选缺字 / 疑切分 / 无字 / 缺路。"""
    (w1, ch1), (w2, ch2) = _resolve(c, r1, "V1"), _resolve(c, r2, "V2")
    if w1 == "缺" or w2 == "缺" or w1 in ("解析失败", "调用失败") or w2 in ("解析失败", "调用失败"):
        return "缺路", f"V1={w1} V2={w2}"
    if "看不清" in (w1, w2):
        return "疑切分", "任一路看不清/切分"
    if "无字" in (w1, w2):
        return ("无字待审", "两路都判无字（还差独立确认）") if w1 == w2 else ("两路不同", f"V1={w1} V2={w2}")
    if "都不是" in (w1, w2):
        if w1 == w2 == "都不是" and ch1 and ch1 == ch2:
            return "候选缺字", f"两路同写「{ch1}」不在候选内，交 CV3"
        return "都不是", f"V1={w1}{ch1} V2={w2}{ch2}"
    if w1 != w2:
        return "两路不同", f"V1={w1}({ch1}) V2={w2}({ch2})"
    hi = r1.get("conf") == "high" and r2.get("conf") == "high"
    if hi:
        return "候选放行", f"两路同选{w1}字「{ch1}」都 high"
    return "同字待审", f"两路同选{w1}字「{ch1}」，把握 {r1.get('conf')}/{r2.get('conf')}"


def _wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    m = (p + z * z / (2 * n)) / d
    s = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, m - s), min(1.0, m + s))


def cmd_merge(a) -> int:
    run = Path(a.run)
    cells = [json.loads(x) for x in open(run / "cells.jsonl", encoding="utf-8") if x.strip()]

    def load(n):
        p = run / f"res_{n}.jsonl"
        return {json.loads(x)["id"]: json.loads(x) for x in open(p, encoding="utf-8") if x.strip()} if p.exists() else {}
    R1, R2 = load(a.v1), load(a.v2)
    rows = []
    for c in cells:
        if c["route"] != "二选一":
            cat, note = ("疑切分" if c["route"].startswith("切分") else "不进二选一"), c["route"]
            r1 = r2 = None
        else:
            r1, r2 = R1.get(c["id"]), R2.get(c["id"])
            cat, note = classify(c, r1, r2)
        rows.append((c, r1, r2, cat, note))
    with open(run / f"汇总-{a.v1}-{a.v2}.tsv", "w", encoding="utf-8") as f:
        f.write("册\tu\tkey\t甲乙映射V1\t机器字\t参校字\tV1所答字\tV1把握\tV1理由\tV2所答字\tV2把握\tV2理由\t类别\t说明\t金标\n")
        for c, r1, r2, cat, note in rows:
            g = lambda r, k: (r or {}).get(k, "")  # noqa: E731
            f.write("\t".join(str(x) for x in [c["vol"], c["u"], c["key"], json.dumps(c.get("map_V1", ""), ensure_ascii=False),
                                               c["machine"], c["ref"], g(r1, "char"), g(r1, "conf"), g(r1, "why"),
                                               g(r2, "char"), g(r2, "conf"), g(r2, "why"), cat, note, c.get("gold", "")]) + "\n")
    cnt = Counter(r[3] for r in rows)
    L = [f"# 二选一盲判汇总（{run}）", "", f"共 {len(rows)} 格", "", "| 类别 | 格数 |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in cnt.most_common()]
    # 单路分布（与随机看图 参校43/机器36/异体14/切分7 对比）
    for n, R in (("V1", R1), ("V2", R2)):
        d = Counter()
        for c, *_ in rows:
            if c["route"] == "二选一" and c["id"] in R:
                d[_resolve(c, R[c["id"]], n)[0]] += 1
        tot = sum(d.values())
        if tot:
            L += ["", f"{n} 单路分布（n={tot}）：" + "，".join(f"{k} {v}（{v / tot:.0%}）" for k, v in d.most_common())]
    # 金标回测
    gold = [(c, r1, r2, cat) for c, r1, r2, cat, _ in rows if "gold" in c]
    if gold:
        L += ["", "## 金标回测（人裁，判官看不到）", f"金标格 {len(gold)}，其中走二选一 {sum(1 for g in gold if g[0]['route'] == '二选一')}"]
        byc = defaultdict(lambda: [0, 0])
        for c, r1, r2, cat in gold:
            byc[cat][0] += 1
        L += ["", "| 类别 | 格数 | 判对(选的字=人裁) | 判错 |", "|---|---|---|---|"]
        for cat in [k for k, _ in cnt.most_common()]:
            sub = [(c, r1, r2) for c, r1, r2, ct in gold if ct == cat]
            if not sub:
                continue
            ok = bad = 0
            for c, r1, r2 in sub:
                if cat in ("候选放行", "同字待审"):
                    ch = _resolve(c, r1, "V1")[1]
                    ok += ch == c["gold"]
                    bad += ch != c["gold"]
            L.append(f"| {cat} | {len(sub)} | {ok if cat in ('候选放行', '同字待审') else '-'} | {bad if cat in ('候选放行', '同字待审') else '-'} |")
        cand = [(c, r1) for c, r1, r2, cat in gold if cat == "候选放行"]
        wrong = [c for c, r1 in cand if _resolve(c, r1, "V1")[1] != c["gold"]]
        lo, hi = _wilson(len(wrong), len(cand))
        L += ["", f"候选放行 {len(cand)} 格，错 {len(wrong)} 格；错误率 Wilson 95% 区间 [{lo:.1%}, {hi:.1%}]",
              f"资格门（候选放行≥30 且错 0）：{'通过' if len(cand) >= 30 and not wrong else '未通过'}"]
        if wrong:
            L += ["", "错例：" + "；".join(f"{c['id']}(机{c['machine']}/参{c['ref']}→判{_resolve(c, R1.get(c['id']), 'V1')[1]}，人裁{c['gold']})" for c in wrong[:30])]
        # 人裁分布（对照）
        d = Counter("机器" if c["gold"] == c["machine"] else "参校" if c["gold"] == c["ref"] else "其他" for c, *_ in gold if c["route"] == "二选一")
        L += ["", "人裁分布（二选一格）：" + "，".join(f"{k} {v}" for k, v in d.most_common())]
    (run / a.report).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("prep")
    p.add_argument("--items", required=True)
    p.add_argument("--crops", required=True, help="text_crops 输出目录（items.tsv 里「裁图」相对它）")
    p.add_argument("--prod", help="产物包缓存根（取上下文用），如 /tmp/gm3_cache/prod/995ejelvk0")
    p.add_argument("--gold", help="金标 tsv（册、u、人裁字）")
    p.add_argument("--exclude-pairs", help="每行一对两字（刻形字对/混用字组），命中不进二选一")
    p.add_argument("-o", "--out", required=True)
    p.set_defaults(f=cmd_prep)
    p = sp.add_parser("judge")
    p.add_argument("tasks")
    p.add_argument("--model", default="glm-4v-flash")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(f=cmd_judge)
    p = sp.add_parser("merge")
    p.add_argument("run")
    p.add_argument("--v1", default="V1", help="V1 路结果文件名后缀（res_<名>.jsonl）")
    p.add_argument("--v2", default="V2", help="V2 路结果文件名后缀")
    p.add_argument("-o", "--report", default="报告.md")
    p.set_defaults(f=cmd_merge)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
