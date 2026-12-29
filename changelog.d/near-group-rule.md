- PATCH（GM 12-29，来信 #243，待 CV0 签）：放行闸新增 `basis=near_group_rule`（形近字组定稿口径）：只限三史，只认 `tools/dianjiao/ai_hold/形近字组定稿口径.tsv` 登记的组与版本（现在是空的，一条不放），只此一路对 `variant_tie` 开例外；只关重跑起始时间之后开的卡；铁形近对、diff_hold、混用字组照拦。
  CV0 来信 #251 后收紧：待审原因与疑问码白名单、同义异体对与刻形字对照拦、已有人裁或现字不同拒、只认 actor=model、卡由闸按 card_id 从中心库读（建卡时间看第一版）。
- near_group_rule：人级 skip／char 作答也算已有人裁（CV0 #257；ANSWER_KINDS 不含这两类，史記人级 char 61、skip 13 行原来看不见）。
