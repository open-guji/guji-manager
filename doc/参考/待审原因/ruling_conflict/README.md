# X01 `ruling_conflict`：裁定有冲突

> [待审原因总览](../README.md)

**一句话**：之前的裁定和码表（或新证据）不一致，请看图再定

## 定义与判定

- 大类：复审与其他（X）；判定顺序 priority 5（小的先判，第一条命中即主原因）。
- 判定依据：doubt=src_code_conflict（cv#938、cv#1187）；现在只剩「一码多字的码、放行字落族外」；人裁的机器不能降，只计 n_code_mismatch
- 另一来源：doubt=seed_wenyi_conflict（cv 9eee540，12-14）：冷启动种子字（provenance=seed，不算人裁）与 AI 文意高置信判字不同，种子格降审、不放行；manager 只透传原因，不需另写判定
- 去向：一定人审（route `human`）；最终谁看：人；网页卡片 `pick`。
- 负责改算法／数据：A24（2026-11-06 sheldon 经 A31 定，原 A31）。整条流程、参数、benchmark 见 [流程与benchmark.md](流程与benchmark.md)。

## 常见成因

之前的裁定与码表或新证据不一致（src_code_conflict）。

## 怎么处理

1. 人看图重新定；人裁的格机器不能降，单独出卡。

## 回流与防再犯

定了以后同步码表或撤旧裁定。

## 不要做

—

## 现状（2026-11-06，★main 包口径，正文页）

四库总目 6、史记 0、全唐文 0 格。来源 ai-team `domain/CV/质检/三书待审原因统计/`。
