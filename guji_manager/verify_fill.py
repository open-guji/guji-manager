"""「先核再填」清单：这些格的 □ 换包时不自动填字，要先核再填（GM2 12-25，GM3／协调者定）。

清单放 ``guji_manager/data/verify_before_fill/<书 id>/*.tsv``，表头固定 ``VERIFY_COLS``：
  书、册、格号、u、规则、理由、出处。
  规则只有两种：
  * ``先核再填``：这格任何来源的包字（放行字、待审首选字）都不自动落，留 □、挂待审，核了图再填（例：汉书 07／13／29 由 bb6d1f0d41 改回 □ 的格）；
  * ``对位同才填``：新包字等于新包整理本对位字才落，不同的保 □ 挂待审（例：12-22 整批回退的 10 册，换后逐格和对位字比）。
只管「现行文本是 □（或没有）、这次换包要变成字」的格；现行已是真字的格不动（那条归「书文有字保书文」）。
按 u 认格（格号只作人看）。清单读不到不当空：由调用方决定（目录不存在＝这本书没有清单）。
"""
from __future__ import annotations

from pathlib import Path

VERIFY_COLS = ("书", "册", "格号", "u", "规则", "理由", "出处")
MODES = ("先核再填", "对位同才填")
BLANK = "□"
PLACEHOLDER = "〓"


def verify_dir(text_id: str) -> Path:
    return Path(__file__).resolve().parent / "data" / "verify_before_fill" / text_id


def read_verify_list(text_id: str, vol: int | str) -> dict[int, tuple[str, str]]:
    """{u: (规则, 理由)}；只取这一册（册号按数值比，01／1 同）。表头不对或规则不认抛 ValueError。目录不存在＝空。"""
    d = verify_dir(text_id)
    out: dict[int, tuple[str, str]] = {}
    if not d.is_dir():
        return out
    try:
        want = int(str(vol).lstrip("v").lstrip("ol") or 0)
    except ValueError:
        want = int("".join(ch for ch in str(vol) if ch.isdigit()) or 0)
    for p in sorted(d.glob("*.tsv")):
        lines = p.read_text(encoding="utf-8").splitlines()
        if not lines or tuple(lines[0].split("\t")) != VERIFY_COLS:
            raise ValueError(f"先核再填清单表头不对：{p}")
        for ln in lines[1:]:
            if not ln.strip():
                continue
            r = dict(zip(VERIFY_COLS, ln.split("\t")))
            if r["规则"] not in MODES:
                raise ValueError(f"先核再填清单规则不认「{r['规则']}」：{p}")
            try:
                if int(r["册"]) != want:
                    continue
                u = int(r["u"])
            except ValueError:
                continue
            old = out.get(u)
            if old is None or old[0] == "对位同才填":      # 同 u 两条，「先核再填」更严
                out[u] = (r["规则"], r["理由"])
    return out


def apply_verify_fill(new_char: dict, old_char: dict, entries: dict[int, tuple[str, str]],
                      ref_chars: dict[str, str] | None, protected: dict[str, str] | None = None,
                      detail: list | None = None) -> list[tuple[str, str, str, str]]:
    """就地改 new_char：清单里的格，现行是 □／无、这次要变字时，按规则留 □。人裁受保护的格不动。
    返回 [(格号, 现字, 拟落字, 落后字)]，detail 追加 {"格","u","规则","拟落字","对位字","理由"}。"""
    if not entries:
        return []
    cur = {int(x["u"]): x.get("c") for pg in old_char["pages"] for col in pg["columns"] for x in col["cells"] if x.get("u") is not None}
    refs = ref_chars or {}
    held: list[tuple[str, str, str, str]] = []
    for pg in new_char["pages"]:
        for col in pg["columns"]:
            for x in col["cells"]:
                u = x.get("u")
                if u is None or int(u) not in entries:
                    continue
                a, new = x["a"], x.get("c")
                if new in (None, BLANK, PLACEHOLDER) or x.get("fig") is not None or x.get("unk") is not None:
                    continue
                if cur.get(int(u)) not in (None, BLANK, PLACEHOLDER) or a in (protected or {}):
                    continue                     # 现行已是字、或有人裁：不归这里
                mode, why = entries[int(u)]
                if mode == "对位同才填" and refs.get(a) == new:
                    continue
                x["c"] = BLANK
                x.pop("lacuna", None)
                x.pop("guess_c", None)
                held.append((a, cur.get(int(u)) or BLANK, new, BLANK))
                if detail is not None:
                    detail.append({"格": a, "u": int(u), "规则": mode, "拟落字": new, "对位字": refs.get(a, ""), "理由": why})
    return held
