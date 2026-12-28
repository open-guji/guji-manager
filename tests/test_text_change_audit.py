import json
import subprocess

from guji_manager import text_change_audit as T


def _git(d, *a, when=None):
    """环境里的 GIT_* 全清掉（外面设了作者／提交时间会让两次提交同秒、顺序不定）；when 给定就把作者和提交时间固定成这个时刻。"""
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, env=env)


def _write(d, chars):
    p = d / "Book/a/b/c/abcdefghij/default"
    p.mkdir(parents=True, exist_ok=True)
    cells = [{"a": f"1:1:{i + 1}", "c": c, "u": i + 1} for i, c in enumerate(chars)]
    (p / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}, ensure_ascii=False), encoding="utf-8")


def test_scan_reports_hand_edit_without_ruling(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "dev")
    _git(tmp_path, "config", "user.email", "a@b"); _git(tmp_path, "config", "user.name", "t")
    _write(tmp_path, "蒙甲乙"); _git(tmp_path, "add", "-A"); _git(tmp_path, "commit", "-qm", "base", when="2026-01-01T00:00:00Z")
    _write(tmp_path, "𫎇甲丙"); _git(tmp_path, "add", "-A"); _git(tmp_path, "commit", "-qm", "02:130 蒙→𫎇 手改", when="2026-01-02T00:00:00Z")
    rows = [{"u": 3, "value": "丙"}]            # 第 3 格有裁定，第 1 格没有
    r = T.scan(tmp_path, "2000-01-01", lambda ws, vol: rows, lambda ws, vol: (lambda a, b: a == b), ref="dev")
    log = subprocess.run(["git", "-C", str(tmp_path), "log", "--format=%an|%s|%ad", "dev"], capture_output=True, text=True).stdout
    assert "其它手工" in r["paths"], f"没有归到其它手工（偶红时看这里：scan 结果和 git log）：{r} / {log}"
    assert r["paths"]["其它手工"]["changed"] == 2 and r["paths"]["其它手工"]["no_ruling"] == 1
    assert [(b["u"], b["new"]) for b in r["bad"]] == [(1, "𫎇")]
    r2 = T.scan(tmp_path, "2000-01-01", lambda ws, vol: None, lambda ws, vol: (lambda a, b: a == b), ref="dev")
    assert r2["paths"]["其它手工"].get("checked", 0) == 0 and not r2["bad"]


def test_classify():
    assert T.classify("GM land-web", "x") == "land-web" and T.classify("Claude", "全唐文 別→别 统一") == "码位归一"
    assert T.classify("Claude", "02:130:8:17 蒙→𫎇") == "其它手工"
