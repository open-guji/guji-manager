- PATCH（12-22，GM4）：`product_invalidate` 加两道闸，防「一次真跑 events route 把整册旧裁定的页全标过期、再被 rerun --stale 整册重跑」（史記 dry-run 5,466 页）：
  A 闸——出过 v0.1 的册不标（事件照记账）：名单取 progress_volume（stage 为 rough／fine／released 或登记了 text_version）、环境变量 `GUJI_INVALIDATE_FREEZE`（逗号册号，ALL＝整个工作区）、工作区 `config/product_invalidate_freeze.txt`（一行一册）；进度表 stage 不一定记着出过 v0.1（史記各册还是 pipeline），要手工补；
  B 闸——一次要标的页数超过 `GUJI_INVALIDATE_MAX`（缺省 200）整次停下，不标、不记账，errors 里写涉及哪些册各多少页；确认后设 `GUJI_INVALIDATE_ALLOW=1`。
  dry-run 同样报闸。测试见 `tests/from_cv/test_product_invalidate_key_fallback.py`。
