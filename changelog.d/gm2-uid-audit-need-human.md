> 发版说明（GM2）：PATCH，配 cv 不变；只改字格身份账自检交单（不碰产物）。
- PATCH（12-27，GM2）：字格身份账自检不再重交「要人核」的失败：同册 12 小时内有 uidsync 单因 blocked_retire／号上旧字对不上失败，不论 main 包标签就停交（`GUJI_UID_AUDIT_NEED_HUMAN_H`，0 关）；同册同 main 包已有排队／在跑的 uidsync 不再塞第二张。起因：脉经册 1/3/5、后汉书 32 每台执行机每 4 小时各交一轮，换 b51→b51r2 绕过按包计数。
