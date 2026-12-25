from types import SimpleNamespace as NS

from guji_manager.feedback import auto_admit as aa


def ev(i, key, shape, v="confirm"):
    return NS(id=i, kind="confirm", target=NS(key=key, book="02", anchor={}), payload={"v": v, "shape": shape, "level": "human"}, ts=i)


def test_retry_reasons_split():
    r = {"a": "已有更晚人裁", "b": "框重字块", "c": "待改绑（框对不上…）", "d": "印章遮挡", "e": "借库同号"}
    assert set(aa.retry_reasons(r)) == {"b", "c", "e"}


def test_readback_flags_old_char_only_latest_event(monkeypatch):
    pairs = [(ev("e1", "v2:02:1:1:1", "已"), None), (ev("e2", "v2:02:1:1:1", "己"), None), (ev("e3", "v2:02:1:1:2", "垂"), None)]
    lib = {"v2:02:1:1:1": "已", "v2:02:1:1:2": "垂"}
    bad = aa.readback_mismatch(pairs, set(), lib_char=lambda _p, e: lib.get(e.target.key))
    assert bad == {"e2": "读回字不符：库里已、人裁己"}          # 早先的 e1 不判；e3 库里已是垂


def test_readback_no_instance_or_error_not_judged():
    pairs = [(ev("e1", "k1", "己"), None), (ev("e2", "k2", "己"), None)]

    def lc(_p, e):
        if e.target.key == "k2":
            raise RuntimeError("读不到库")
        return None
    assert aa.readback_mismatch(pairs, set(), lib_char=lc) == {}
