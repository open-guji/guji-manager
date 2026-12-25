### 新增
- `guji swap book-text --only-pages 4,128,139,140`：页单换包。范围外的页按 book-text 现行不动（用 `land_text.restrict_export`），待审首选字也只填范围内；此前页单换包会把页单外的 □ 按待审卡首选字填掉（后汉书29 干跑一次填了 29 格）。一次一册。
- 换包「待审首选字填 □」缺省关（`GUJI_SWAP_FILL_PENDING=1` 才填）：没有人裁、没有够格依据的 □ 留 □ 挂待审（协调者 12-25）。整册、页单一样。
