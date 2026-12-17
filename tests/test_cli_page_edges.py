# -*- coding: utf-8 -*-
"""guji start page-edges：合成两页，一页对、一页首列被整理本多出 2 字（折口）。"""
import json

from guji_manager import cli_page_edges as pe


def _page(root, vol, page, cols):
    d = root / vol / "seed_admit"
    d.mkdir(parents=True, exist_ok=True)
    cs = [{"chars": [{"char": ch, "slot": i + 1, "sub": None} for i, ch in enumerate(c)]} for c in cols]
    (d / f"p{page:04d}.json").write_text(json.dumps({"seed_admit": {"columns": cs}}), encoding="utf-8")


def test_scan_fold(tmp_path):
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    c = "閏餘成歲律呂調陽雲騰致雨"
    (data / "g.txt").write_text(f"#@ H1\n{a}\n{b}\n{c}\n#@ H2\n甲乙{a}\n{b}\n{c}\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1"}) + "\n" +
                                          json.dumps({"book": "001", "page": 2, "head": "H2"}) + "\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, [a, b, c])
    _page(prod, "001", 2, [a, b, c])
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert [(r[1], r[5].split(":")[0]) for r in rows] == [(2, "折口候选")]
    assert stat["001"]["scanned"] == 2


def test_short_first_column_not_skipped(tmp_path):
    """撰者名短列（2 字）是真正的第一列：整理本头「尹暢暢…」不应被判首列多字。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    b = "暢開元朝進士辰宿列張寒來暑往"
    c = "閏餘成歲律呂調陽雲騰致雨露結"
    (data / "g.txt").write_text(f"#@ H1\n尹暢\n{b}\n{c}\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1"}) + "\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, ["尹暢", b, c])
    rows, _ = pe.scan(str(prod), str(data), str(books))
    assert rows == []


def test_volume_number_zero_padding_mismatch(tmp_path):
    """页钉 book 写 "1"、产物册目录叫 "001"（汉书是 01／钉里 01，别的书补零不同）也要对上。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    (data / "g.txt").write_text(f"#@ H1 x h0\n{a}\n{b}\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "1", "page": 1, "head": "H1 x h0"}) + "\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, [a, b])
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert stat["001"]["scanned"] == 1 and rows == []


def test_short_last_line_not_fold(tmp_path):
    """末列恰是整理本末整行（短列「十家」）：不报折口。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    (data / "g.txt").write_text(f"#@ H1\n{a}\n{b}\n十家\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1"}) + "\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, [a, b, "十家"])
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert rows == [] and stat["001"]["scanned"] == 1


def test_table_cols_skipped(tmp_path):
    """册 yaml page_kinds.table_cols 点名的末列（不切、没字）：整页不比，不报「整理本末行多出」（史記 11 p166）。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    (data / "g.txt").write_text(f"#@ H1\n{a}\n{b}\n高帝\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1"}) + "\n", encoding="utf-8")
    (books / "001.yaml").write_text('references:\n  - file: g.txt\npage_kinds:\n  table_cols:\n    1: ["3-3"]\n', encoding="utf-8")
    d = prod / "001" / "seed_admit"
    d.mkdir(parents=True)
    cs = [{"col": i + 1, "chars": [{"char": ch, "slot": j + 1, "sub": None} for j, ch in enumerate(c)]} for i, c in enumerate([a, b, ""])]
    (d / "p0001.json").write_text(json.dumps({"seed_admit": {"columns": cs}}), encoding="utf-8")
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert rows == [] and stat["001"]["scanned"] == 0 and stat["001"]["skipped"] == 1
    # 对照：没点名时，末列没字 → 比的是 b 列与整理本末「高帝」，会报
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    rows, _ = pe.scan(str(prod), str(data), str(books))
    assert len(rows) == 1


def _note_page(root, vol, page, cols):
    """cols：每列 [(字, sub)]，sub 为 None／'a'／'b'；双行小注 slot 相同、a 右 b 左。"""
    d = root / vol / "seed_admit"
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for c in cols:
        chars, slot = [], 0
        for ch, sub in c:
            if sub != 'b':
                slot += 1
            chars.append({"char": ch, "slot": slot, "sub": sub})
        out.append({"chars": chars})
    (d / f"p{page:04d}.json").write_text(json.dumps({"seed_admit": {"columns": out}}), encoding="utf-8")


def test_note_columns_compared(tmp_path):
    """首列是双行小注：a 行在前、b 行在后读，与整理本 `<a|b>` 对上，不再整页跳过；整理本头多 2 字照样报折口。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    mid = "辰宿列張寒來暑往秋收冬藏"
    (data / "g.txt").write_text(f"#@ H1\n<甲乙丙丁|戊己庚辛>\n{mid}\n#@ H2\n壬癸<甲乙丙丁|戊己庚辛>\n{mid}\n", encoding="utf-8")
    (data / "page_pins.jsonl").write_text("".join(json.dumps({"book": "001", "page": p, "head": h}) + "\n" for p, h in ((1, "H1"), (2, "H2"))), encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    note = [("甲", "a"), ("戊", "b"), ("乙", "a"), ("己", "b"), ("丙", "a"), ("庚", "b"), ("丁", "a"), ("辛", "b")]
    for p in (1, 2):
        _note_page(prod, "001", p, [note, [(c, None) for c in mid]])
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert stat["001"]["scanned"] == 2 and stat["001"]["note_cols"] == 2
    assert [(r[1], r[5].split(":")[0]) for r in rows] == [(2, "折口候选")]


def test_coverage():
    assert pe.coverage(dict(scanned=9, no_product=0, skipped=1)) == 0.9
    assert pe.coverage(dict(scanned=3, no_product=0, skipped=7)) < pe.COVERAGE_MIN
    assert pe.coverage(dict(scanned=0, no_product=0, skipped=0)) == 0.0


def test_row_offset_pin_shifts_reference_leaf(tmp_path):
    """钉位 row_offset=1：页上三列＝整理本 H1 第 2、3 行＋H2 第 1 行；不带偏移报错位，带了无候选。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    c = "閏餘成歲律呂調陽雲騰致雨"
    d = "露結為霜金生麗水玉出崑岡"
    (data / "g.txt").write_text(f"#@ H1\n{a}\n{b}\n{c}\n#@ H2\n{d}\n{a}\n{b}\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, [b, c, d])
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1"}) + "\n", encoding="utf-8")
    rows, _ = pe.scan(str(prod), str(data), str(books))
    assert rows and rows[0][1] == 1                    # 不带偏移：差一整行，报候选（含「偏1行」）
    (data / "page_pins.jsonl").write_text(json.dumps({"book": "001", "page": 1, "head": "H1", "row_offset": 1}) + "\n",
                                          encoding="utf-8")
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert rows == [] and stat["001"]["scanned"] == 1


def test_row_offset_counts_empty_leading_column(tmp_path):
    """页首有空列（汉书23 p6）：偏N行是首个有字列的行号，要填 row_offset＝N−首个有字列的列序；填对后无候选。"""
    prod, data, books = tmp_path / "prod", tmp_path / "corpus", tmp_path / "books"
    data.mkdir(); books.mkdir()
    a = "天地玄黃宇宙洪荒日月盈昃"
    b = "辰宿列張寒來暑往秋收冬藏"
    c = "閏餘成歲律呂調陽雲騰致雨"
    d = "露結為霜金生麗水玉出崑岡"
    (data / "g.txt").write_text(f"#@ H1\n{a}\n{b}\n{c}\n{d}\n", encoding="utf-8")
    (books / "001.yaml").write_text("references:\n  - file: g.txt\n", encoding="utf-8")
    _page(prod, "001", 1, ["", c, d])                       # 首列空；第 2 列＝整理本第 3 行（偏 2 行），row_offset 应为 1
    pin = {"book": "001", "page": 1, "head": "H1"}
    (data / "page_pins.jsonl").write_text(json.dumps(pin) + "\n", encoding="utf-8")
    rows, _ = pe.scan(str(prod), str(data), str(books))
    assert [r[1] for r in rows] == [1]
    (data / "page_pins.jsonl").write_text(json.dumps({**pin, "row_offset": 1}) + "\n", encoding="utf-8")
    rows, stat = pe.scan(str(prod), str(data), str(books))
    assert rows == [] and stat["001"]["scanned"] == 1
