

def test_held_sees_basis_and_u_copies(monkeypatch):
    from guji_manager import ai_hold as H
    monkeypatch.setattr(H, "hold_rules", lambda: [("ws1", "R-x-1", "来源不明"), ("ws1", "R-y-*", "通配")])
    for b in ("R-x-1", "R-x-1~basis", "R-x-1~u", "R-y-9~u", "R-y-9~basis"):
        assert H.held("ws1", b, "ai"), b
    assert not H.held("ws1", "R-z-1~u", "ai")
    assert not H.held("ws1", "R-x-1~u", "human")


def test_column_ref_shifts_detects_whole_column_offset():
    from guji_manager.ai_hold import column_ref_shifts
    mach = list("天地玄黃宇宙洪荒日月")
    aligned = {i + 1: (mach[i], mach[i]) for i in range(10)}
    assert column_ref_shifts(aligned) == 0
    # 整理本整体往后错一格：第 i 格的整理本字是第 i+1 格的机器字
    shifted = {i + 1: (mach[i + 1] if i + 1 < 10 else None, mach[i]) for i in range(10)}
    assert column_ref_shifts(shifted) == -1      # 符号：机器第 i 格对上整理本第 i+s 格，这里 s=-1
    back = {i + 1: (mach[i - 1] if i else None, mach[i]) for i in range(10)}
    assert column_ref_shifts(back) == 1
    # 偶有几格不同（异体、残字）不算错开；列太短不判
    noisy = {i + 1: (mach[i] if i % 4 else "X", mach[i]) for i in range(10)}
    assert column_ref_shifts(noisy) == 0
    assert column_ref_shifts({i + 1: (mach[i + 1], mach[i]) for i in range(4)}) == 0
    # 叠字列（全相同）不算
    assert column_ref_shifts({i + 1: ("一", "一") for i in range(10)}) == 0
