# V03 `lib_tie_pair`：分不开的字对

> [待审原因总览](../README.md)　·　2026-12-23 新增（CV4，CV0 定；GM2 接入原因表）

**一句话**：本书登记过「这两个字刻例分不开」（书层 `char_decide.tie_pairs` 的 active 字对），这一格库首位、次位恰是这一对、分差小于 0.02（两形平局），cv 不放行，退回待审，请人看图定本书刻的是哪个。

## 一、怎么判成 V03
cv 第四步 `seed_admit` 证据计分规则 `admit_risks.tie_pair_pass`：命中后疑问码 `lib_tie_pair`，`evidence.lib_tie_pair={pair, gap, ref, basis}`。人裁、种子格、已出版放行格不动。`tie_pairs` 缺省为空＝整条规则不生效、不进参数指纹，所以没开表的书不会出现 V03。
manager `reasons.py` 判法：`"lib_tie_pair" in c.codes`，priority **48**（形近字组／极难形近之后、参校本缺位和 V01 之前）；detail 写字对（按码位排序，如 `㑹會`）。

## 二、和相近原因的区别
| 原因 | 问的是什么 | 谁定 |
|---|---|---|
| V01 `variant_pair` | 整理本字与库首位／机器字是异体对：写法口径问题 | 用户定码位口径 |
| V02 `variant_form_open` | 知道是哪个字，写法在组内几种里待定 | 用户定写法 |
| **V03 `lib_tie_pair`** | 库本身给不出这两形的先后（刻例证据不足以分开），表由人登记，只对登记字对生效 | 人看图 |
| N01 `near_form_guard` | 形近护栏：机器字与参校字构成手工形近表 | 人看图 |
同一格同时满足 V01／N01 和 V03 时以 V03 为准。

## 三、出单后怎么办
看图定本书刻的是哪个；定了的写刻例。`tie_pairs` 表由 CV4 维护（candidate 经人定 active 才写进书层）。上线顺序：manager 带这个原因的版本（0.8.112）上机后，CV4 再在书里打开 `tie_pairs`，否则落成 unknown。
