"""逐字对齐、非 1 对 1 增删共识、跳空槽位报警与对称 4-gram 检验。"""

from __future__ import annotations

import difflib
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .classify import JI_YI_SI, build_variant_graph, classify_substitution, load_opencc
from .loader import load_book_default, load_ref_dir, load_ref_txt, parse_vol_filter

_ADDR_ROW_RE = re.compile(r"^([^:]+:\d+:\d+):(\d+)([ab]?)$")


def detect_skipped_slot(prev_addr: str, next_addr: str) -> str:
    """判断前后两字是否位于同一列且中间存在跳空行号（如 `228:8:11` 与 `228:8:13` → `228:8:12`）。"""
    if not prev_addr or not next_addr:
        return ""
    m1 = _ADDR_ROW_RE.match(prev_addr)
    m2 = _ADDR_ROW_RE.match(next_addr)
    if not m1 or not m2 or m1.group(1) != m2.group(1):
        return ""
    r1, r2 = int(m1.group(2)), int(m2.group(2))
    if r2 - r1 == 2:
        return f"{m1.group(1)}:{r1 + 1}"
    if r2 - r1 > 2:
        return f"{m1.group(1)}:{r1 + 1}..{r2 - 1}"
    return ""


def jys_dist(vols: dict[str, str]) -> dict[str, int]:
    c = Counter()
    for t in vols.values():
        for ch in JI_YI_SI:
            c[ch] += t.count(ch)
    return {ch: int(c[ch]) for ch in ("己", "已", "巳")}


def compare_edition(
    name: str,
    def_vols: dict[str, str],
    def_addrs: dict[str, list[str]],
    ref_vols: dict[str, str],
    adj: dict[str, set[str]],
    non_vars: set[frozenset[str]],
    ccs: list[Any],
    max_indel_items: int = 50,
) -> tuple[
    dict[str, Any],
    dict[tuple[str, int], tuple[str, str, str]],
    dict[str, dict[tuple[str, int, int], dict[str, Any]]],
]:
    cats = Counter()
    jys_pairs = Counter()
    typo_pairs = Counter()
    var_pairs = Counter()
    uni_pairs = Counter()
    del_1 = ins_1 = multi_rep = del_multi = ins_multi = 0
    equal_total = def_total = ref_total = 0
    diff_map: dict[tuple[str, int], tuple[str, str, str]] = {}
    indel_maps: dict[str, dict[tuple[str, int, int], dict[str, Any]]] = {
        "ins_1": {},
        "del_1": {},
        "multi_rep": {},
    }

    common = sorted(set(def_vols) & set(ref_vols), key=lambda x: int(x))
    for vk in common:
        a, b = def_vols[vk], ref_vols[vk]
        va = def_addrs[vk]
        def_total += len(a)
        ref_total += len(b)
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                equal_total += i2 - i1
            elif tag == "delete":
                ln = i2 - i1
                if ln == 1:
                    del_1 += 1
                    addr = va[i1] if i1 < len(va) else ""
                    indel_maps["del_1"][(vk, i1, i2)] = {
                        "vol": vk,
                        "addr": addr,
                        "def_text": a[i1:i2],
                        "ref_text": "",
                        "ctx_def": f"{a[max(0, i1 - 5):i1]}[{a[i1:i2]}]{a[i2:min(len(a), i2 + 5)]}",
                        "ctx_ref": f"{b[max(0, j1 - 5):j1]}[]{b[j2:min(len(b), j2 + 5)]}",
                        "skipped_slot": "",
                    }
                else:
                    del_multi += ln
            elif tag == "insert":
                ln = j2 - j1
                if ln == 1:
                    ins_1 += 1
                    prev_addr = va[i1 - 1] if i1 > 0 else ""
                    next_addr = va[i1] if i1 < len(va) else ""
                    skipped = detect_skipped_slot(prev_addr, next_addr)
                    indel_maps["ins_1"][(vk, i1, i2)] = {
                        "vol": vk,
                        "addr": next_addr or prev_addr,
                        "prev_addr": prev_addr,
                        "next_addr": next_addr,
                        "def_text": "",
                        "ref_text": b[j1:j2],
                        "ctx_def": f"{a[max(0, i1 - 5):i1]}|{a[i1:min(len(a), i1 + 5)]}",
                        "ctx_ref": f"{b[max(0, j1 - 5):j1]}[{b[j1:j2]}]{b[j2:min(len(b), j2 + 5)]}",
                        "skipped_slot": skipped,
                    }
                else:
                    ins_multi += ln
            elif tag == "replace":
                if (i2 - i1) == (j2 - j1):
                    for k in range(i2 - i1):
                        ca, cb = a[i1 + k], b[j1 + k]
                        cat = classify_substitution(ca, cb, adj, non_vars, ccs)
                        cats[cat] += 1
                        pair_key = f"{ca}->{cb}"
                        if cat == "JI_YI_SI":
                            jys_pairs[pair_key] += 1
                        elif cat == "UNICODE_MISSING":
                            uni_pairs[pair_key] += 1
                        elif cat == "VARIANT":
                            var_pairs[pair_key] += 1
                        else:
                            typo_pairs[pair_key] += 1
                            diff_map[(vk, i1 + k)] = (
                                ca,
                                cb,
                                a[max(0, i1 + k - 2) : min(len(a), i1 + k + 3)],
                            )
                else:
                    multi_rep += 1
                    addr = va[i1] if i1 < len(va) else ""
                    indel_maps["multi_rep"][(vk, i1, i2)] = {
                        "vol": vk,
                        "addr": addr,
                        "def_text": a[i1:i2],
                        "ref_text": b[j1:j2],
                        "ctx_def": f"{a[max(0, i1 - 4):i1]}[{a[i1:i2]}]{a[i2:min(len(a), i2 + 4)]}",
                        "ctx_ref": f"{b[max(0, j1 - 4):j1]}[{b[j1:j2]}]{b[j2:min(len(b), j2 + 4)]}",
                        "skipped_slot": "",
                    }

    # 跳空槽位优先排在最前
    ins_1_sorted = sorted(
        indel_maps["ins_1"].values(),
        key=lambda x: (0 if x["skipped_slot"] else 1, int(x["vol"]), x["addr"]),
    )
    del_1_sorted = list(indel_maps["del_1"].values())
    multi_sorted = list(indel_maps["multi_rep"].values())

    subs = sum(cats.values())
    res = {
        "name": name,
        "vols_compared": len(common),
        "total_def_chars": def_total,
        "total_ref_chars": ref_total,
        "exact_equal_chars": equal_total,
        "exact_match_rate": round(equal_total / def_total, 6) if def_total else 0.0,
        "substitutions_total": subs,
        "categories": dict(cats),
        "jys_dist": jys_dist(ref_vols),
        "del_1": del_1,
        "ins_1": ins_1,
        "multi_rep": multi_rep,
        "del_multi": del_multi,
        "ins_multi": ins_multi,
        "top_ji_yi_si": [{"pair": k, "count": v} for k, v in jys_pairs.most_common(10)],
        "top_variant_pairs": [{"pair": k, "count": v} for k, v in var_pairs.most_common(20)],
        "top_unicode_missing": [{"pair": k, "count": v} for k, v in uni_pairs.most_common(15)],
        "top_typo_pairs": [{"pair": k, "count": v} for k, v in typo_pairs.most_common(20)],
        "ins_1_items": ins_1_sorted[:max_indel_items],
        "del_1_items": del_1_sorted[:max_indel_items],
        "multi_rep_items": multi_sorted[:max_indel_items],
    }
    return res, diff_map, indel_maps


def build_indel_consensus(
    ref_names: list[str],
    indel_maps_list: list[dict[str, dict[tuple[str, int, int], dict[str, Any]]]],
    max_items: int = 50,
) -> dict[str, Any]:
    """汇总多份参校本共同命中的 `ins_1 / del_1 / multi_rep`，以及单本命中跳空槽位的 `ins_1`。"""
    out: dict[str, Any] = {}
    for kind in ("ins_1", "del_1", "multi_rep"):
        by_key: dict[tuple[str, int, int], list[tuple[str, dict[str, Any]]]] = defaultdict(list)
        for rname, imap in zip(ref_names, indel_maps_list):
            for key, item in imap[kind].items():
                by_key[key].append((rname, item))

        exact_consensus: list[dict[str, Any]] = []
        same_pos_diff_text: list[dict[str, Any]] = []
        skipped_slot_single: list[dict[str, Any]] = []

        for _, hits in by_key.items():
            first_item = hits[0][1]
            texts = [h[1]["ref_text"] for h in hits]
            refs = [h[0] for h in hits]
            entry = {
                "vol": first_item["vol"],
                "addr": first_item["addr"],
                "skipped_slot": first_item.get("skipped_slot", ""),
                "def_text": first_item["def_text"],
                "ref_texts": dict(zip(refs, texts)),
                "ctx_def": first_item["ctx_def"],
                "ctx_ref": first_item["ctx_ref"],
                "refs_count": len(hits),
            }
            if len(hits) >= 2:
                if len(set(texts)) == 1:
                    exact_consensus.append(entry)
                else:
                    same_pos_diff_text.append(entry)
            elif kind == "ins_1" and first_item.get("skipped_slot"):
                skipped_slot_single.append(entry)

        exact_consensus.sort(key=lambda x: (0 if x["skipped_slot"] else 1, -x["refs_count"], int(x["vol"]), x["addr"]))
        same_pos_diff_text.sort(key=lambda x: (0 if x["skipped_slot"] else 1, int(x["vol"]), x["addr"]))
        skipped_slot_single.sort(key=lambda x: (int(x["vol"]), x["addr"]))

        out[kind] = {
            "exact_consensus_total": len(exact_consensus),
            "exact_consensus_items": exact_consensus[:max_items],
            "same_pos_diff_text_total": len(same_pos_diff_text),
            "same_pos_diff_text_items": same_pos_diff_text[:max_items],
        }
        if kind == "ins_1":
            out[kind]["skipped_slot_single_total"] = len(skipped_slot_single)
            out[kind]["skipped_slot_single_items"] = skipped_slot_single[:max_items]
    return out


def ngram_consensus_check(
    def_vols: dict[str, str],
    diff_maps: list[dict[tuple[str, int], tuple[str, str, str]]],
) -> dict[str, Any]:
    common_keys = set(diff_maps[0].keys())
    for dm in diff_maps[1:]:
        common_keys &= set(dm.keys())
    consensus = [
        (vk, idx, diff_maps[0][(vk, idx)][0], diff_maps[0][(vk, idx)][1])
        for (vk, idx) in common_keys
        if len({dm[(vk, idx)][1] for dm in diff_maps}) == 1
    ]
    g4 = Counter()
    for t in def_vols.values():
        for i in range(len(t) - 3):
            g4[t[i : i + 4]] += 1

    strict_def = strict_ref = loose_def = loose_ref = 0
    for vk, idx, _, cb in consensus:
        t = def_vols[vk]
        def_score = sum(g4[t[s : s + 4]] for s in range(max(0, idx - 3), min(len(t) - 3, idx + 1)))
        alt = t[max(0, idx - 3) : idx] + cb + t[idx + 1 : min(len(t), idx + 4)]
        pos = min(3, idx)
        ref_score = sum(g4[alt[s : s + 4]] for s in range(max(0, pos - 3), min(len(alt) - 3, pos + 1)))
        if def_score <= 6 and ref_score >= 12 and ref_score >= 3.0 * max(1, def_score):
            strict_def += 1
        elif ref_score <= 6 and def_score >= 12 and def_score >= 3.0 * max(1, ref_score):
            strict_ref += 1
        if def_score <= 8 and (ref_score - def_score) >= 5 and ref_score >= 2.0 * max(1, def_score):
            loose_def += 1
        elif ref_score <= 8 and (def_score - ref_score) >= 5 and def_score >= 2.0 * max(1, ref_score):
            loose_ref += 1
    return {
        "consensus_total": len(consensus),
        "strict_def_suspect": strict_def,
        "strict_ref_suspect": strict_ref,
        "loose_def_suspect": loose_def,
        "loose_ref_suspect": loose_ref,
    }


def run_comparison(
    book_title: str,
    book_dir: Path,
    refs: list[tuple[str, Path]],
    *,
    vol_filter: list[str] | None = None,
    unihan_path: Path | None = None,
    ledger_path: Path | None = None,
    non_var_path: Path | None = None,
    extra_var_path: Path | None = None,
    use_gm_dicts: bool = True,
    ngram_check: bool = False,
    max_indel_items: int = 50,
) -> tuple[dict[str, Any], dict[str, str]]:
    """执行完整比对，返回 `(result_json, def_vols)`。"""
    vf = parse_vol_filter(vol_filter)
    def_vols, def_addrs = load_book_default(book_dir, vol_filter=vf)
    if not def_vols:
        raise ValueError(f"在 {book_dir} 未找到匹配的 *.char.json")

    adj, non_vars = build_variant_graph(
        unihan_path,
        ledger_path,
        non_var_path,
        extra_var_path,
        use_gm_dicts=use_gm_dicts,
    )
    ccs = load_opencc()

    reports, diff_maps, indel_maps_list, ref_names = [], [], [], []
    vol_keys = sorted(def_vols.keys(), key=lambda x: int(x))
    for name, p in refs:
        rvols = load_ref_dir(p, vol_keys) if p.is_dir() else load_ref_txt(p, def_vols)
        rep, dm, im = compare_edition(
            name,
            def_vols,
            def_addrs,
            rvols,
            adj,
            non_vars,
            ccs,
            max_indel_items=max_indel_items,
        )
        reports.append(rep)
        diff_maps.append(dm)
        indel_maps_list.append(im)
        ref_names.append(name)

    ngram = ngram_consensus_check(def_vols, diff_maps) if ngram_check and len(diff_maps) >= 2 else None
    indel_cons = (
        build_indel_consensus(ref_names, indel_maps_list, max_items=max_indel_items)
        if len(indel_maps_list) >= 2
        else None
    )
    result = {
        "book_title": book_title,
        "vols": len(def_vols),
        "reports": reports,
        "ngram_check": ngram,
        "indel_consensus": indel_cons,
    }
    return result, def_vols
