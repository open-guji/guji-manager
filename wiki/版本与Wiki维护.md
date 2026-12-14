# 版本与 Wiki 维护

## 版本号

规矩全文见仓里 [doc/版本号规矩.md](https://github.com/open-guji/guji-manager/blob/dev/doc/版本号规矩.md)（2026-11-03 起，全部仿照 open-guji-cv）。要点：

- guji-manager 用自己的 `vX.Y.Z` tag（和 cv 同名不同仓，说的时候写「manager v0.2.0」），**不钉到册、不进产物指纹**，所以发版不会让任何册过期。
- 分支：**不开 PR，直接 commit 推 dev**（12-08 定）；准备发版时从 dev 切 `rc/vX.Y.Z` 测；测完用 merge commit 合进 **main**，在合并提交上打 tag。main 只接发版，Wiki 也随 main 同步。
- PATCH（Z）：修 bug、新命令、从 cv 搬来单个命令、文档。不用问用户。
- MINOR（Y）：用法要跟着变（已有命令不兼容、契约范围变、拆分一个阶段做完）。MINOR 升版要用户点头，还要整体重改 Wiki（下一节）。
- 推送前跑 `python scripts/check_rc_target.py <目标分支>`，发版后跑 `python scripts/check_release_tags.py`。
- 推 tag 自动建 GitHub Release，挂 wheel。每版改了什么写在 [CHANGELOG.md](https://github.com/open-guji/guji-manager/blob/dev/CHANGELOG.md)。

## Wiki 什么时候改

![Wiki 什么时候改](images/wikirule.png)

**平时不追着改。** 每个 PATCH 都改 Wiki 太累，也容易忘；Wiki 写的是「看图懂系统」，PATCH 一般动不到这一层。

**每升一次 MINOR，必须整体重改一遍：**

1. 列出上一个 MINOR 以来的全部 PATCH：看 CHANGELOG，和 `git log vX.(Y-1).0..HEAD --oneline`；
2. 归纳这些 PATCH 涉及了哪些功能（新命令、搬来的模块、改了的流程）；
3. 逐页对照：过时的改，新功能补页或补段，截图该重截的重截（截图里有令牌、内部地址的要打码）；
4. 首页顶上的「本 Wiki 对应 vX.Y」改成新版本；
5. 在本页下面「改版记录」加一段；
6. MINOR 发版的 PR 里写一行「Wiki 已按 vX.Y 重改」，才算发完。

## 怎么改

- 源文件在主仓 `wiki/`，图在 `wiki/images/`，直接推 dev、和代码一起改。
- 合进 main 后 Action `wiki-sync` 自动把 `wiki/` 整个同步到 GitHub Wiki。**别在 Wiki 网页上直接改**，会被下次同步覆盖。
- 截图尽量用真数据（殿本总目 vol03 是现成的演示册）；示意图的源 HTML 在 `wiki/images/src/`，改完用 Playwright 重新截。

## 改版记录

| 日期 | 对应版本 | 改了什么 |
|---|---|---|
| 2026-12-14 | v0.8（0.8.0，与 cv v0.11.0 同期） | 对照 0.7.99→0.8.0 全部 PATCH 整体重改：首页加「v0.8 有什么不一样」；单字决定搬 text_decision、land-web 按角色落字与 consumed（线上待审单与投票、收单、中心库与产物包、数据库表一览、系统全景、第四步）；待审原因新码 C01／X05／X06／R04、pending_reason_kind、每码下一步、pending-stats 新口径（待审原因与新书体检）；submit-round、manager_pin、整册单自动收尾、执行机退避与清盘（任务库与重跑、收轮检查单、第二步）；seg check 的闸、hardgate、夹注嵌套子列（切分检查与优化）；wenyi-batch、punct／entity 抽样、ctx-ruling 新字段、书层字对（第三步）；pagekinds-detect、pins-sample、book-check、book-effective（第一步）；册名唯一与书 id 校验（字格永久编号 u）；写库窗口缺省关；安装页版本搭配。截图未重截（界面未变）。 |
| 2026-12-05 | v0.7（0.7.99，用户要求按新流程重写） | 第四步按 4a–4f 新编号；删掉已归档、已迁 guji-agent 的指针页与案例画廊；重画「五步」「第四步循环」图；Home、侧栏、全景、各步总览去掉旧写法。更早的改版记录见 git 历史。 |
