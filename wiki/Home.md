# guji-manager Wiki

> **本 Wiki 对应 guji-manager v0.8**（2026-12-14 按 v0.8.0 整体重改；与 cv v0.11.0 同期）。版本号差了一个 MINOR 说明可能过时，以仓里 [doc/](https://github.com/open-guji/guji-manager/blob/dev/doc/README.md) 为准，并按[维护规矩](版本与Wiki维护)重改。

**guji-manager** 是开源古籍整理流水线的「管家」：新建工作区、登记和取原图、跑批派单、推拉中心库、出线上待审单、收读者投票、冻结发布——一切和外界打交道的事。
识别算法本身（切分、识别、定字）在 [open-guji-cv](https://github.com/open-guji/open-guji-cv)。

![两个仓怎么分工](images/boundary.png)

一句话分界：**会改变识别产物字节的在 cv，其余在 manager**。所以改 manager 不用给 cv 发版，也不会让任何一册的产物过期。`guji` 里整理流程的命令都由 manager 提供，cv 只留识别本身的（`pipeline`／`step`／`status` 等）。命令按五步加前缀，如 `guji pipeline seg check`。

## 经验与案例在哪

踩坑、各书案例和实战经验已搬到 [guji-agent 经验仓](https://github.com/open-guji/guji-agent/tree/main/plugins/guji/knowledge)（Claude 插件 `guji` 自带；终端装插件即可，云端会话克隆即可）。本 Wiki 只保留介绍和教程。

## v0.8 有什么不一样（相对 v0.7）

- **单字决定搬进 `text_decision` 表**（12-12／12-13）：人裁、AI 判字、网站读者票都存这张表，「谁算落定」只在 Worker 一处定；manager 用 `guji decision …` 读写，`guji db push` 不再收新的 events 单字人裁。见 [线上待审单与投票](线上待审单与投票)、[中心库与产物包](中心库与产物包)。
- **网站票按角色落字**：reviewer／editor／admin 的票由 `land-web` 核过后自动落，匿名和 reader 的票留给 editor 确认；落进 book-text 后标 `consumed`。
- **待审原因更细**：新增 C01 管线缺件、X05 读者报错、X06 撤库复核、R04 无参校本·单证据，P01／R01／R02 有细分 `pending_reason_kind`，每个原因写明下一步。见 [待审原因与新书体检](待审原因与新书体检)。
- **任务库**：`job submit-round` 一条命令交整轮、`--manager-pin` 钉执行方版本、整册单跑完自动收轮检查并标 main。见 [任务库与重跑](任务库与重跑)。
- **第三步与出 v0.1（v0.8.222 起 2e 迁至 3d）**：2026-12-30 起取消 2e，2d 出口过判停闸（`--gate-only`）并用 `guji text stage-export` 导出本地暂存，先做完 3a 文意判字（含只重跑 `char_decide` 升后 3a ★main）、3b 标点、3c 专名，再在 **3d** 用 `guji text launch prepare` 一次落 `book-text` v0.1（`char+punct+entity`）并交 4a 发剩余待审上网。见 [第三步](第三步-文意与知识)、[3d 出 v0.1](3d-出v0.1)。
- **册名只有一个**（与 cv v0.11.0 同期）：册名认法只在 cv 一份，交单前查册名并存，书 id 一律硬校验。
- 写库固定分钟窗口缺省关闭，改由写库锁防撞。

## 先看哪页

![五步](images/stages.png)

整理一套书分五步，侧栏按这五步排，`guji` 命令也按这五步加前缀：[第一步 新书启动](第一步-新书启动)（`guji start`）→ [第二步 自动化流程](第二步-自动化流程)（`guji pipeline`）→ [第三步 文意与知识](第三步-文意与知识)（`guji text`）→ [第四步 反馈迭代](第四步-反馈迭代)（`guji feedback`）→ [第五步 排版输出](第五步-排版输出)（`guji output`）。新来的先看 [系统全景](系统全景) 和 [一部书怎么走完](一部书怎么走完)；装环境看 [安装与环境](安装与环境)；查表看 [数据库表一览](数据库表一览)；格号和 u 是什么关系看 [字格永久编号 u 与身份账](字格永久编号u与身份账)。

## Wiki 和 doc/ 的分工

- **Wiki（这里）**：介绍、教程、怎么用、踩过的坑。按步骤分目录，每步一个总览页，下面是各小步的做法。
- **仓里 [doc/](https://github.com/open-guji/guji-manager/blob/dev/doc/README.md)**：规格与事实——每步的输入、输出、命令、出口标准、字段与表结构，尽量简略。

## 维护规矩（重要）

1. 平时出 PATCH 版不要求改 Wiki。
2. **每升一次 MINOR 版，必须整体重改一遍 Wiki**：列出上个 MINOR 以来的全部 PATCH，归纳涉及了哪些功能，逐页对照改、该补的补页、截图该重截的重截，再把本页顶上的「对应 vX.Y」改掉。
3. MINOR 发版的 PR 里写一行「Wiki 已按 vX.Y 重改」才算发完。

细则见 [版本与 Wiki 维护](版本与Wiki维护)。

## 怎么改这个 Wiki

Wiki 源文件在主仓 [`wiki/`](https://github.com/open-guji/guji-manager/blob/dev/wiki) 目录（图在 `wiki/images/`），改完直接推 dev；合进 main 后由 Action `wiki-sync` 自动同步到这里。**不要直接在网页上改 Wiki**，下次同步会被覆盖。
