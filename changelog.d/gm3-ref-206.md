- MINOR（12-28，GM3）：参校覆盖登记按包指纹判（方案 ai-team domain/GM/GM3/参校登记/）：存包写 manifest `ref_cover`、标 main 写 `digests` 进指针，运行时 `collect._ref_state／_page_untrusted` 按页认（低参校页、底本不在登记 `packs[册].corp` 里的页从严），旧指针仍按标签核；每周 `ref_cover_selfcheck` 加指纹层，夜跑加 `REF_STATE_*_VOLS`。**注意**：`tests/conftest.py` 的 autouse fixture `_pack_label_from_registry` 全局把 `collect._ref_state` 置换成「旧路径」（不连线上），专测摘要的用例用 `collect._ref_state_real`；`test_text_change_audit` 清 `GIT_*` 并固定提交时间，修偶发红。

- 参校登记新增 `hold` 标（书级或册级，如「待盲看」）：运行时带标一律从严，去标才认；不按书名写死。宋书登记现标「待盲看」，盲看错率出来后再去标。
