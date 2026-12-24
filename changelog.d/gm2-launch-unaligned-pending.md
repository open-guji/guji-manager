### 变更
- `guji launch` 首发判停：参校本未对齐（`seg_page_unaligned`／`seg_col_unaligned`）只算待审、留人审，不再算「算法再处理」挡首发（用户 12-24 13:45 PST「改为只算待审、不挡首发」）。条数单列在汇总 `unaligned`／`unaligned_pages` 和 gate 输出里，仍算进待审总数。真切分错（`seg_defect`、`col_width_out_of_band`、`machine_changed`）照挡。只改检查口径，不等于批准首发。
