"""将参校本对比结果渲染为可对外分享的 Markdown 报告。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .compare import jys_dist


def fmt_pct(num: int, den: int) -> str:
    return f"{num / den * 100:.2f}%" if den else "0.00%"


def _fmt_ref_texts(ref_texts: dict[str, str]) -> str:
    vals = set(ref_texts.values())
    if len(vals) == 1:
        v = next(iter(vals))
        return f"`{v}`" if v else "（空）"
    return " / ".join(f"{k}: `{v}`" for k, v in ref_texts.items())


def render_indel_consensus_md(indel_cons: dict[str, Any] | None, ref_count: int) -> str:
    if ref_count < 2 or not indel_cons:
        return "*（参校本少于 2 份；单本 `ins_1 / del_1 / multi_rep` 明细已写入 JSON 输出 `ins_1_items / del_1_items / multi_rep_items`）*"

    parts: list[str] = []
    ins = indel_cons["ins_1"]
    parts.append(
        f"**参校本单字多出 / 漏字候补（`ins_1`）**：多方同字共识 **`{ins['exact_consensus_total']}` 处**，"
        f"同位不同字 **`{ins['same_pos_diff_text_total']}` 处**，"
        f"单本命中跳空槽位 **`{ins.get('skipped_slot_single_total', 0)}` 处**。\n"
    )
    ins_rows = ins["exact_consensus_items"] + ins["same_pos_diff_text_items"] + ins.get("skipped_slot_single_items", [])
    if ins_rows:
        lines = [
            "| 优先级 | 册:页:列:格（后字） | 跳空槽位 | 参校多出字 | 本版上下文 | 参校上下文 | 命中数 |",
            "|---|---|---|---|---|---|---:|",
        ]
        for x in ins_rows[:30]:
            slot = f"**`{x['skipped_slot']}`**" if x["skipped_slot"] else "—"
            prio = (
                "高（跳空+共识）"
                if x["skipped_slot"] and x["refs_count"] >= 2
                else ("高（跳空）" if x["skipped_slot"] else ("中（多方共识）" if x["refs_count"] >= 2 else "低"))
            )
            lines.append(
                f"| {prio} | `{x['addr']}` | {slot} | {_fmt_ref_texts(x['ref_texts'])} | `{x['ctx_def']}` | `{x['ctx_ref']}` | {x['refs_count']} |"
            )
        parts.append("\n".join(lines))
    else:
        parts.append("- 未发现多方共识 `ins_1` 或跳空槽位漏字候补。")

    dl = indel_cons["del_1"]
    parts.append(f"\n**本版单字多出 / 衍字候补（`del_1`）**：多方共识 **`{dl['exact_consensus_total']}` 处**。")
    if dl["exact_consensus_items"]:
        lines = [
            "| 册:页:列:格 | 本版多出字 | 本版上下文 | 参校上下文 | 命中数 |",
            "|---|---|---|---|---:|",
        ]
        for x in dl["exact_consensus_items"][:20]:
            lines.append(f"| `{x['addr']}` | `{x['def_text']}` | `{x['ctx_def']}` | `{x['ctx_ref']}` | {x['refs_count']} |")
        parts.append("\n" + "\n".join(lines))

    mr = indel_cons["multi_rep"]
    parts.append(
        f"\n**多字不等长替换块（`multi_rep`）**：多方同文共识 **`{mr['exact_consensus_total']}` 处**，"
        f"同位不同文 **`{mr['same_pos_diff_text_total']}` 处**。"
    )
    if mr["exact_consensus_items"]:
        lines = [
            "| 册:页:列:格 | 本版 → 参校 | 本版上下文 | 参校上下文 | 命中数 |",
            "|---|---|---|---|---:|",
        ]
        for x in mr["exact_consensus_items"][:20]:
            lines.append(
                f"| `{x['addr']}` | `{x['def_text']}` → {_fmt_ref_texts(x['ref_texts'])} | `{x['ctx_def']}` | `{x['ctx_ref']}` | {x['refs_count']} |"
            )
        parts.append("\n" + "\n".join(lines))

    return "\n".join(parts)


def render_markdown(
    title: str,
    def_vols: dict[str, str],
    reports: list[dict[str, Any]],
    ngram: dict[str, Any] | None,
    indel_cons: dict[str, Any] | None = None,
) -> str:
    tpl = (Path(__file__).resolve().parent / "template.md").read_text(encoding="utf-8")
    total_chars = sum(len(v) for v in def_vols.values())
    dj = jys_dist(def_vols)

    bullets = "\n".join(
        f"> - 对比**{r['name']}**：**`{r['exact_match_rate'] * 100:.4f}%`**（`{r['exact_equal_chars']:,} / {r['total_def_chars']:,}`）"
        for r in reports
    )
    src_rows = "\n".join(
        f"| **{r['name']}** | **{r['total_ref_chars']:,}** | `{r['jys_dist']['己']:,} / {r['jys_dist']['已']:,} / {r['jys_dist']['巳']:,}` | 对齐 {r['vols_compared']} 册 |"
        for r in reports
    )

    header = "| 指标 / 分类 | " + " | ".join(f"本版 vs **{r['name']}**" for r in reports) + " |"
    sep = "|---|" + "|".join("---:" for _ in reports) + "|"

    def row(label: str, vals: list[str]) -> str:
        return f"| {label} | " + " | ".join(vals) + " |"

    summary_lines = [
        header,
        sep,
        row("**精确一致率（纯汉字）**", [f"**`{r['exact_match_rate']*100:.4f}%`**（{r['exact_equal_chars']:,}）" for r in reports]),
        row("**单字替换总数**", [f"**{r['substitutions_total']:,}**" for r in reports]),
        row("① **错字候选（文意错）**", [f"{r['categories'].get('TYPO_OR_TEXT_DIFF',0):,}（{fmt_pct(r['categories'].get('TYPO_OR_TEXT_DIFF',0), r['substitutions_total'])}）" for r in reports]),
        row("② **己已巳（参校本混用）**", [f"{r['categories'].get('JI_YI_SI',0):,}（{fmt_pct(r['categories'].get('JI_YI_SI',0), r['substitutions_total'])}）" for r in reports]),
        row("③ **异体字**", [f"{r['categories'].get('VARIANT',0):,}（{fmt_pct(r['categories'].get('VARIANT',0), r['substitutions_total'])}）" for r in reports]),
        row("④ **Unicode 未收字 / 占位符**", [f"{r['categories'].get('UNICODE_MISSING',0):,}（{fmt_pct(r['categories'].get('UNICODE_MISSING',0), r['substitutions_total'])}）" for r in reports]),
    ]

    indel_lines = [
        header,
        sep,
        row("参校本单字缺漏（`del_1`）", [f"{r['del_1']:,}" for r in reports]),
        row("参校本单字多出（`ins_1`）", [f"{r['ins_1']:,}" for r in reports]),
        row("多字替换块（`multi_rep`）", [f"{r['multi_rep']:,}" for r in reports]),
        row("多字缺漏 / 多出", [f"缺 {r['del_multi']:,} / 多 {r['ins_multi']:,}" for r in reports]),
    ]

    jys_header = "| 方向（本版 → 对方） | " + " | ".join(f"vs {r['name']}" for r in reports) + " |"
    jys_dirs = ["已->巳", "己->已", "己->巳", "已->己", "巳->已", "巳->己"]
    jys_maps = [{x["pair"]: x["count"] for x in r["top_ji_yi_si"]} for r in reports]
    jys_lines = [jys_header, sep]
    for d in jys_dirs:
        jys_lines.append(row(f"`{d.replace('->', ' → ')}`", [f"{m.get(d, 0):,}" for m in jys_maps]))
    jys_lines.append(row("**合计**", [f"**{r['categories'].get('JI_YI_SI',0):,}**" for r in reports]))

    r0 = reports[0]
    var_list = "、".join(f"`{x['pair'].replace('->', '→')} ({x['count']:,})`" for x in r0["top_variant_pairs"][:15])
    uni_list = "、".join(f"`{x['pair'].replace('->', '→')} ({x['count']:,})`" for x in r0["top_unicode_missing"][:12])
    typo_list = "\n".join(f"- `{x['pair'].replace('->', '→')}`：{x['count']:,} 处" for x in r0["top_typo_pairs"][:15])

    if ngram:
        s_ratio = f"{ngram['strict_ref_suspect'] / ngram['strict_def_suspect']:.1f}×" if ngram["strict_def_suspect"] else "—"
        l_ratio = f"{ngram['loose_ref_suspect'] / ngram['loose_def_suspect']:.1f}×" if ngram["loose_def_suspect"] else "—"
        ng_md = (
            f"对参校本共同反对本版的 **`{ngram['consensus_total']:,}` 处**差异做对称 4-gram 检验：\n\n"
            f"| 检验口径 | 本版高度疑似错 | 参校本同时高度疑似错 | 倍数 |\n"
            f"|---|---:|---:|---:|\n"
            f"| 严格阈值 | **{ngram['strict_def_suspect']}** | **{ngram['strict_ref_suspect']}** | **{s_ratio}** |\n"
            f"| 宽松阈值 | **{ngram['loose_def_suspect']}** | **{ngram['loose_ref_suspect']}** | **{l_ratio}** |"
        )
    else:
        ng_md = "*（未开启 `--ngram-check` 或参校本少于 2 份）*"

    repls = {
        "{{BOOK_TITLE}}": title,
        "{{VOL_COUNT}}": str(len(def_vols)),
        "{{TOTAL_CHARS}}": f"{total_chars:,}",
        "{{HEADLINE_BULLETS}}": bullets,
        "{{DEF_JYS}}": f"`{dj['己']:,} / {dj['已']:,} / {dj['巳']:,}`（合计 {sum(dj.values()):,}）",
        "{{SOURCE_ROWS}}": src_rows,
        "{{SUMMARY_TABLE}}": "\n".join(summary_lines),
        "{{INDEL_TABLE}}": "\n".join(indel_lines),
        "{{JI_YI_SI_TABLE}}": "\n".join(jys_lines),
        "{{VARIANT_TOP_LIST}}": f"以 **{r0['name']}** 为例：{var_list}",
        "{{UNICODE_MISSING_LIST}}": f"以 **{r0['name']}** 为例：{uni_list}",
        "{{TYPO_TOP_LIST}}": typo_list,
        "{{NGRAM_SECTION}}": ng_md,
        "{{INDEL_CONSENSUS_SECTION}}": render_indel_consensus_md(indel_cons, len(reports)),
    }
    for k, v in repls.items():
        tpl = tpl.replace(k, v)
    return tpl
