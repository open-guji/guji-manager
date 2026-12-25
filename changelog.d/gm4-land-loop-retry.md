### 修复
- land_web_loop：一轮里出现「本轮跳过」（1.x 分支／PR 状态挡着）或书文没推成（pr-needed／push-fail／blocked／local-check-fail）时，不再记成整跑；下轮照跑，不等 6 小时（12-25 殿本 01/02 册修好后 4 格不重试）。
