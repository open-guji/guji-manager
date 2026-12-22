"""浏览器里点一遍（需要 playwright；没装就跳过）：点即存、读回、未确认项不当全对、翻页才算确认。"""
import json

import pytest

pw = pytest.importorskip("playwright.sync_api")

from guji_manager.review_pages import build as B  # noqa: E402

MOCK = """
window.__db = window.__db || {};
window.claude = {use: async () => ({
  doc: p => ({set: async d => { window.__db[p] = JSON.parse(JSON.stringify(d)); }, delete: async () => { delete window.__db[p]; }}),
  collection: c => ({get: async () => ({docs: Object.entries(window.__db).filter(([k]) => k.startsWith(c + '/')).map(([k, v]) => ({id: k.slice(c.length + 1), data: () => v}))})}),
})};
"""


@pytest.fixture(scope="module")
def browser():
    import glob
    import os
    with pw.sync_playwright() as p:
        b = None
        for path in [None, os.environ.get("CHROMIUM_PATH"), *glob.glob("/opt/pw-browsers/chromium-*/chrome-linux64/chrome")]:
            try:
                b = p.chromium.launch(**({"executable_path": path, "args": ["--no-sandbox"]} if path else {}))
                break
            except Exception:
                continue
        if b is None:
            pytest.skip("没有可用的 chromium")
        yield b
        b.close()


def _open(browser, html, db=None):
    page = browser.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.add_init_script(MOCK + (f"window.__db = {json.dumps(db)};" if db else ""))
    page.goto(f"file://{html}")
    page.wait_for_timeout(300)
    return page, errs


def _gold(tmp_path, mode=None):
    items = [dict(id=f"v:{i}:1:1", pre="百", left="白石", right="山房", cands={"百": ["整理本"], "白": ["机器"]},
                  ref_char="百", kind="Z01" if i < 3 else "N01") for i in range(4)]
    out = tmp_path / "g.html"
    B.build("gold_sample", items, "b1", out, per_page=2, mode=mode)
    return str(out)


def test_gold_click_saves_and_restores(browser, tmp_path):
    html = _gold(tmp_path)
    page, errs = _open(browser, html)
    page.click(".cand[data-k='白']")
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    docs = [v for k, v in db.items() if "/i_" in k]
    assert len(docs) == 1 and docs[0]["pick"] == "白" and docs[0]["how"] == "click" and docs[0]["verdict"] == "char"
    assert docs[0]["tpl_version"] == "1.3.1" and docs[0]["page_type"] == "gold_sample"
    assert "【百】" in page.inner_text(".ctx")                      # 整理本字进上下文
    # 清掉本机暂存，只靠后台读回
    page2, errs2 = _open(browser, html, db=db)
    assert "已确认 1/4" in page2.inner_text("#stat")
    assert page2.locator(".cand.sel[data-k='白']").count() == 1
    assert not errs and not errs2


def test_gold_page_ok_only_on_next_and_specials(browser, tmp_path):
    page, errs = _open(browser, _gold(tmp_path))
    assert "已确认 0/4" in page.inner_text("#stat")                 # 没动、没翻页：未确认
    page.click(".cand.sp[data-k='__none__']")
    page.click("#next")
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    items = {v["id"]: v for k, v in db.items() if "/i_" in k}
    assert items["v:0:1:1"]["pick"] == "__none__" and items["v:0:1:1"]["how"] == "click"
    assert items["v:1:1:1"]["how"] == "page_ok" and items["v:1:1:1"]["pick"] == "百"
    assert "v:2:1:1" not in items                                    # 下一页没翻到
    assert any(v.get("kind") == "secs" for v in db.values())
    page.click("#export")
    out = json.loads(page.input_value("#out"))
    assert out["unconfirmed"] == ["v:2:1:1", "v:3:1:1"]
    assert not errs


def test_gold_filter_and_check_mode(browser, tmp_path):
    page, errs = _open(browser, _gold(tmp_path))
    page.select_option("select", "N01")
    assert page.locator(".card").count() == 1
    page2, errs2 = _open(browser, _gold(tmp_path, mode="check"))
    page2.click(".cand.sp[data-k='wrong']")
    page2.fill("input[placeholder='正确的字']", "白")
    page2.click("#next")
    page2.wait_for_timeout(1500)
    db = page2.evaluate("window.__db")
    d = [v for k, v in db.items() if "/i_" in k and v["id"] == "v:0:1:1"][0]
    assert d["pick"] == "白" and d["how"] == "click"
    assert not errs and not errs2


def test_char_grid_click_saves(browser, tmp_path):
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    out = tmp_path / "c.html"
    B.build("char_grid", [dict(id=f"1:{i}:1:1", pre="以", cov=0.9, img=str(img)) for i in range(3)], "b1", out)
    page, errs = _open(browser, str(out))
    page.click(".tile")
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    d = [v for k, v in db.items() if "/i_" in k]
    assert len(d) == 1 and d[0]["bad"] is True and d[0]["pick"] == ""
    assert not errs


def test_other_pages_click_save_no_errors(browser, tmp_path):
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    cases = {
        "codepoint": ([dict(key="g1", chars=["為", "爲"], pre="unify:爲", rows={"為": {"tiles": [["1:1:1:1", str(img)]]}, "爲": {}})], ".opt:nth-of-type(3)"),
        "pair_whitelist": ([dict(key="王/玉", pre="不同字", tiles=[["1:1:1:1", str(img), "王"]])], "label:has-text('同字')"),
        "seg_cause": ([dict(key="v:1", vol="v", page="1", cause="col_gate", cause_name="列", pre="切分错", cells=[{"id": "v:1:1:1", "img": str(img)}])], "label:has-text('特殊页型')"),
        "closeout": ([dict(id="S02", label="切分", n=12, pre="算法再处理")], "label:has-text('留人审')"),
    }
    for t, (items, sel) in cases.items():
        out = tmp_path / f"{t}.html"
        B.build(t, items, "b1", out)
        page, errs = _open(browser, str(out))
        page.click(sel)
        page.wait_for_timeout(1500)
        db = page.evaluate("window.__db")
        docs = [v for k, v in db.items() if "/i_" in k]
        assert len(docs) == 1 and docs[0]["how"] == "click", t
        page2, errs2 = _open(browser, str(out), db=db)
        assert "已确认 1/1" in page2.inner_text("#stat"), t
        assert not errs and not errs2, (t, errs, errs2)


def _gq(tmp_path):
    img = tmp_path / "a.png"
    img.write_bytes(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"))
    items = [dict(id=f"vol05:{i}:1:21", book="vol05", char="一", end="bot",
                  crops=[dict(key="off", sha=f"a{i}", img=str(img)), dict(key="on", sha=f"b{i}", img=str(img))]) for i in range(3)]
    out = tmp_path / "q.html"
    B.build("glyph_quality", items, "frame-end", out, per_page=2)
    return str(out)


def test_glyph_quality_click_saves_restores_and_page_ok(browser, tmp_path):
    html = _gq(tmp_path)
    page, errs = _open(browser, html)
    page.locator("#list .card").nth(0).locator("button[data-v=frame]").nth(1).click()
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    docs = [v for k, v in db.items() if "/i_" in k]
    assert len(docs) == 1 and docs[0]["label"] == "frame" and docs[0]["how"] == "click"
    assert docs[0]["sha"] == "b0" and docs[0]["cell"] == "vol05:0:1:21" and docs[0]["page_type"] == "glyph_quality"
    page2, errs2 = _open(browser, html, db=db)                      # 只靠后台读回
    assert page2.locator("button[aria-pressed=true]").all_text_contents() == ["带框"]
    page2.click("#next")                                            # 本页其余 3 块记干净
    page2.wait_for_timeout(1500)
    db2 = page2.evaluate("window.__db")
    items = [v for k, v in db2.items() if "/i_" in k]
    assert sorted(v["how"] for v in items) == ["click", "page_ok", "page_ok", "page_ok"]
    assert all(v["label"] == "clean" for v in items if v["how"] == "page_ok")
    assert not errs and not errs2
def test_pair_tile_marks_rate_and_restore(browser, tmp_path):
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    tiles = [[f"1:{i}:1:1", str(img), "王", {"left": "左", "right": "右", "ref_char": "王"}] for i in range(4)]
    out = tmp_path / "pw.html"
    B.build("pair_whitelist", [dict(key="王/玉", n=50, tiles=tiles)], "b1", out)
    page, errs = _open(browser, str(out))
    assert "【王】" in page.inner_text(".ctxl")
    for i, k in enumerate(["same", "same", "same", "diff"]):
        page.locator(".tile").nth(i).locator(f"button.{k}").click()
    assert "75%" in page.inner_text(".rate") and "同字 3 / 已判 4" in page.inner_text(".rate")
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    d = [v for k, v in db.items() if "/i_" in k]
    assert len(d) == 1 and d[0]["same"] == 3 and d[0]["diff"] == 1 and d[0]["judged"] == 4 and d[0]["how"] == "click"
    page2, errs2 = _open(browser, str(out), db=db)
    assert "75%" in page2.inner_text(".rate")
    assert not errs and not errs2, (errs, errs2)


def test_codepoint_glyph_img_shown(browser, tmp_path):
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    out = tmp_path / "cp.html"
    B.build("codepoint", [dict(key="g1", chars=["", "突"], glyphs={"": str(img)},
                               rows={"": {"tiles": [["1:1:1:1", str(img)]]}, "突": {}})], "b1", out)
    page, errs = _open(browser, str(out))
    assert page.locator(".pt img.gi").count() == 1 and page.locator(".lab .g img.gi").count() == 1
    assert page.locator(".opt .s img.gi").count() == 1
    assert not errs, errs


SLOW_MOCK = """
window.__db = window.__db || {};
window.__slow = true;
window.claude = {use: async () => ({
  doc: p => ({set: async d => { if (window.__slow && p.includes('/i_')) await new Promise(r => setTimeout(r, 400));
                                window.__db[p] = JSON.parse(JSON.stringify(d)); },
              delete: async () => { delete window.__db[p]; }}),
  collection: c => ({get: async () => ({docs: Object.entries(window.__db).filter(([k]) => k.startsWith(c + '/')).map(([k, v]) => ({id: k.slice(c.length + 1), data: () => v}))})}),
})};
"""


def test_char_grid_page_ok_in_page_doc_and_pending(browser, tmp_path):
    """全唐文 11-30：按「本页没问题」后逐项文档 1 秒去抖顺序写，关页快就丢尾巴。
    s_ 文档要一次带上 page_ok 列表和各格完整文档；没写完时按钮旁提示「还有 N 格未存后台」。"""
    from guji_manager.review_pages import results
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    out = tmp_path / "c.html"
    B.build("char_grid", [dict(id=f"1:{i}:1:1", pre="以", cov=0.9, img=str(img)) for i in range(6)], "b1", out, per_page=6)
    page = browser.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.add_init_script(SLOW_MOCK)
    page.goto(f"file://{out}")
    page.wait_for_timeout(300)
    page.locator(".tile").nth(2).click()
    page.click("#next")
    page.wait_for_timeout(300)
    assert "未存后台" in page.inner_text("header")              # 逐项文档还在慢慢写
    db = page.evaluate("window.__db")
    s = [v for k, v in db.items() if "/s_" in k]
    assert len(s) == 1
    s = s[0]
    assert s["kind"] == "secs" and len(s["ids"]) == 6
    assert sorted(s["page_ok"]) == sorted(f"1:{i}:1:1" for i in range(6) if i != 2)
    assert len(s["page_items"]) == 6 and {d["id"]: d["bad"] for d in s["page_items"]}["1:2:1:1"] is True
    # 页面此刻被关：逐项文档没写全，expand 用 s_ 文档补齐
    docs = list(db.values())
    assert len([d for d in docs if d.get("how")]) < 6
    flat = results.flatten(docs)
    assert len(flat) == 6 and flat["1:2:1:1"]["bad"] is True and flat["1:0:1:1"]["how"] == "page_ok"
    assert results.tail_gaps(docs) == []
    page.wait_for_timeout(4000)
    assert "未存后台" not in page.inner_text("header")
    db = page.evaluate("window.__db")
    assert len([k for k in db if "/i_" in k]) == 6
    assert not errs


def _lib_png(path, size=256, box=(110, 100, 150, 180)):
    """字形库式存图：size×size 白底、居中一块墨（宽 40、高 80）。"""
    from PIL import Image, ImageDraw
    im = Image.new("L", (size, size), 255)
    ImageDraw.Draw(im).rectangle(box, fill=0)
    im.save(path)


def _ink_bbox(page, sel):
    return page.evaluate("""s => { const im = document.querySelector(s); const c = document.createElement('canvas');
      c.width = im.naturalWidth; c.height = im.naturalHeight; const g = c.getContext('2d'); g.drawImage(im, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data; let y0 = 1e9, y1 = -1;
      for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) if (d[(y * c.width + x) * 4] < 128) { y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      return [im.naturalWidth, im.naturalHeight, y1 - y0 + 1, im.dataset.ink]; }""", sel)


def test_char_grid_ink_fit_enlarges_library_glyph(browser, tmp_path):
    """12-01：库图 256 画布只缩不放，史記字只占 1/3–1/2；显示时按墨迹外框放大撑满、角上标原始比例，页面切图不动。"""
    pytest.importorskip("PIL")
    lib = tmp_path / "lib.png"; _lib_png(lib)
    crop = tmp_path / "crop.png"; _lib_png(crop, size=200, box=(80, 60, 120, 140))
    items = [dict(id="1:0:1:1", pre="以", cov=0.9, img=str(lib)), dict(id="1:1:1:1", pre="以", cov=0.9, img=str(crop))]
    out = tmp_path / "c.html"
    B.build("char_grid", items, "b1", out)
    page, errs = _open(browser, str(out))
    page.wait_for_timeout(500)
    w, h, ink_h, pct = _ink_bbox(page, ".tile:nth-child(1) img")
    assert (w, h) == (256, 256) and ink_h > 220 and pct == "32"            # 原墨高 81/256≈32%，放大到撑满
    assert "原 32%" in page.inner_text(".tile:nth-child(1)")
    w2, h2, ink_h2, pct2 = _ink_bbox(page, ".tile:nth-child(2) img")
    assert (w2, h2) == (200, 200) and ink_h2 == 81 and pct2 == ""          # 不是 256 画布：原样
    out2 = tmp_path / "c2.html"
    B.build("char_grid", items[:1], "b1", out2, ink_fit=False)
    page2, errs2 = _open(browser, str(out2))
    page2.wait_for_timeout(500)
    assert _ink_bbox(page2, ".tile img")[2] == 81 and "原 " not in page2.inner_text(".tile")
    assert not errs and not errs2


@pytest.mark.parametrize("mode", ["none", "throw"])
def test_no_db_shows_banner(browser, tmp_path, mode):
    """发布没带 db 能力：页顶红条叫人先别标（史記印框页 12-01 点完读回为空）；有 db 时没有红条"""
    html = _gold(tmp_path)
    page = browser.new_page()
    page.add_init_script("window.claude={use:async()=>{throw new Error('capability db not declared')}};" if mode == "throw" else "")
    page.goto(f"file://{html}")
    page.wait_for_timeout(300)
    txt = page.locator("#nodb").inner_text()
    assert "没连上后台存档" in txt and "先别标" in txt
    page.close()
    page, errs = _open(browser, html)
    assert page.locator("#nodb").count() == 0 and not errs
    page.close()


def test_char_card_click_and_page_doc_carry_u(browser, tmp_path):
    """char_card 1.6.8：点选文档 c_<格号> 与页文档 items 随格写 u；卡头改字文档带 u_of；没 u 的格不写 u。"""
    from tests.review_pages.test_review_pages import PNG
    img = tmp_path / "a.png"; img.write_bytes(PNG)
    rows = [dict(id=f"vol01:1:1:{i}", pre="之", pre_conf="high", img=str(img), u=10 + i) for i in (1, 2)] + \
        [dict(id="vol01:1:1:3", pre="之", pre_conf="high", img=str(img))]
    out = tmp_path / "cc.html"
    B.build("char_card", rows, "vol01", out, fonts=[], allow_missing_u=True)
    page, errs = _open(browser, str(out))
    page.click(".tile")
    page.wait_for_timeout(1500)
    page.click("#next")
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    cells = [v for v in db.values() if "card" in v and "v" in v]
    assert len(cells) == 1 and cells[0]["u"] == {"vol01:1:1:1": 11, "vol01:1:1:2": 12}[cells[0]["id"]], db
    pg = [v for v in db.values() if "items" in v]
    assert pg, db.keys()
    us = {it["id"]: it.get("u") for it in pg[0]["items"]}
    assert us["vol01:1:1:1"] == 11 and us["vol01:1:1:2"] == 12 and us.get("vol01:1:1:3") is None
    assert not errs, errs


def _line(tmp_path):
    import base64
    png = tmp_path / "l.png"
    png.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
    def row(i, old):
        cells = [dict(key=f"w:{i}:1:{k}", box=[0, 10 * k, 10, 10 * k + 10], ref=c, old=o, u_why="未建账", bbox_page=[1, 2, 3, 4])
                 for k, (c, o) in enumerate(zip("烏程嚴", old), 1)]
        return dict(id=f"w:{i}:1", ws="w", vol="1", page=i, col=1, img=str(png), phrase="烏程嚴", page_rev=5, src_sha256="cd" * 32, cells=cells)
    out = tmp_path / "lc.html"
    B.build("line_check", [row(1, "烏程嚴"), row(2, "鳥程嚴")], "b1", out)       # 第 2 行有改字，排最前
    return str(out)


def test_line_check_click_save_restore(browser, tmp_path):
    html = _line(tmp_path)
    page, errs = _open(browser, html)
    assert page.locator(".row").nth(0).locator(".chg-tag").count() == 1 and "先点两格，刷新页面" in page.inner_text("#hint")
    assert "已判 0/2 行" in page.inner_text("#stat")
    page.locator(".row").nth(0).locator(".lineok").click()                       # 整行对：3 格各一条
    page.locator(".row").nth(1).locator(".cc").nth(1).locator("button[data-v=wrong]").click()
    page.locator(".row").nth(1).locator(".cc").nth(1).locator("input").fill("桯")
    page.locator(".row").nth(1).locator(".cc").nth(1).locator("input").dispatch_event("change")
    page.wait_for_timeout(1800)
    db = page.evaluate("window.__db")
    docs = {v["cell"]: v for k, v in db.items() if "/i_" in k}
    assert len(docs) == 4 and all(d["page_type"] == "line_check" and d["how"] == "click" and d["level"] == "human" for d in docs.values())
    assert docs["w:2:1:1"]["label"] == "ok" and docs["w:2:1:1"]["via"] == "line_ok" and docs["w:2:1:1"]["old"] == "鳥" and docs["w:2:1:1"]["ref"] == "烏"
    assert docs["w:1:1:2"]["label"] == "wrong" and docs["w:1:1:2"]["ch"] == "桯" and docs["w:1:1:2"]["via"] == "cell"
    d = docs["w:2:1:3"]
    assert (d["ws"], d["vol"], d["book_page"], d["page_rev"], d["src_sha256"], d["u_why"], d["bbox_page"]) == ("w", "1", 2, 5, "cd" * 32, "未建账", [1, 2, 3, 4])
    page2, errs2 = _open(browser, html, db=db)                                   # 清本机暂存，只靠后台读回
    assert "3/6 格" in page2.inner_text("#stat") or "已判 1/2 行" in page2.inner_text("#stat")
    assert page2.locator(".row").nth(0).locator(".cc button[data-v=ok][aria-pressed=true]").count() == 3
    assert not errs and not errs2
