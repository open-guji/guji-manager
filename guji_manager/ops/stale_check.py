"""只读巡检：用户最晚人裁 vs 在用刻例（不写库）。由 CV4 的 stale_check.py 并入（GM2 12-25）。

用法：``python3 -m guji_manager.ops.stale_check <工作区id> <本机数据目录 $GUJI_DATA_HOME/main/<ws>> <out.tsv> [--all] [--looks 看图.tsv]``
前置：``guji db pull``（manager ≥0.8.153；pull 前 ``export GUJI_DATA_SNAPSHOT=0``）。

判法：feedback/decisions/<册>.jsonl 里 level=human、kind=confirm、有字的，按「书＋册＋格号」取 ts 最晚一条（册名去前导零）；
找刻例**先按 u**：用身份账 feedback/uid（每页取最晚一行）把决定的 u 换成现址，按「册＋u」，不按裸 u；u 在账里找不到才按决定的格号。
刻例在用＝在 exemplars 且不在 evictions；字不同才列。

分栏：首次字待定／地址疑漂移（只列不动）／刻例要跟／入库时是别的u（平移误报）／格号多u且入库无u（疑平移，核）／已撤／已逐出（后两类只在 --all 时列）。
口径（CV0 12-25）：
- 要停只看「库标和图」，不拿人裁比：给了 ``--looks``（列：刻例、看图字）时，库标＝图字的行加备注「库标＝图，人裁进金标待更正」，
  库标≠图字的备注「库标≠图」；没给就不下结论（列「看图」留空）。
- 事件 via 是 cluster_follow／cluster_unknown 的，是整簇带出来的，列「整簇带出」单列标记；**不改任何级别，也不下「算不算人裁」的结论**（等用户答复）。
- 「本人」列只是提交人是否在 manager 本人名单（或历史写法 user／sheldon），不是结论；provenance=human 不等于本人。
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys

CLUSTER_VIA = ("cluster_follow", "cluster_unknown")


def _vn(v) -> str:
    return str(v).lstrip("0") or "0"


def _nk(a: str) -> str:
    p = str(a).split(":")
    return _vn(p[0]) + ":" + ":".join(p[1:])


def via_of(d: dict) -> str:
    """事件的 via（整簇带出的标记）：顶层、extra、extra._ev.p 里找。"""
    ex = d.get("extra") if isinstance(d.get("extra"), dict) else {}
    p = ((ex.get("_ev") or {}).get("p")) or {}
    for src in (d, ex, p):
        v = src.get("via") if isinstance(src, dict) else None
        if v:
            return str(v)
    return ""


def _owner_fn():
    try:
        from ..voter import is_owner_by
    except Exception:  # noqa: BLE001
        return None
    return is_owner_by


def run(ws: str, root: str, out: str, *, show_all: bool = False, looks: dict[str, str] | None = None,
        is_owner_by=None) -> dict:
    is_owner_by = is_owner_by or _owner_fn()

    def own(by):
        by = str(by or "")
        if by.lower() in ("sheldon", "user"):
            return "Y"
        if is_owner_by is None:
            return "?"
        try:
            return "Y" if is_owner_by(by) else "N"
        except Exception:  # noqa: BLE001
            return "?"

    def bykind(by):
        by = str(by or "")
        return by.split(":")[0] + ":*" if by.startswith(("member:", "anon:")) else (by or "空")

    S = f"{root}/output/glyph_store"
    LAB: dict = {}
    for f in glob.glob(f"{S}/instances/*.jsonl"):
        for ln in open(f, encoding="utf8"):
            d = json.loads(ln)
            LAB[d["instance_id"]] = d
    EV = ({json.loads(ln)["instance_id"] for ln in open(f"{S}/evictions.jsonl", encoding="utf8")}
          if os.path.exists(f"{S}/evictions.jsonl") else set())
    EX = {json.loads(ln)["instance_id"] for ln in open(f"{S}/exemplars.jsonl", encoding="utf8")}
    ADM = {}
    for ln in open(f"{S}/admissions.jsonl", encoding="utf8"):
        d = json.loads(ln)
        ADM[d["instance_id"]] = d
    CHARS = {LAB[i]["label"] for i in EX if i in LAB}

    UADDR: dict = {}      # (册去零, u) -> 现址
    for f in glob.glob(f"{root}/feedback/uid/*.jsonl"):
        pg: dict = {}
        for ln in open(f, encoding="utf8"):
            d = json.loads(ln)
            if d.get("kind") != "uid_ledger" or not d.get("map"):
                continue
            if d["page"] not in pg or d["ts"] >= pg[d["page"]]["ts"]:
                pg[d["page"]] = d
        for d in pg.values():
            for addr, u in d["map"].items():
                UADDR[(_vn(addr.split(":")[0]), int(u))] = addr
    srcs = sorted({k.split(":", 1)[0] for k in LAB})
    CONS = set()
    cf = f"{root}/feedback/consumed/glyphdb_admit.jsonl"
    if os.path.exists(cf):
        for ln in open(cf, encoding="utf8"):
            try:
                CONS.add(json.loads(ln)["event"])
            except Exception:  # noqa: BLE001
                pass
    UA: dict = {}
    EVU: dict = {}
    for f in glob.glob(f"{root}/feedback/decisions/*.jsonl"):
        for ln in open(f, encoding="utf8"):
            d = json.loads(ln)
            if d.get("u") is None:
                continue
            UA.setdefault(_nk(d["cell_key"]), set()).add(int(d["u"]))
            EVU[d["id"]] = int(d["u"])
    from ..event_root import root_id
    EVR = {root_id(k): v for k, v in EVU.items()}      # 抄件号（~q／~r／~u）按根号也能查到
    last: dict = {}
    OWNV = set()
    for f in glob.glob(f"{root}/feedback/decisions/*.jsonl"):
        for ln in open(f, encoding="utf8"):
            d = json.loads(ln)
            if d.get("level") != "human" or d.get("kind") != "confirm" or not d.get("value"):
                continue
            k = _nk(d["cell_key"])
            if own(d.get("submitted_by")) == "Y":
                OWNV.add((k, d["value"]))
            if k not in last or d["ts"] > last[k]["ts"]:
                last[k] = d

    cnt: collections.Counter = collections.Counter()
    rows = []
    for k, d in last.items():
        du = d.get("u")
        how = "地址"
        drift = False
        iid = None
        cur = UADDR.get((_vn(k.split(":")[0]), int(du))) if du is not None else None
        if cur is not None:
            iid = next((f"{s}:{cur}" for s in srcs if f"{s}:{cur}" in LAB), None)
            if iid is not None:
                how = "u现址"
                if _nk(cur) != _nk(k):
                    drift = True
                    how = "u现址≠决定格号"
        if iid is None:
            k0 = d["cell_key"]
            iid = next((f"{s}:{x}" for x in (k0, k) for s in srcs if f"{s}:{x}" in LAB), None)
            if iid is not None and cur is not None and _nk(cur) != _nk(k):
                drift = True
        if iid is None:
            cnt["决定格无刻例（未覆盖）"] += 1
            continue
        lab = LAB[iid]["label"]
        if lab == d["value"]:
            cnt["一致"] += 1
            continue
        act = iid in EX and iid not in EV
        a = ADM.get(iid, {})
        if str(a.get("provenance") or "").startswith("human_revoked"):
            cat = "已撤（human_revoked）"
        elif not act:
            cat = "已逐出"
        elif drift:
            cat = "地址疑漂移"
        elif d["value"] not in CHARS:
            cat = "首次字待定"
        else:
            cat = "刻例要跟"
        ut = None
        if cat == "刻例要跟" and du is not None:
            try:
                ev = json.loads(a["evidence"]) if isinstance(a.get("evidence"), str) else a.get("evidence")
            except Exception:  # noqa: BLE001
                ev = None
            _e = (ev or {}).get("event") if ev else None
            ut = (EVU.get(_e) if EVU.get(_e) is not None else EVR.get(root_id(_e))) if _e else None
            if ut is None and ev and ev.get("u") is not None:
                ut = int(ev["u"])
            p = iid.split(":", 1)[1].split(":")
            us = UA.get(_vn(p[0]) + ":" + ":".join(p[1:]), set())
            if ut is not None and int(ut) != int(du):
                cat = "入库时是别的u（平移误报）"
            elif ut is None and len(us) > 1:
                cat = "格号多u且入库无u（疑平移，核）"
        cnt[cat] += 1
        if cat in ("已逐出", "已撤（human_revoked）") and not show_all:
            continue
        via = via_of(d)
        clus = "整簇带出" if via in CLUSTER_VIA else ""
        look = ""
        note = ""
        if looks is not None:
            look = looks.get(iid, "")
            if look:
                note = "库标＝图，人裁进金标待更正" if look == lab else "库标≠图"
        rows.append((cat, iid, lab, d["value"], d["ts"][:16], d.get("batch"), d.get("source"),
                     "Y" if own(d.get("submitted_by")) == "Y" else ("Y*" if (k, d["value"]) in OWNV else own(d.get("submitted_by"))),
                     bykind(d.get("submitted_by")), a.get("admitted_at", "")[:16], a.get("provenance"), d.get("u"),
                     UADDR.get((_vn(k.split(":")[0]), int(du))) if du is not None else None, how,
                     "Y" if d.get("id") in CONS else "N", ut, via, clus, look, note))
    rows.sort(key=lambda r: tuple(str(x) for x in r))
    with open(out, "w", encoding="utf8") as w:
        w.write("分栏\t刻例\t库标\t用户最晚人裁\t人裁时间\t批\t来源\t本人\t提交人类\t入库时间\tprovenance\t决定u\tu现址\t比法\t已记入库账\t入库时u\tvia\t整簇带出\t看图\t备注\n")
        for r in rows:
            w.write("\t".join(map(str, r)) + "\n")
    return dict(cnt)


def main(argv: list[str] | None = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    show_all = "--all" in a
    looks = None
    if "--looks" in a:
        i = a.index("--looks")
        fn = a[i + 1]
        del a[i:i + 2]
        looks = {}
        for ln in open(fn, encoding="utf8").read().splitlines()[1:]:
            f = ln.split("\t")
            if len(f) >= 2:
                looks[f[0]] = f[1]
    a = [x for x in a if x != "--all"]
    if len(a) != 3:
        print(__doc__)
        return 2
    print(a[0], run(a[0], a[1], a[2], show_all=show_all, looks=looks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
