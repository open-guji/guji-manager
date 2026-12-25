import json
import time

from guji_manager.jobs import res_log as RL


def test_sampler_writes_and_boot_tail(tmp_path):
    f = tmp_path / "res-log.jsonl"
    smp = RL.Sampler(f, lambda: {"mem_avail_mb": 900, "disk_free_gb": 20.0, "cg_mem_mb": 5000}, lambda: (7, "run"), every=0.05).start()
    for _ in range(100):          # 等到至少 3 行（CI 机器忙时 0.3 秒可能只采到 2 行，GM2 12-25）
        time.sleep(0.05)
        if f.exists() and len(f.read_text().splitlines()) >= 3:
            break
    smp.stop()
    recs = [json.loads(x) for x in f.read_text().splitlines()]
    assert len(recs) >= 3 and recs[0]["job"] == 7 and recs[0]["stage"] == "run" and recs[0]["mem_avail_mb"] == 900
    # 本次开机的行不算「上一次」；换个开机号才读得出
    assert RL.last_boot_tail(f) is None
    tail = RL.last_boot_tail(f, n=3, cur_boot="另一次开机")
    assert tail and len(tail["tail"]) == 3 and "单 #7 阶段 run" in RL.summarize(tail)


def test_log_keeps_tail(tmp_path, monkeypatch):
    monkeypatch.setattr(RL, "KEEP_LINES", 5)
    f = tmp_path / "l.jsonl"
    for i in range(400):
        RL.append(f, {"t": i, "boot": "b", "pad": "x" * 100})
    assert len(f.read_text().splitlines()) < 400


def test_wait_gap_text(tmp_path):
    w = tmp_path / "wait-log.jsonl"
    tail = {"boot": "B", "last_t": 1000.0}
    assert RL.wait_gap_text(w, tail) == "无 wait 记录"
    RL.append(w, {"t": 900.0, "job": 1, "what": "start", "boot": "B"})
    RL.append(w, {"t": 960.0, "job": 1, "what": "end", "boot": "B"})
    RL.append(w, {"t": 965.0, "job": 1, "what": "start", "boot": "B", "gap_s": 5.0})
    assert "正在 wait 里" in RL.wait_gap_text(w, tail)
    RL.append(w, {"t": 990.0, "job": 1, "what": "end", "boot": "B"})
    t = RL.wait_gap_text(w, tail)
    assert "两次 wait 之间" in t and "最长 5.0" in t and "距最近一次发起 35 秒" in t
