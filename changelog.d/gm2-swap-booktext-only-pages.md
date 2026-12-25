### 新增
- `guji swap book-text --only-pages 4,128,139,140`：页单换包。范围外的页按 book-text 现行不动（用 `land_text.restrict_export`），待审首选字也只填范围内；此前页单换包会把页单外的 □ 按待审卡首选字填掉（后汉书29 干跑一次填了 29 格）。一次一册。
- 换包「待审首选字填 □」收紧（CV0／A20 12-25）：只认字形库首位（机器从字图量出的首选）；整理本／上下文／相似字／旧人裁字、〓 不填；有人裁／读者票／AI 逐格裁定、卡曾关闭或撤回、卡带 stale 的格不填；卡保持开；换包出 `fill_first_choice_volNN.tsv`（册、格号、u、字、卡号、来源）和同名 `.keep.tsv`（保留清单格式，可单独撤回）。
- 换包填字清单进 manager 仓：`guji_manager/data/fill_first_choice/<书 id>/fill_first_choice_volNN.tsv`（列：书、册、格号、u、填的字、卡号、卡状态、换包批或提交号）；`swap book-text` 提交后自动并入（同册同格号换新行，没填也写只含表头的文件），要和换包同一次推 manager 仓；读用 `swap.booktext.read_fill_list`（读不到抛错，不当空）。已放入历史清单（三国志14 51 格、史記 844 批卡开着 23 格）。
- 首选字填 □ 要求待审卡的 u＝书文格的 u，不等或缺 u 不填、记进 kept（CV0 12-25：卡和字形库首位都按页:列:格取，同偏一格查不出，备选切法列会错一格）。
- 终包未盖账现行格检查（`ops/ledger_vs_pack`）：格集并上 row_segment（含空列／空格 kind=blank）；以前只比 cell_shrink 的有墨字块，后汉书29 真换后误报 2,782 格（全是空列 blank 格，账按 row_segment 入号）。
