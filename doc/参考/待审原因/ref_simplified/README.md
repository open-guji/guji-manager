# R05 `ref_simplified`：参校本简体字

> [待审原因总览](../README.md)　·　2026-12-17 新增（CV4，CV0 定修法；GM2、GM3 评审）

**一句话**：这一格机器要放行的字就是参校本（整理本）的字，而它是**现代简体字**（古籍刻本不刻这个形），库首位却不是对应的繁体——不能照抄简体，退回待审，请人看图定字。

## 一、起因

脉经 2:29:2:13a、4:36:11:4b 两格现文本是简体「实」，人裁是「實」。GM2 12-17 扫 book-text 约 1200 万格，找到 186 格明显现代简体（后汉书 60、史记 34、三国志 28、汉书 22、脉经 16 …）：史记／汉书／后汉书／三国志的参校本是殆知阁简体语料，`match_ref`／`match_replace`／`witness3`／`rare_ref`／`edge_pair`／`follow_ref` 等通道照录了参校字。

## 二、什么情况下判成 R05

cv 第四步 `char_decide` 的 `seed_admit.ref_simplified_veto`（缺省开）在所有放行通道之后做最后一道：已放行、非人裁、放行字＝整理本字（现役对位或坐标对位）、且在**强简体字清单**（cv `config/dicts/simplified_strong.txt`）里：

| 库的情况 | 处理 |
|---|---|
| 库判 same 且首位就是它（图证认它；刻形本就是简俗写，如脉经 4:8:2:1 粮、4:72:6:17 热） | 不动 |
| 库首位是它的繁体（`simp_pairs` 或 variants 语义正字），库没判 diff | 换成库首位繁体、**保持放行**，`evidence.ref_simplified.via=lib_swap` |
| 其余（库没有繁体候选、库判 diff、库首位就是它自己但没判 same——字形库被回填污染） | **退回待审**，疑问码 `ref_simplified`，`evidence.ref_simplified={char, lib_top, via: list｜lib_diff}` |

判法见 `reasons.py` `RULES[R.REF_SIMPLIFIED] = "ref_simplified" in c.codes`，priority **54**（R02 之后、V01 之前）。`pending_reason_detail`＝「简体字/库首位」，如 `实/實`。

只认清单、不泛用 `simp_pairs`：宫／虚／横 这类字典里互为异体的字，项目政策是照录参校本异体（MJ 12-13 口径），不在此闸内。况 强 决 冲 种 等刻本通行的俗写也不在清单。

## 三、放行闸同步（AI 判字）

`collect.release_gate` 开头硬拦（`charnorm.ref_simplified_hold`）：AI 字＝整理本字、强简体字、库首位是别的字 → 不放；库首位也是它自己时须有看图路才放。cv 与 manager **同一份清单、同一个判法，改一边必须同改另一边**。

## 四、出单后怎么办

看图：刻本是繁体就选繁体；刻形本就是简俗写就认简体；拿不准留着。不要照参校本抄简体。
