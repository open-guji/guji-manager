# 专名匹配（entity_match）

`match.py`：A 稿专名（conv 产出 entity.json）→ 对 book-index Entity 的匹配状态。
- `alias.tsv` 通用别名（单字称谓、帝号前缀、避讳）；书级补充用 `--alias 书仓/code/entity_alias.tsv`（同格式，覆盖通用）。
- `annotators.tsv` 注家／常见引称人物的朝代，同名多人时按它消歧（选中记 `by: annotator`）；书级用 `--annot`。
- 状态 matched／ambiguous／new_candidate／no_work_layer（书名要另接 Work 层）；单字人名唯一匹配标 `weak`，须抽检（人名唯一≠安全）。
- 异体归一表在 `match.py` 的 EXT，随各书补。
- 史记册 1–2 试跑（11-23）：人名 ambiguous 683→224，new_candidate 914→573（别名 453＋注家消歧 459）；经验见 wiki/文意与知识/文意与知识-各册经验.md §四。
- 地／邦／官：同名多条时恰有一条 concept 级则 matched(by=concept)（册1–2：地 ambiguous 978→755，官 114→6，邦 200→103）；剩余多为同名多个 concept／多地同名，要按上下文（所属州郡）消歧。
- 地／邦同名多条且上下文出现某条的上级／所在县名：保持 ambiguous，给 `prefer` 提示（by=ctx_hint），不硬升 matched（册1–2 抽样不稳）。
- `--era han`（或逗号分隔的朝代名）：人名、时号只自动挂书的时代窗内的条，窗外唯一命中记 `ambiguous by=out_of_era`；`annotators.tsv` 里列的人不受限。汉代书单说郡国名（河東、中山…）按郡／国挂，不挂同名县府。
- 邦名有朝代／政权条时不挂同名古国、地名条。
- 汉书 01–35 旧挂法对照（12-28，60,368 条，`--era han`）：唯一命中而挂到**另一个名字**的从 2,294 降到 973 条，与旧挂法同条的 36,046 → 35,990；剩下的多要靠上下文（桀、湯、桓公、高宗）。另有 2,113 条是库内同名重复条，要清库。
- 「地名＋侯」指具体某人（平阿侯、淮陰侯、晉侯）标**官**，不标人（用户 12-28 定）：`match.py` 遇到标成人的会改标官，结果带 `retag: 人→官`。「国名＋諡＋侯」（魏文侯）和单个諡字＋侯（文侯）仍标人；齊桓公这类「公」不动。地名认库内 place／dynasty 条，库里没有的侯国认不出、维持原标。
