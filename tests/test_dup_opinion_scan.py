from guji_manager.ops.dup_opinion_scan import find_pairs


def ev(cell, u, val="別", batch="H-web-vol06-2026-11-13", src="网站精校意见（006-r5）；意见来源 abc"):
    return {"cellKey": cell, "u": u, "value": val, "batch": batch, "extra": {"source": src}}


def test_pairs_found_and_filtered():
    rows = [ev("06:8:3:19", 1126, batch="H-web-vol06-2026-10-25-006-r5~q"), ev("06:10:3:19", 1457),
            ev("06:30:3:19", 9999),                       # 页差 22：不算
            ev("06:12:3:20", 1700),                       # 别的格
            ev("06:10:3:19", 1457, val="彖"),             # 别的值
            ev("06:10:3:19", 1457, batch="H-chat-x"),     # 不是 H-web 批
            ev("06:9:3:19", 1126, src="别的来源")]        # 别的来源
    got = find_pairs(rows)
    assert [(r[0], r[1], r[2], r[6], r[7]) for r in got] == [("06", 8, 10, 1126, 1457)]
