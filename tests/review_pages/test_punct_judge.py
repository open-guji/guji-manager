"""标点判断页（punct_judge）：读清单、出页、浏览器里点一遍、结果出判定表。"""
import json

import pytest

from guji_manager.review_pages import build as B
from guji_manager.review_pages import punct_judge as PJ

HEAD = "类\t册\t格位\t维\t子类\t我方\t维基\t我方上下文\t维基上下文\t状态\t依据\n"
ROWS = [
    "标点\t087\t3:9:6\t书名号\t边界不同\t詩綜\t明詩綜\t朱𢑱尊明《詩綜》載其官\t朱彝尊《明詩綜》載，其官\t待用户判\t明標在外",
    "标点\t013\t13:1:5\t引号\t我缺\t\t「\t考《周禮》曰先王之葬\t考《周禮》曰：「先王之葬\t待用户判\t引号挪位",
    "标点\t013\t13:1:5\t引号\t我缺\t\t」\t右，雖不見\t右，雖不見」\t待用户判\t同格第二条",
    "文字\t011\t111:2:7\t\t\t\t\t\t\t待用户判\t{}",
]


def _tsv(tmp_path):
    p = tmp_path / "l.tsv"
    p.write_text(HEAD + "\n".join(ROWS) + "\n", encoding="utf-8")
    return p


def test_read_items_only_punct_and_unique_ids(tmp_path):
    its = PJ.read_items(_tsv(tmp_path))
    assert [i["id"] for i in its] == ["087:3:9:6:书名号", "013:13:1:5:引号", "013:13:1:5:引号#2"]
    assert its[0]["ctx_wiki"].startswith("朱彝尊")


def test_bad_header(tmp_path):
    p = tmp_path / "x.tsv"; p.write_text("a\tb\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        PJ.read_items(p)


def test_apply_and_outputs(tmp_path):
    its = PJ.read_items(_tsv(tmp_path))
    mk = lambda it, v, **kw: dict(it, id=it["id"], how="click", t=1, v=v, key=it["id"], **kw)
    docs = [mk(its[0], "wiki"), mk(its[1], "edit", text="曰：「先王"), mk(its[2], "edit", text=" "), {"id": "zz", "how": "click", "t": 1, "v": ""}]
    rows = PJ.apply_results(docs)
    st = PJ.write_outputs(rows, tmp_path / "o.tsv")
    assert st == {"total": 3, "y": 1, "n": 0, "x": 1, "u": 1}       # 空目标的手改记 u
    assert (tmp_path / "o.book.tsv").read_text(encoding="utf-8") == "087\t3:9:6\t明詩綜\ty\t\n"
    pt = (tmp_path / "o.pt.tsv").read_text(encoding="utf-8").splitlines()
    assert pt[0].split("\t")[:6] == ["013", "13:1:5", "我缺", "→「", "x", ""] or pt[0].startswith("013\t13:1:5\t引号")
    assert pt[0].endswith("曰：「先王")


def test_build_and_cli(tmp_path):
    its = PJ.read_items(_tsv(tmp_path))
    out = tmp_path / "p.html"
    st = B.build("punct_judge", its, "殿本", out, per_page=2)
    assert st["items"] == 3 and st["pages"] == 2 and st["tpl_version"] == "1.0.0"


pw = pytest.importorskip("playwright.sync_api")
from tests.review_pages.test_pages_browser import _open, browser  # noqa: E402,F401


def test_browser_gate_click_readback(browser, tmp_path):
    its = PJ.read_items(_tsv(tmp_path))
    out = tmp_path / "p.html"
    B.build("punct_judge", its, "殿本", out, per_page=2)
    page, errs = _open(browser, str(out))
    assert "diff" not in page.inner_text("body") and page.locator("mark").count() >= 2     # 差异高亮
    assert page.locator("#next").is_disabled()                          # 没判不能翻页
    page.click(".card:nth-child(1) button:has-text('照维基改')")
    page.click(".card:nth-child(2) button:has-text('手改')")
    page.fill(".card:nth-child(2) textarea", "曰：「先王之葬")
    assert page.locator("#next").is_enabled()
    page.wait_for_timeout(1500)
    db = page.evaluate("window.__db")
    docs = {v["id"]: v for k, v in db.items() if "/i_" in k}
    assert docs["087:3:9:6:书名号"]["v"] == "wiki" and docs["087:3:9:6:书名号"]["how"] == "click"
    assert docs["013:13:1:5:引号"]["v"] == "edit" and docs["013:13:1:5:引号"]["text"] == "曰：「先王之葬"
    # 读回：清本机，只靠后台
    page2, errs2 = _open(browser, str(out), db=db)
    assert "已确认 2/3" in page2.inner_text("#stat")
    assert page2.locator("button.sel:has-text('照维基改')").count() == 1
    rows = PJ.apply_results(list(docs.values()))
    assert [r["j"] for r in rows] == ["x", "y"] or sorted(r["j"] for r in rows) == ["x", "y"]
    assert not errs and not errs2
