删行闸（ai_hold_guard）：整表核过的登记点之后，被删的行不论多少、没登记提交号就补回照旧挡（零容忍，只影响被删的那几行，不停整轮；登记后放开）；没有登记点的表仍按旧阈值，先扫历史。新增 `scripts/ai_hold_unregistered_deletes.py`（扫历史未登记删行按书列清单；`--ci` 给新工作流 ai-hold-deletes.yml 用，只提示缺登记）。
