GUJI-903 第一刀：新增 `guji_manager/unchecked.py`（检查缺输入＝「未检：缺什么」，单独计数，不算错也不算通过；放行／落字闸用 `blocks()` 当不过）。`seg_check.jz_geo_rows`（JZN／JZFLAT）缺 row_segment／cell_shrink／char_decide（含旧包没有 char_decide、seed_admit）或产物读不出时不再静默跳过，记入未检并在 seg check 收尾 stderr 汇总；宽捕获收窄成 OSError／ValueError／KeyError／TypeError。其余检查／闸（cand_gate 等）在 GUJI-903 第二刀。
cand_gate：异体对／形近字组／文意混用组登记、ref_coord_tier.json、book_mixed_floor.json、同义异体登记读不出时记未检（unchecked.GLOBAL），宽捕获收窄；闸的保守方向不变（读不到＝只认同字／不放）。
cand_gate.mixed_groups：ref_coord_tier.json 读不出时不再用空撤销表（会让被撤的混用字组豁免复活＝变松），整体不豁免（更严）并记未检。
cand_gate.check_cell：异体／近形登记没读全（make_related 的 degraded）时，邻格错位闸判不了，AI 字不放、进待审（原因「未检…不放」），不再因 related 变窄而少拦。
定字产物目录统一读口：17 处写死 `char_decide/` 的（seg_model_check、ai_hold、uid、ops 里 ghost_cells／head_gap_report／jiazhu_placeholder／blank_cards／lacuna_fill_plan、swap 排除名单与 pair_clf 找包、launch v01／blank_unbacked、jobs 页表闸丢票）改走 products_io.decide_dir／decide_pages／decide_page_dir／layer，旧名包（只有 seed_admit/）不再静默当空；殿本 21 册旧包实测：排除名单 0→40 格、ghost／列首缺字扫 0→226 页，新名包（宋书 25）前后不变。加测试 test_no_hardcoded_char_decide_dir 防再写死。
对账「新单没列就关卡」只关该格有够格裁定（人裁／读者票／带合格依据的 AI 级）的卡，没有的保持开着，计「留（无合格依据）」；读不到库一张也不关（review/settle_sync.close_basis_checker，land 与 guji pending reconcile 都接）。起因：305 张 pipeline 自动关卡（汉书 256、康熙 49）关卡理由只有 pipeline。
收单比对 text_pack_gate：取完登记表立刻试读（registry_probe），读不出或行数为 0 本轮告警并按未检停；停册数（review/collect_hold）、登记表读失败（review/registry_read_fail）按册推 scada。
对账关卡核依据：没传 has_basis 默认不关；无依据按类别计数并推 scada review/no_basis_open；认不出两次作答（按作答时刻、一次作答多条记录只算一次）才算关卡依据；登记表／裁定读失败重试一次；停册指标值没变 24 小时内不重写。
