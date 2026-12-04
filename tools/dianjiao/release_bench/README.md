# release_bench 种子说明

- `*-seed.tsv`：默认加载，有机器首选、整理本字，可对规则版本打分（殿本 20 格有金标、全唐文千干 5 格）。
- `史記-ai看图-seed.tsv`：GM4 补全版（66 格，已补机器首选、整理本、conf），\*\*真值是 AI 看图（level=ai），不是人标金标\*\*，默认加载并参与打分，但只作旁证；`史記-ai看图-补充-24格.tsv`（CV3 看图 24 格）暂无机器首选，不加载。
- 凡 truth_src 里写 AI 看图的，都不是人金标；升降放行规则的依据以人标为准，AI 看图只作旁证。

## 可选旁证报表：`second_evidence_report.py`（CV4，12-04）

独立工具，**不改 `release_bench.py` 的放行判定与退出码，默认不跑，不进 CI 必过项**。用来回放「G 档第二证据」试案 v1205：在 v1204 之上，G 档且 AI 字≠机器首选的格，还要判别器概率 `p_pair ≥ θ` 或笔画拆件 `stroke_margin ≥ τ` 才放（B／A 档不看信号）。

- 输入：`--cases` 案例表（TSV，列 `cell,book,tier,ai,machine,ref,truth,truth_level[,src]`，只取 `tier=G`）、`--signals` 信号表（TSV，列 `cell,p_pair,stroke_margin`，空值＝无信号）。研究数据在 ai-team `domain/CV/A24/ai-release-second-evidence-1204/`（`labeled_cells.tsv`、`signals_e1.tsv`）。
- 输出：v1203a／v1203b／v1204／v1205 各一行：案例数、放行数、放错数、覆盖率、错格；`--sweep` 再扫 θ。只报告，退出码恒 0。
- 用法：`python tools/dianjiao/release_bench/second_evidence_report.py --cases labeled_cells.tsv --signals signals_e1.tsv --theta 0.95 --tau 0.176`
- 目的：错例攒到 ≥15 个后重算 θ；放宽任何规则须 GM3 定（AI放行规则第 11、12 节）。
