"""推账闸：本次推库里新增的 ``src=advance`` 账行，必须带 ``label`` 且等于该册现行 main 包（GM2 12-24，脉经 5 册）。

起因：本机重算（pipeline 收尾自动 advance）或手跑 ``guji uid advance`` 入的账，是非 main 包的切分；之后一次 ``db push``／``db sync``
把它推上中心库，账就先于书文和主包前进了（脉经 5 册 33、38、46、47、53、57 页，书文还是旧切，按 u 落票会错格）。
账只跟 main 包走：main 包入账走标 main 钩子／``uid sync``（src=promote，不拦）；人手续账请在包已标 main 后跑
``guji uid advance <册> --products <main 包根> --label <main 标签>``，行里才带标签。

只看本次**新增**的 advance 行（旧行不追）；promote、首次建账（init）、compact、rehome、rebind、revive 等别的 src 不拦；
读不到 main 指针不拦、只提示。放行：``GUJI_UID_PUSH_UNMAIN_OK=<册>:<页,页>[;<册>:*]`` ＋ ``GUJI_UID_PUSH_UNMAIN_WHY=<理由>``，
只放点名页（``*`` 为整册），记 ``~/.guji/uid_push_unmain_waive.log``。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path


class UidPushUnmainRefused(RuntimeError):
    pass


def _waiver() -> dict[str, set]:
    """{册: 点名页集 | {"*"}}；没写理由不放行。"""
    v = (os.environ.get("GUJI_UID_PUSH_UNMAIN_OK") or "").strip()
    if not v:
        return {}
    if not (os.environ.get("GUJI_UID_PUSH_UNMAIN_WHY") or "").strip():
        print("ⓘ GUJI_UID_PUSH_UNMAIN_OK 要同时设 GUJI_UID_PUSH_UNMAIN_WHY=<理由>，没设，不放行", file=sys.stderr)
        return {}
    out: dict[str, set] = {}
    for part in v.split(";"):
        b, _, ps = part.strip().partition(":")
        if not b:
            continue
        s = out.setdefault(b, set())
        for x in ps.replace("，", ",").split(","):
            x = x.strip()
            if x == "*":
                s.add("*")
            elif x.isdigit():
                s.add(int(x))
    return out


def _is_advance(src) -> bool:
    return isinstance(src, str) and (src == "advance" or src.startswith("advance+"))


def check_push(ws: str, ledger_rows: list, new_keys: set, *, main_of=None) -> list[dict]:
    """``ledger_rows``：本次扫描里的 uid_ledger Row；``new_keys``：这次要插入的行主键。返回要拦的行 [{book, page, label, main, why}]。
    ``main_of(book) -> str|None`` 查 main 标签（测试注入；缺省 ``datastore.packs.main_label(book, ws=ws)``）。"""
    adds = []
    for r in ledger_rows:
        if r.key not in new_keys:
            continue
        try:
            d = json.loads(r.raw)
        except ValueError:
            continue
        if isinstance(d, dict) and _is_advance(d.get("src")) and int(d.get("page") or 0) > 0:
            adds.append(d)
    if not adds:
        return []
    if main_of is None:
        import importlib      # 晚绑定：packs 在 importer 的 import 环里，静态 import 会拉大老环（test_import_cycles）

        def main_of(book, _ws=ws):
            return importlib.import_module("guji_manager.datastore.packs").main_label(book, ws=_ws)
    wv = _waiver()
    mains: dict[str, str | None] = {}
    bad = []
    for d in adds:
        book = str(d.get("book"))
        pg = int(d["page"])
        if book not in mains:
            try:
                mains[book] = main_of(book)
            except (Exception, SystemExit):  # noqa: BLE001  读不到 main 指针：不拦（闸不因库抖动误伤），只提示
                mains[book] = None
                print(f"ⓘ 推账闸：读不到 {ws}/{book} 的 main 指针，这册新增 advance 行没核", file=sys.stderr)
                continue
        main = mains[book]
        lab = d.get("label")
        if not main or lab == main:
            continue          # 没有 main 包：无从核，不拦；带的就是 main 标签：过
        if not lab:
            why = "行里没记入账用的包标签（本机 pipeline 收尾自动入账或手跑 advance 没带 --label）"
        else:
            why = f"入账的包 {lab} 不是现行 main 包 {main}"
        w = wv.get(book, set())
        if "*" in w or pg in w:
            _log_waive(book, pg, lab)
            continue
        bad.append({"ws": ws, "book": book, "page": pg, "label": lab, "main": main, "why": why})
    return bad


def _log_waive(book, page, label) -> None:
    line = json.dumps({"ts": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "book": book, "page": page,
                       "label": label, "why": os.environ.get("GUJI_UID_PUSH_UNMAIN_WHY", "")}, ensure_ascii=False)
    print(f"ⓘ 推账闸放行 {book} 第 {page} 页（理由：{os.environ.get('GUJI_UID_PUSH_UNMAIN_WHY')}）", file=sys.stderr)
    try:
        p = Path(os.path.expanduser("~/.guji/uid_push_unmain_waive.log"))
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def message(bad: list[dict]) -> str:
    pages: dict[str, list[int]] = {}
    for b in bad:
        pages.setdefault(f"{b['ws']}/{b['book']}", []).append(b["page"])
    shown = "；".join(f"{k} 第 {sorted(set(v))[:12]} 页" for k, v in list(pages.items())[:6])
    return (f"这次推库新增 {len(bad)} 行字格身份账（src=advance）不是 main 包入的（{bad[0]['why']}），拒推：{shown}。"
            "账只跟 main 包走：包标 main 后，用 guji uid advance <册> --products <main 包根> --label <main 标签> 续账再推；"
            "本机试算请设 GUJI_NO_UID_ADVANCE=1。核过确要推，设 GUJI_UID_PUSH_UNMAIN_OK=<册>:<页,页> 和 GUJI_UID_PUSH_UNMAIN_WHY=<理由>（只放点名页，记日志）。")
