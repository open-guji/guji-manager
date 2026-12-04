# release_bench 种子说明

- `*-seed.tsv`：默认加载，有机器首选、整理本字，可对规则版本打分（殿本 20 格有金标、全唐文千干 5 格）。
- `史記-ai看图-补充.tsv`：GM4／CV3 对 SJ-settle-1127 抽样的 66 格（两轮），**真值是 AI 看图（level=ai），不是人标金标**；没有机器首选／整理本，不参与规则版本打分，只用来估 AI 判字的对错率（可判 65 对 1 错）和 P3 方案 A 的金标补充。名字不带 `-seed` 所以默认不加载，要看用 `python tools/dianjiao/release_bench.py tools/dianjiao/release_bench/史記-ai看图-补充.tsv`。
- 凡 truth_src 里写 AI 看图的，都不是人金标；升降放行规则的依据以人标为准，AI 看图只作旁证。
