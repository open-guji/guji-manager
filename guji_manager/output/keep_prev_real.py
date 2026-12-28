"""导出最后一道：书文现字是真字、新结果却是 □／图的格，留书文字（GM2 12-28，总管令；史記 38 册 113:6:8 u26833、51:3:21a u11161、49:1:8 u10523）。

起因：figure_cells 只管排除名单里的图片格／认不出行；包里 char_decide 自己出的 □（不在名单里，如 49:1:8）和日志说「字留着」却仍导成 □／图的格，
没有任何东西拿书文现字护住。这里在 from_pages_json 之后统一核一遍（按 u 找书文现格，没有 u 才按格号），与换包「有字变空」同一个「真字」判断
（``real_char.is_real_char``）。例外只有 ``allowed_us``＝允许变空表（``--waive swap_blank_ok="u=依据;…"``，台账 ai-team domain/GM/GM3/换包允许变空表/）点名的 u；
用户判非字的票本身不够（票可能挂错格、格子可能切坏）。用户写了部件描述的格书文若后来又被用户改过以书文为准，这里一律留书文字，由书线看图。首发册没有书文现字，不受影响。"""
from __future__ import annotations

from ..real_char import is_real_char


def _cells(doc: dict):
    for pg in (doc or {}).get("pages") or []:
        for col in pg.get("columns") or []:
            for c in col.get("cells") or []:
                yield pg, col, c


def keep_prev_real(char_doc: dict, prev_char: dict | None, allowed_cells=frozenset(), allowed_us=frozenset(), fig_doc: dict | None = None, mismatch_out: list | None = None, no_u_out: list | None = None) -> list[dict]:
    """就地改 ``char_doc``；返回 [{a, u, old, new}]（new 是改前的新结果：'□'、'□[图]' 等）。"""
    if not prev_char:
        return []
    by_u, by_a, a_of_u, unk_of_u = {}, {}, {}, {}
    for _, _, c in _cells(prev_char):
        ch = c.get("c")
        if is_real_char(ch) and c.get("fig") is None:        # 书文里「真字＋unk 标记」的格（如史記 02 197:6:5b u49392 𨸔）也是现字，不能漏掉
            if c.get("u") is not None:
                by_u[int(c["u"])] = ch
                unk_of_u[int(c["u"])] = c.get("unk")
                a_of_u[int(c["u"])] = c.get("a")
            by_a[c.get("a")] = ch
    out: list[dict] = []
    for _, _, c in _cells(char_doc):
        u = c.get("u")
        if c.get("a") in allowed_cells or (u is not None and int(u) in allowed_us):
            continue
        if u is not None and not by_u:      # 书文整册没有 u、包里格有 u：不回写，列单并提示先补 u（GM3 12-28）
            old = by_a.get(c.get("a"))
            if old is not None and not is_real_char(c.get("c")) or (old is not None and (c.get("fig") is not None or c.get("unk") is not None)):
                if no_u_out is not None:
                    no_u_out.append({"a": c.get("a"), "u": u, "old": old})
            continue
        old = by_u.get(int(u)) if u is not None else by_a.get(c.get("a"))
        if old is None:
            continue
        new = c.get("c")
        isfig = c.get("fig") is not None
        if is_real_char(new) and not isfig:
            if c.get("unk") is not None:              # 新结果是真字＋unk：char schema 规定带 unk 的格 c 是 □，两者并存是旧数据的矛盾——只留真字、去 unk，记一行，不静默、不变 □
                out.append({"a": c.get("a"), "u": u, "old": old, "new": str(new), "unk_dropped": str(c.pop("unk"))})
            continue
        if u is not None and a_of_u.get(int(u)) != c.get("a"):       # 书文里这个 u 的格号与包里不一致（切位改过）：不写、列出、停下，不按格号硬套（GM4 12-28）
            if mismatch_out is not None:
                mismatch_out.append({"a": c.get("a"), "u": u, "prev_a": a_of_u.get(int(u)), "old": old})
            continue
        _unk_old = c.get("unk")
        if _unk_old is None and u is not None:
            _unk_old = unk_of_u.get(int(u))
        out.append({"a": c.get("a"), "u": u, "old": old, "unk_dropped": (str(_unk_old) if _unk_old is not None else None), "new": ("□[图]" if c.get("fig") is not None else "□[认不出]" if c.get("unk") is not None else str(new or "□"))})
        fid = c.pop("fig", None)
        c.pop("unk", None)
        c["c"] = old
        for k in ("lacuna", "guess", "guess_c", "zi"):
            c.pop(k, None)
        if fid and fig_doc is not None:
            fig_doc["figures"] = [f for f in fig_doc.get("figures") or [] if f.get("id") != fid]
    return out


_IDS = set(chr(c) for c in range(0x2FF0, 0x2FFC))
_STRUCT = ("左", "右", "上", "下", "旁", "部", "从", "從", "偏", "半", "外", "内", "內", "框")


def is_structural_desc(text: str) -> bool:
    """「有部件描述」的判据（GM4 12-28 C）：含 IDS 描述符或结构词；「待识」「缺字」一类批注不算。是否本人写、是否该格最新一条
    由读名单一侧（figures.described）保证，这里只滤掉不像部件描述的备注，免得单列清单里一堆假的。"""
    t = str(text or "")
    return any(ch in _IDS for ch in t) or any(w in t for w in _STRUCT)


def blank_ok_us(book, vol: str, reason: str) -> set[int]:
    """允许变空表读法的唯一一份在 ``guji_manager.blank_ok.allowed``；这里只取 u 集合。"""
    from ..blank_ok import allowed
    return set(allowed(book, vol, reason))


def keep_real_step(book, chapter, new, prev_char, figure_alts, desc, skipped, out):
    """导出里「护书文真字」整步（GM2 12-28）：返回 (往返核对用未加护字的 char 或 None, 失败项数)。拆成函数是为了能直接测。"""
    import copy as _copy
    bad = 0
    _desc, _skipped = desc, skipped
    _kp = _kept_pre = None
    if prev_char:
        from .. import waive as _wv
        try:                       # 工作区 id（.central.json 的 ws 或 workspace.yaml 的 id），不是 GUJI_WORKSPACE 的目录名；读不出就只认书 id，不默认放行
            from ..datastore.packs import _ws_name
            _wsid = _ws_name()
        except BaseException:  # noqa: BLE001
            _wsid = ""
        _ok_us = blank_ok_us({book, _wsid} - {""}, chapter, _wv.reason("swap_blank_ok"))
        _ok_cells = set()          # 用户判非字的票本身不够：没进表的一律留书文字，列单交书线看图
        _char = new[f"{chapter}.char.json"]
        _rt_copy = _copy.deepcopy(_char)
        _mm: list = []
        _nu: list = []
        _kp = keep_prev_real(_char, prev_char, _ok_cells, _ok_us, new.get(f"{chapter}.fig.json"), mismatch_out=_mm, no_u_out=_nu)
        if _nu:
            print(f"   ✗ 书文整册没有 u、包里格有 u：{len(_nu)} 格要回写书文字但无法按 u 对格，不回写，请先补 u：" + "、".join(f"{x['a']}{x['old']}" for x in _nu[:12]))
            bad += 1
        _dtxt = {k.split(":", 1)[1]: str(figure_alts.get(k, "")) for k in _desc}
        if _kp or _mm or _nu:      # 写进报告文件（含用户有部件描述、被留书文字的格），不只打印
            import os as _os
            _os.makedirs(out, exist_ok=True)
            _rows = ["类别\t书\t章\t格号\tu\t书文字\t新结果\t用户描述\t备注"]
            _rows += [f"留书文字\t{book}\t{chapter}\t{x['a']}\t{x['u']}\t{x['old']}\t{x['new']}\t{_dtxt.get(x['a'], '')}\t{('去掉unk：原带无法识别标记，原 unk=「' + x['unk_dropped'] + '」，只留真字（存疑，请核待审卡）') if x.get('unk_dropped') is not None else ''}" for x in _kp]
            _rows += [f"u与格号不一致\t{book}\t{chapter}\t{x['a']}\t{x['u']}\t{x['old']}\tprev_a={x['prev_a']}\t{_dtxt.get(x['a'], '')}\t" for x in _mm]
            _rows += [f"书文无u未回写\t{book}\t{chapter}\t{x['a']}\t{x['u']}\t{x['old']}\t\t{_dtxt.get(x['a'], '')}\t" for x in _nu]
            with open(_os.path.join(out, f"{chapter}.keep_real.tsv"), "w", encoding="utf-8") as _f:
                _f.write("\n".join(_rows) + "\n")
            print(f"   留字报告：{out}/{chapter}.keep_real.tsv")
            _desck = [x for x in _kp if _dtxt.get(x['a'])]
            if _desck:
                print(f"   ⚠ 其中用户有部件描述、暂留书文字的 {len(_desck)} 格（见报告文件，交书线看图）")
        if _mm:
            print(f"   ✗ 书文里的 u 与包里格号不一致 {len(_mm)} 格（切位可能改过），没写、不按格号硬套，请书线核：" + "、".join(f"u{x['u']} 包{x['a']}≠书文{x['prev_a']}（{x['old']}）" for x in _mm[:12]))
            bad += 1
        if _kp:
            _kept_pre = _rt_copy
            print(f"   ⚠ 新结果把书文现字（真字）导成 □／图的 {len(_kp)} 格，已留书文字（只有进了允许变空表（--waive swap_blank_ok）的格才可变空；其余请书线看图）："
                  + "、".join(f"{x['a']}{x['old']}←{x['new']}" for x in _kp[:12]) + ("…" if len(_kp) > 12 else ""))
        if _skipped:       # 回读核实：日志说「字留着」的格，最终 char 里真是真字
            from ..real_char import is_real_char as _irc
            _fin = {c.get("a"): c for _, _, c in _cells(_char)}
            _prev_by_a = {c.get("a"): c for _, _, c in _cells(prev_char)}
            _prev_by_u = {int(c["u"]): c for _, _, c in _cells(prev_char) if c.get("u") is not None}

            def _prev_cell(k):          # 按 u 找书文现格（切位变过、旧格号上恰好是 □ 也不会错），没有 u 才按格号；书文里找不到返回 None
                a_ = k.split(":", 1)[1]
                fu = (_fin.get(a_) or {}).get("u")
                return _prev_by_u.get(int(fu)) if fu is not None else _prev_by_a.get(a_)
            _need = [k for k in _skipped      # 只核书文现字是真字的格；书文本来就是 □／非真字的（用户判认不出、书文 □）不进「要留住」名单；书文里找不到的格仍核，读不到不放过
                     if not (_prev_cell(k) is not None and not _irc(_prev_cell(k).get("c")))]
            _lost = [k for k in _need if (_fin.get(k.split(":", 1)[1]) is not None
                         and (not _irc(_fin[k.split(":", 1)[1]].get("c")) or _fin[k.split(":", 1)[1]].get("fig") is not None))]
            print(f"   回读核实：排除名单放开的 {len(_skipped)} 格，其中书文现字是真字的 {len(_need)} 格，{len(_need) - len(_lost)} 格最终是真字（另 {len(_skipped) - len(_need)} 格书文本来就是 □，不用留）" + (f"；⚠ {len(_lost)} 格没留住：{_lost[:10]}" if _lost else ""))
            bad += bool(_lost)
            for _k in _lost[:5]:      # 没留住的格把书文现格和导出格原样打出来，查「为什么没被护字步骤盯上」（史記 02 u49392 𨸔，12-28）
                _a = _k.split(":", 1)[1]
                _pv = next((c for _, _, c in _cells(prev_char) if c.get("a") == _a), None)
                print(f"     诊断 {_k}：书文现格={_pv}；导出格={_fin.get(_a)}；整册书文有 u 的格 {sum(1 for _, _, c in _cells(prev_char) if c.get('u') is not None)}")
    return _kept_pre, bad
