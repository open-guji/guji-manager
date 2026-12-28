中心库查询结果超过 D1 单次 50 MB（Worker v0.2.2 起回 413 `result_too_large`）时，只读查询自动分批重读，不用改各处调用。覆盖 `datastore/d1conn.HttpBackend.read`（pull、verify、备份等）与 `char_track._http_query`。
