"""少见字头待审格新流程（QTW 12-21）：char_card --need-click（没点不算答，页面与收结果两头）、簇成卡、text cluster 核心。"""
import json
import subprocess
import sys

import numpy as np

from guji_manager import text_cluster as TC
from guji_manager.review_pages import cards
from guji_manager.review_pages.build import build


def rows(n, pre="犮", cluster=None, start=0):
    return [dict(id=f"1:{start + i}:1:1", pre=pre, pre_conf="low", **({"cluster": cluster} if cluster else {})) for i in range(n)]


def test_cluster_cards_split_same_pre():
    cs = cards.build_cards(rows(4, cluster="c1") + rows(2, cluster="c2", start=10), k=3, need_click=True)
    assert [c["key"] for c in cs] == ["犮~c1", "犮~c2"] and all(c["need_click"] for c in cs)
    assert cards.char_of_key(cs[0]["key"]) == "犮"
    old = cards.build_cards(rows(3))        # 无簇：键＝字头，旧页不变
    assert old[0]["key"] == "犮" and "cluster" not in old[0] and "need_click" not in old[0]


def test_expand_need_click_ignores_page_doc_and_unclicked():
    c = cards.build_cards(rows(6, cluster="c1"), k=3, need_click=True)[0]
    s0, s1, s2 = (s["id"] for s in c["samples"])
    # 页文档的「其余记对」一律不认；没点的卡一格都不出
    assert cards.expand_card_result(c, {"char": "犮", "pick": "犮", "bad": []}) == []
    # 只点了一部分：只出点过的，跟随格不放
    part = cards.expand_card_result(c, None, {s0: "pick:犮"})
    assert [r["id"] for r in part] == [s0] and part[0]["status"] == "ok"
    # 全点且全对：跟随
    full = cards.expand_card_result(c, None, {s0: "pick:犮", s1: "pick:犮", s2: "pick:犮"})
    assert {r["status"] for r in full if r["id"] in c["followers"]} == {"follow"} and len(full) == 6
    # 全点有不对：跟随格退回逐格审
    bad = cards.expand_card_result(c, None, {s0: "pick:犮", s1: "seg", s2: "pick:犮"})
    assert {r["status"] for r in bad if r["id"] in c["followers"]} == {"audit"}
    # 卡头改字：全部样例与跟随格按改的字
    head = cards.expand_card_result(c, None, {s0: "pick:笑", s1: "pick:笑", s2: "pick:笑"}, pick="笑")
    assert {r["char"] for r in head} == {"笑"} and {r["status"] for r in head} == {"ok", "follow"}


def test_old_cards_unchanged_without_need_click():
    c = cards.build_cards(rows(6), k=3)[0]
    assert {r["status"] for r in cards.expand_card_result(c, {"char": "犮", "pick": "犮", "bad": []})} == {"ok", "follow"}
    assert cards.expand_card_result(c, None, {c["samples"][0]["id"]: "seg"})[0]["status"] == "seg"


def test_build_need_click_page(tmp_path):
    items = rows(4, cluster="c1") + rows(2, cluster="c2", start=10)
    st = build("char_card", items, "b", tmp_path / "p.html", need_click=True, fonts=[])
    html = (tmp_path / "p.html").read_text(encoding="utf-8")
    assert '"need_click": true' in html and "保存，下一页" in html and "没点的卡不算回答" in html and "还剩" in html
    cs = json.loads((tmp_path / "p.cards.json").read_text(encoding="utf-8"))
    assert [c["key"] for c in cs] == ["犮~c1", "犮~c2"] and st["cards"] == 2
    # 缺省（旧行为）：仍是「本页其余都对」
    build("char_card", rows(4), "b", tmp_path / "q.html", fonts=[])
    h2 = (tmp_path / "q.html").read_text(encoding="utf-8")
    assert '"need_click": false' in h2 and "本页其余都对，下一页" in h2


def test_expand_cli_need_click(tmp_path, capsys):
    from guji_manager.review_pages.__main__ import main
    build("char_card", rows(4, cluster="c1") + rows(3, cluster="c2", start=10), "b", tmp_path / "p.html", need_click=True, fonts=[])
    cs = json.loads((tmp_path / "p.cards.json").read_text(encoding="utf-8"))
    c1 = next(c for c in cs if c["key"] == "犮~c1")
    docs = [{"id": s["id"], "v": "pick:犮", "card": "犮~c1", "t": 1} for s in c1["samples"]]
    # 页文档想把两张卡都「其余记对」：必须被忽略
    docs.append({"page": 0, "cards": [{"char": "犮~c2", "pick": "犮", "bad": []}, {"char": "犮~c1", "pick": "犮", "bad": []}]})
    res = tmp_path / "res"
    res.mkdir()
    for n, d in enumerate(docs):
        (res / f"{n}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    main(["expand", "--cards", str(tmp_path / "p.cards.json"), "--results", str(res), "--out", str(tmp_path / "rows.jsonl")])
    out = [json.loads(l) for l in (tmp_path / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
    c2_ids = {s["id"] for s in next(c for c in cs if c["key"] == "犮~c2")["samples"]} | set(next(c for c in cs if c["key"] == "犮~c2")["followers"])
    assert not (c2_ids & {r["id"] for r in out})            # 没点的簇 c2 一格不出
    assert len(out) == 4                                    # c1：3 样例＋1 跟随
    assert "没点的卡 1 张" in capsys.readouterr().out


def test_cluster_vectors_splits_forms_within_group():
    rng = np.random.default_rng(0)
    a, b = rng.normal(size=16), rng.normal(size=16)
    E = np.vstack([a + .01 * rng.normal(size=16) for _ in range(3)] + [b + .01 * rng.normal(size=16) for _ in range(2)])
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    lab = TC.cluster_vectors(E, ["犮"] * 5, 0.10)
    assert len(set(lab[:3])) == 1 and len(set(lab[3:])) == 1 and lab[0] != lab[3]
    lab2 = TC.cluster_vectors(E, ["犮", "犮", "犮", "土", "土"], 0.10)       # 分组：组间不并
    assert lab2[2] != lab2[3]


def test_rank_lib_margin_and_human():
    cen = np.array([1.0, 0, 0]); cen /= np.linalg.norm(cen)
    near = np.array([[1.0, 0.05, 0]]); near /= np.linalg.norm(near, axis=1, keepdims=True)
    far = np.array([[0.7, 0.7, 0]]); far /= np.linalg.norm(far, axis=1, keepdims=True)
    r = TC.rank_lib(cen, {"笑": (near, 1), "犮": (far, 2), "無": (None, 0)}, margin=0.02)
    assert r["pre"] == "笑" and r["conf"] == "high" and [t[0] for t in r["table"]] == ["笑", "犮"]
    r2 = TC.rank_lib(cen, {"笑": (near, 0), "犮": (far, 2)})            # 无人标刻例：不预选
    assert r2["pre"] == "笑" and r2["conf"] == "low"
    r3 = TC.rank_lib(cen, {"笑": (None, 0)}, fallback="犮")
    assert r3["pre"] == "犮" and r3["conf"] == "low" and "库无刻例" in r3["note"]


def test_text_cluster_registered():
    out = subprocess.run([sys.executable, "-m", "guji_manager.text_cluster", "-h"], capture_output=True, text=True)
    assert out.returncode == 0 and "每簇一卡" in out.stdout


def test_text_cluster_default_is_all_in_one():
    out = subprocess.run([sys.executable, "-m", "guji_manager.text_cluster", "-h"], capture_output=True, text=True).stdout
    assert "--by-head" in out and "缺省不分组" in out
