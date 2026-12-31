"""4f-3（视觉 4c）：字形库 256×256 切片墨量余弦聚类、离群与特殊字自检。

- 从 `https://blob.open-guji.com/sha256/{sha[:2]}/{sha}.png` 拉取不可变切片；
- 下采样为 20×20 反相墨量向量并做 L2 归一化；
- 计算每个字簇内部的留一法（leave-one-out）余弦相似度；
- 标出离群样本（`<0.45` / `<0.35`）、低内聚字簇、空白片、单样本字、`EXT_B_TO_G` 与 `NON_CJK_SYMBOL`。

纯数学函数 `classify_char_group` 与 `compute_loo_cosines` 仅依赖标准库；
图像处理与网络抓取按需延迟导入 `PIL` / `numpy`。
"""

from __future__ import annotations

import io
import math
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

BLOB_BASE_URL = "https://blob.open-guji.com/sha256"


def blob_url_for_sha(sha256: str, base_url: str = BLOB_BASE_URL) -> str:
    h = sha256.strip().lower()
    return f"{base_url.rstrip('/')}/{h[:2]}/{h}.png"


def classify_char_group(ch: str) -> str:
    """区分普通 BMP 汉字、扩展 B–G 汉字、非汉字/符号。"""
    if not ch:
        return "EMPTY"
    cp = ord(ch[0])
    if 0x20000 <= cp <= 0x323AF:
        return "EXT_B_TO_G"
    if (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0xF900 <= cp <= 0xFAFF
    ):
        return "CJK_BMP"
    return "NON_CJK_SYMBOL"


def compute_loo_cosines(vectors: list[list[float]]) -> list[float]:
    """纯 Python 计算组内每个 L2 归一化向量的留一法（leave-one-out）余弦相似度。

    `n < 2` 返回空列表。
    """
    n = len(vectors)
    if n < 2:
        return []
    dim = len(vectors[0])
    total = [0.0] * dim
    for v in vectors:
        for j in range(dim):
            total[j] += v[j]
    sims: list[float] = []
    for v in vectors:
        other = [total[j] - v[j] for j in range(dim)]
        norm_o = math.sqrt(sum(x * x for x in other))
        norm_v = math.sqrt(sum(x * x for x in v))
        if norm_o == 0.0 or norm_v == 0.0:
            sims.append(0.0)
        else:
            dot = sum(v[j] * other[j] for j in range(dim))
            sims.append(dot / (norm_v * norm_o))
    return sims


def _fetch_and_vectorize(sha: str, size: int = 20, timeout: int = 20) -> list[float] | str:
    """拉取 PNG 切片并转为 L2 归一化墨量向量；空白返回 `'BLANK'`，错误返回 `'ERR'`。"""
    try:
        from PIL import Image
    except ImportError as e:
        raise RuntimeError("视觉 4c 需要 Pillow（pip install pillow）") from e

    url = blob_url_for_sha(sha)
    req = urllib.request.Request(url, headers={"User-Agent": "guji-manager-qc4f/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except (urllib.error.URLError, TimeoutError):
        return "ERR"
    try:
        img = Image.open(io.BytesIO(raw)).convert("L").resize((size, size))
    except Exception:
        return "ERR"
    pixels = list(img.getdata())
    # 反相：白底黑字 -> 墨量越大值越高
    vec = [max(0.0, 255.0 - float(p)) for p in pixels]
    if sum(vec) < 1e-3 * len(vec):
        return "BLANK"
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return "BLANK"
    return [x / norm for x in vec]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * p
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] * (hi - idx) + sorted_vals[hi] * (idx - lo)


def summarize_visual_clusters(
    cluster_items: dict[str, list[tuple[str, list[float]]]],
    *,
    outlier_thresh: float = 0.45,
    severe_thresh: float = 0.35,
    total_counts: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """纯函数：给定 `{char: [(instance_id, vec), ...]}` 计算留一余弦统计与离群清单。"""
    all_sims: list[float] = []
    outliers: list[dict[str, Any]] = []
    cluster_stats: list[dict[str, Any]] = []

    for ch, pairs in cluster_items.items():
        if len(pairs) < 2:
            continue
        ids = [p[0] for p in pairs]
        vecs = [p[1] for p in pairs]
        sims = compute_loo_cosines(vecs)
        all_sims.extend(sims)
        s_sorted = sorted(sims)
        mean_sim = sum(sims) / len(sims)
        cluster_stats.append(
            {
                "char": ch,
                "sampled_n": len(pairs),
                "total_n": (total_counts or {}).get(ch, len(pairs)),
                "mean_sim": round(mean_sim, 4),
                "min_sim": round(s_sorted[0], 4),
                "p10_sim": round(_percentile(s_sorted, 0.10), 4),
            }
        )
        for iid, sim in zip(ids, sims):
            if sim < outlier_thresh:
                outliers.append(
                    {
                        "char": ch,
                        "instance_id": iid,
                        "loo_cosine": round(sim, 4),
                        "severity": "SEVERE" if sim < severe_thresh else "OUTLIER",
                    }
                )

    all_sorted = sorted(all_sims)
    outliers.sort(key=lambda r: r["loo_cosine"])
    cluster_stats.sort(key=lambda r: r["mean_sim"])
    metrics = {
        "clusters_audited": len(cluster_stats),
        "global_mean_loo_cosine": round(sum(all_sims) / len(all_sims), 4) if all_sims else 0.0,
        "global_p05_loo_cosine": round(_percentile(all_sorted, 0.05), 4) if all_sorted else 0.0,
        "outliers_lt_045": sum(1 for r in outliers if r["loo_cosine"] < outlier_thresh),
        "outliers_lt_035": sum(1 for r in outliers if r["loo_cosine"] < severe_thresh),
        "lowest_cohesion_clusters_top15": cluster_stats[:15],
    }
    return outliers, metrics


def run_visual_4c_audit(
    instances: list[dict[str, Any]],
    *,
    max_per_char: int = 10,
    workers: int = 12,
    outlier_thresh: float = 0.45,
    severe_thresh: float = 0.35,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """对活跃刻例执行全量特殊字统计 + 抽样切片留一余弦聚类核查。"""
    by_char: dict[str, list[dict[str, Any]]] = defaultdict(list)
    special_counts: Counter[str] = Counter()
    special_samples: dict[str, list[Any]] = defaultdict(list)

    for inst in instances:
        ch = str(inst.get("label") or "").strip()
        if not ch:
            continue
        by_char[ch].append(inst)
        grp = classify_char_group(ch)
        if grp in ("EXT_B_TO_G", "NON_CJK_SYMBOL"):
            special_counts[grp] += 1
            if len(special_samples[grp]) < 20:
                if grp == "EXT_B_TO_G":
                    if ch not in special_samples[grp]:
                        special_samples[grp].append(ch)
                else:
                    special_samples[grp].append([ch, inst.get("instance_id", "")])

    total_counts = {ch: len(lst) for ch, lst in by_char.items()}
    singleton_chars = sum(1 for n in total_counts.values() if n == 1)
    rare_2_chars = sum(1 for n in total_counts.values() if n == 2)

    tasks: list[tuple[str, str, str]] = []
    for ch, lst in by_char.items():
        if len(lst) < 2:
            continue
        # 均匀抽样，避免只抽到前面册
        if len(lst) > max_per_char:
            step = len(lst) / max_per_char
            picked = [lst[int(i * step)] for i in range(max_per_char)]
        else:
            picked = lst
        for inst in picked:
            sha = str(inst.get("patch_sha") or inst.get("patch_sha256") or "").strip()
            if sha:
                tasks.append((ch, str(inst.get("instance_id") or ""), sha))

    cluster_items: dict[str, list[tuple[str, list[float]]]] = defaultdict(list)
    blank_patches = 0
    fetch_errors = 0
    fetched = 0

    with ThreadPoolExecutor(max_workers=workers) as ex:
        fut_map = {ex.submit(_fetch_and_vectorize, sha): (ch, iid) for ch, iid, sha in tasks}
        for fut in as_completed(fut_map):
            ch, iid = fut_map[fut]
            v = fut.result()
            if isinstance(v, str):
                if v == "BLANK":
                    blank_patches += 1
                else:
                    fetch_errors += 1
            else:
                fetched += 1
                cluster_items[ch].append((iid, v))

    outliers, cluster_metrics = summarize_visual_clusters(
        cluster_items,
        outlier_thresh=outlier_thresh,
        severe_thresh=severe_thresh,
        total_counts=total_counts,
    )
    metrics = {
        "step": "4c-visual",
        "active_instances": len(instances),
        "distinct_chars": len(by_char),
        "singleton_chars": singleton_chars,
        "rare_2_chars": rare_2_chars,
        "special_chars": dict(special_counts),
        "special_samples": dict(special_samples),
        "patches_fetched": fetched,
        "fetch_errors": fetch_errors,
        "blank_patches": blank_patches,
        **cluster_metrics,
    }
    return outliers, metrics
