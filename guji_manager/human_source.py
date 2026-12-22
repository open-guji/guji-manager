"""level=human 却是模型写的行（按来源分档，总管 12-22）。

库里 text_decision 的 ``level`` 有些是模型写成 human 的（claude-newchar-review、anon:SJ-*、model、歲暫歸一 等批）；
换包保护里它们按 AI 级对待，不能盖用户本人的人裁或读者票，也不能被当成「有生效裁定」去落字。
用户本人（``user``）和来源不明（local-dev@127.0.0.1 等）照人裁对待、排最前，但不记成用户本人。
名单来自 ai-team ``domain/GM/GM2/human-census-1222/人裁来源按批分档-payload核.tsv``（档＝模型）与 dataset
``human-review/model-batches/v1/batches.tsv``；新批次按提交人前缀兜底。
"""
from __future__ import annotations

MODEL_BATCHES = frozenset({
    "GM2-zm-revvoid-ubackfill-20261126",
    "H-A23-719-variants-1024",
    "H-A23-bukucheck-138-1025",
    "H-A23-vol14-60-1-5-1024",
    "H-A24-bian-human-1026",
    "H-A24-bian-human-1026b",
    "H-A24-pua-pick-1106",
    "H-A24-rollout-fix-1025",
    "H-A24-unified-fix-1026",
    "H-A24-variant-relabel-1024",
    "H-A24-vol04-align-fix-1025",
    "H-A24-xz-labels-1101",
    "H-A31-code-conflict-1103",
    "H-A31-relabel-1025",
    "H-A34-vol01-known-errors-1023",
    "H-A34-vol01-legacy-handedits-1023",
    "H-A34-vol01-legacy-handedits-1023-anchored",
    "H-A34-vol01-legacy-handedits-1023b-anchored",
    "H-A34-vol01-legacy-handedits-1023c-anchored",
    "H-boxfix-vol01-2026-10-18",
    "H-glyph-topup-1104",
    "H-mojibake-fix-20260927",
    "H-newchar-1025-1",
    "H-newchar-1027-2",
    "H-newchar-1031-1031",
    "H-newchar-1104-m2",
    "H-newchar-1104-sing",
    "H-newchar-1201-f8",
    "H-qtw-rebind-u-20261202",
    "H-r10-rebind-1105",
    "H-r10-rebind-1105b",
    "H-r9b-1104a",
    "H-r9b-1104b",
    "H-r9b-1104c",
    "H-r9b-1105a",
    "H-r9b-1105b",
    "H-r9b-1105c",
    "H-rerun-diff-vol01-1019",
    "H-rerun045-vol01-1019b",
    "H-vol01-rebind-1020",
    "H-vol01-user-1020",
    "H-web-013-2026-12-04-2152",
    "H-web-059-2026-12-04-2215",
    "H-web-vol01-2026-10-18",
    "SJ-L1取消归一-human24",
    "SJ-ref2-1130-04",
    "SJ-ref2-1130-06",
    "SJ-ref2-1130-08",
    "SJ-ref2-1130-15",
    "SJ-ref2-1130-23",
    "SJ-ref2-1130-35",
    "SJ-ref2-1130-36",
    "SJ-ref2-1130-40",
    "SJ-ref2b-1130-02",
    "SJ-ref2b-1130-05",
    "SJ-ref2b-1130-20",
    "SJ-ref2b-1130-25",
    "SJ-ry-rebind-1120",
    "SJ-sheldon-1123",
    "SJ-v02-rebind-1124",
    "SJ-wiki-1130-21",
    "SJ-wiki-1130-22",
    "SJ-wiki-1130-24",
    "SJ-wiki-1130-25",
    "SJ-wiki-1130-28",
    "SJ-wiki-1130-31",
    "SJ-wiki-1130-38",
    "SJ-歲暫歸一-1125",
    "ZM-remig-1203-gap",
    "ZM-remig-330-01",
    "ZM-sheldon-8wyu8Vzu-1203",
    "ZM-sheldon-pages-20261202",
    "ZM-sheldon-pages-20261202b",
    "r74-v01",
    "r77-重绑",
    "r79-v01",
    "zm-human-bc22-20261203",
    "zm-human-gongguan-20261201",
})

#: 提交人前缀（模型或脚本写的）
MODEL_SUBMITTERS = ("claude-", "anon:SJ-", "model", "anon:sheldon")


def is_model_row(r: dict) -> bool:
    """这行 level=human 的 text_decision 是不是模型写的（按批次名单，再按提交人前缀）。"""
    if str(r.get("batch") or "") in MODEL_BATCHES:
        return True
    by = str(r.get("submitted_by") or "")
    return any(by == p or by.startswith(p) for p in MODEL_SUBMITTERS)


#: 书线逐格看图确认的批名（AI 级但有人对图逐格核过，总管 12-22）：异体／形近对也认；按批名认，不猜 level。
#: 新批要书线登记到这里（精确名或前缀＋"*"）。
SIGHT_CONFIRM_BATCHES = ("kx-men-xian-1222", "kx-vis53-1222", "kx-vis20-1222", "kx-packok*")


def is_sight_batch(batch: str | None) -> bool:
    b = batch or ""
    return any(b.startswith(x[:-1]) if x.endswith("*") else b == x for x in SIGHT_CONFIRM_BATCHES)
