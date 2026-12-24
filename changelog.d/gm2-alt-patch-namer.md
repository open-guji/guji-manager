### 修复
- 人看的图（码位定夺页 `review_pages codepoint`、快审页 `review_triage prepare/sheet`、字符复核页 `char_review sheet`）按收尾 alt_cols 认备选切法列的字块图名（脉经 3／5 册，之前备选列上会出错一格的图）。读不到产物目录就不出图并写明原因（`AltUnknown`）；导出的 flat 图块包须给 `--products`。`feedback.candidates.parse_cell` 不再返回 patch_key（无人使用，且会漏备选列）。
