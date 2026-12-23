待审条目带框（顶层 `box`：夹注格用收紧字框；旧条目补框 `ops/item_reframe`，`--fix-existing` 纠已写的框）；开单入口：册有字格身份账而新条目没有 u 时拒写并报出（`ItemStore.put` 抛 NoUError；`reconcile` 不开该格、列在结果「无u」里，land 大声报；`GUJI_ALLOW_PENDING_NO_U=1` 或 `GUJI_ITEM_NEED_U=0` 放行）。
无 u 被拦的格落清单 `reports/<册>/_land/no_u.tsv`（书、册、格、候选、原因）；应急放行（GUJI_ALLOW_PENDING_NO_U=1）开出的无 u 条目带 `no_u_override` 记号。
