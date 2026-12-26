- PATCH（12-25，GM4）：收点选页后查「都不是／看不清」有没有放回待审：`pick2 votes`、`refvotes`、`decision from-artifact --none-tsv` 收完各调 `ops/none_vote_gate`（用 GM2 的 none_vote_check）；漏挂＞0 退出码 3，读不到书文／没 ws／查库失败退出码 4（不静默通过）；点选存 `$GUJI_NONE_VOTE_DIR`，`scripts/none_vote_daily.py` 每日重核只报警。
- PATCH（12-25，GM4）：`decision from-artifact` 必须交代「都不是／看不清」：给 `--none-tsv` 或显式 `--none-count 0`，否则写库前拒；`--expect`＝字点选行＋这类行，对不上报「有 N 格没交代」。
  拒写时的报错带示例：`guji decision from-artifact <ws> 点选表.tsv --none-count 0 --apply`。
- PATCH（12-26，GM4）：`none_vote_check --open --apply` 开卡带候选（书文现字，--cand-by 写明来源）：cv 没算 3c 候选的格空候选卡推不上去；`land_web.reopen_cards` 加 cands 参数。
- PATCH（12-26，GM4）：`none_vote_check --open` 按 u 取书文现址开卡（票上旧址不用，u 不在书文拒开），传 `--expect-u 格号=u`，开完读回核「现址 u＝目标 u」；输出多一列「现址格」。起因：殿本 04/06 册 12 张卡按旧页号开到别的格（ZM 查出，已撤）。
