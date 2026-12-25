"""拼接包（旧 ★main ＋ 候选包重认的几页）标 main 的检查（GM2 12-25，CV0／协调者定）。

只收窄判定范围，不放宽任何一道闸。拼接包由 ``pack splice`` 产出，包里带 ``_splice.json``（谁是底包、谁是候选、哪几页、各自的 cv），
存包时进 manifest 的 ``splice``。标 main 时 ``datastore.packs.promote`` 对带 ``splice`` 的包调 ``check``，不通过就拒（``--why`` 也不放）：

1. 两边的 cv 都得是打过 tag 的正式版（不收 dev 版）；manifest 记每页用哪版 cv（页单页＝候选 cv，其余页＝底包 cv）；
2. 底包必须就是现在的 ★main——★main 已换过就拒，要重拼（``base_is_main``）；
3. 页单外的页与现 ★main **逐字节相同**（各步页文件：格号、框、字、定字通道一处不差；现场取包重算，不只信记录里的话）（``outside_identical``）；
4. 页单内的页：账里挂着人裁（level=human）的 u，拼完仍须是现行格；少一条就拒（``human_carried``）；
5. 页单外存量人裁未体现的数目照实打印（不因拼接新增、也不在这里拦；史記 05 的 18 页另挂清单）。
"""
from __future__ import annotations

import re
from pathlib import Path

_TAG = re.compile(r"^cv(\d+\.\d+\.\d+)(?:-|$)")


def cv_of_label(label: str | None) -> str | None:
    """包标签开头的正式 cv 版本（``cv0.12.33-…`` → ``0.12.33``）；带 dev／rc 之类（``cv0.12.33.dev21…``）不算正式，返回 None。"""
    m = _TAG.match(label or "")
    return m.group(1) if m else None


def check_record(rec: dict | None, main_label: str | None) -> list[str]:
    """记录本身的检查：有记录、两边 cv 都是正式 tag、底包就是现 ★main。"""
    if not rec or rec.get("kind") != "splice":
        return ["包里没有 splice 记录（_splice.json）：拼接包必须由 guji products pack splice 产出"]
    out = []
    for who, key in (("底包", "base_label"), ("候选包", "cand_label")):
        if cv_of_label(rec.get(key)) is None:
            out.append(f"{who} {rec.get(key)!r} 不是打过 tag 的正式 cv 出的（dev／rc 版不收）：官衔页等切分修复先发 cv PATCH，再拼")
    if not rec.get("pages"):
        out.append("splice 记录没有页单")
    if main_label is None or rec.get("base_label") != main_label:
        out.append(f"底包 {rec.get('base_label')!r} 不是现在的 ★main（{main_label!r}）：★main 已换过，要重拼")
    return out


def outside_identical(pack_dir: Path, main_dir: Path, pages: list[int]) -> list[str]:
    """页单外的页与 ★main 逐字节比：返回有差别的「步/页文件」清单（空＝全同）。包里多出或缺的页文件也算差别。"""
    keys = {f"p{int(p):04d}" for p in pages}
    bad: list[str] = []

    def pages_of(root: Path) -> dict[str, bytes]:
        out = {}
        for d in sorted(x for x in root.iterdir() if x.is_dir()):
            for f in d.glob("p*.*"):
                if f.stem not in keys and f.is_file():
                    out[f"{d.name}/{f.name}"] = f.read_bytes()
        return out

    a, b = pages_of(Path(pack_dir)), pages_of(Path(main_dir))
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            bad.append(k)
    return bad


def human_carried(human_u_on_pages: set[int], current_u: set[int]) -> list[int]:
    """页单页上有人裁的 u，不在现行账里的（拼完没承接）。"""
    return sorted(u for u in human_u_on_pages if u not in current_u)


def check(rec: dict | None, main_label: str | None, pack_dir: Path | None, main_dir: Path | None,
          human_u_on_pages: set[int] | None, current_u: set[int] | None) -> list[str]:
    """汇总。pack_dir／main_dir／人裁数据拿不到就记问题（不当通过）。"""
    out = check_record(rec, main_label)
    pages = (rec or {}).get("pages") or []
    if pack_dir is None or main_dir is None:
        out.append("取不到包或现 ★main，没法逐字节核对页单外的页")
    else:
        bad = outside_identical(pack_dir, main_dir, pages)
        if bad:
            out.append(f"页单外有 {len(bad)} 个页文件与现 ★main 不同（{', '.join(bad[:6])}）：拼接包只许改页单里的页")
    if human_u_on_pages is None or current_u is None:
        out.append("没读到页单页上的人裁或账现行格，没核人裁承接（不当通过）")
    else:
        miss = human_carried(human_u_on_pages, current_u)
        if miss:
            out.append(f"页单页上 {len(miss)} 条人裁的 u 拼完不在账里现行（u{', u'.join(str(x) for x in miss[:8])}）：先 uid advance 承接旧格，少一条就拒")
    return out
