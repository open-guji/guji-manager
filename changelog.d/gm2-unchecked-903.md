GUJI-903 第一刀：新增 `guji_manager/unchecked.py`（检查缺输入＝「未检：缺什么」，单独计数，不算错也不算通过；放行／落字闸用 `blocks()` 当不过）。`seg_check.jz_geo_rows`（JZN／JZFLAT）缺 row_segment／cell_shrink／char_decide（含旧包没有 char_decide、seed_admit）或产物读不出时不再静默跳过，记入未检并在 seg check 收尾 stderr 汇总；宽捕获收窄成 OSError／ValueError／KeyError／TypeError。其余检查／闸（cand_gate 等）在 GUJI-903 第二刀。
cand_gate：异体对／形近字组／文意混用组登记、ref_coord_tier.json、book_mixed_floor.json、同义异体登记读不出时记未检（unchecked.GLOBAL），宽捕获收窄；闸的保守方向不变（读不到＝只认同字／不放）。
cand_gate.mixed_groups：ref_coord_tier.json 读不出时不再用空撤销表（会让被撤的混用字组豁免复活＝变松），整体不豁免（更严）并记未检。
cand_gate.check_cell：异体／近形登记没读全（make_related 的 degraded）时，邻格错位闸判不了，AI 字不放、进待审（原因「未检…不放」），不再因 related 变窄而少拦。
