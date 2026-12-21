# -*- coding: utf-8 -*-
"""fmt-land：票筛选（只收带 fmt 且 voter 可落的票）与提交推送（本地裸仓当 origin）。"""
import json
import subprocess

from guji_manager import fmt_land

M = "0123456789abcdef"      # 网站匿名读者号（16 位十六进制）；land-web 口径：会员／本人／匿名号的票都落（用户 12-19）


def row(item, **v):
    return {"value": {"item": item, "ts": 1, "voter": M, "choice": "char", **v}}


def test_fmt_votes_only_member_with_fmt_latest_per_item():
    rows = [row("pi_a", fmt={"kind": "circle"}), row("pi_b"), row("pi_c", fmt={"kind": "none"}, voter="not-a-voter"),
            {"value": {"item": "pi_a", "ts": 5, "voter": M, "choice": "char", "fmt": {"kind": "square", "span": 2}}}]
    got = fmt_land.fmt_votes(rows)
    assert [(v["item"], v["fmt"]["kind"]) for v in got] == [("pi_a", "square")]     # 来路不明的 voter 不落；同条目取最新


def test_commit_push_to_local_origin(tmp_path):
    origin = tmp_path / "o.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "dev", str(origin)], check=True)
    wt = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(origin), str(wt)], check=True)
    subprocess.run(["git", "-C", str(wt), "checkout", "-q", "-b", "dev"], check=True)
    (wt / "a.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
    assert fmt_land.commit_push(wt, ["a.json"], "t")
    out = subprocess.run(["git", "--git-dir", str(origin), "log", "--oneline", "dev"], capture_output=True, text=True).stdout
    assert out.strip().endswith("t")
