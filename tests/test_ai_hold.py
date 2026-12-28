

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


def test_held_cell_release_whole_book_hold(monkeypatch):
    """整书停的批次闸认 AI单格放行.tsv：书＋册＋u＋字都对得上才放过；换字、换格、没给格信息都照停（GM2 12-27）。"""
    from guji_manager import ai_hold as H, land_stop as L
    monkeypatch.setattr(H, "hold_rules", lambda: [("ws1", "*", "整书停")])
    monkeypatch.setattr(H, "CELL_RELEASE", lambda ws, vol, u, ch: L.ai_cell_allowed(ws, vol, u, ch))
    monkeypatch.setattr(L, "cell_ai_rows", lambda: [{"ws": "ws1", "_vol": "6", "_u": 21029, "字": "大", "页状态戳": "s"}])
    assert H.held("ws1", "b1", "ai") == "整书停"                                   # 没给格信息＝同从前
    assert H.held("ws1", "b1", "ai", vol="06", u=21029, char="大") is None          # 册号 06／6 都认
    assert H.held("ws1", "b1", "ai", vol="6", u=21029, char="太") == "整书停"       # 字不对
    assert H.held("ws1", "b1", "ai", vol="7", u=21029, char="大") == "整书停"       # 册不对
    assert H.held("ws1", "b1", "ai", vol="6", u=21030, char="大") == "整书停"       # u 不对
    assert H.held("ws2", "b1", "ai", vol="6", u=21029, char="大") is None           # 别的书没有这条停


def test_is_reviewed_exact_name_first(monkeypatch):
    """登记「X~basis」只放 X~basis（老名 X 不跟着放）；老名 X 已登记时 X~basis 照旧算复核。"""
    from guji_manager import ai_hold as AH
    monkeypatch.setattr(AH, "reviewed_batches", lambda ws: {"B1~basis": "r", "B2": "r"})
    assert AH.is_reviewed("w", "B1~basis") is True
    assert AH.is_reviewed("w", "B1") is False
    assert AH.is_reviewed("w", "B2") is True
    assert AH.is_reviewed("w", "B2~basis") is True
    assert AH.is_reviewed("w", "B3~basis") is False
    assert AH.is_reviewed("w", None) is False
