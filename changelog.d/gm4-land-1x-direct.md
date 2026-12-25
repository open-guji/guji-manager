### 新增
- `GUJI_LAND_1X_DIRECT=1`：land-web 落 1.x 册的网站票定字时直接推 dev（人裁在账、local_check 照旧先过），不再推 `swap/<册>-1x` 分支开 PR；旧 PR／分支状态不再挡册。起因：12-25 CI 令牌没有 createPullRequest 权限，殿本 01/02 册分支留着未合提交、整册被跳过。换包（merge=True）仍走 PR。缺省关。
