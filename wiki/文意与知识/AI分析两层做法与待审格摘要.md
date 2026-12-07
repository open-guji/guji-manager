# AI 分析两层做法与待审格摘要（GM3 11-27，sheldon 要求，长期有效）

> **统一提示词模板**：`tools/dianjiao/prompt_ai_analysis.md`（摘要写法＋示例）；浅层判法 `prompt_wenyi.md`。用户反馈的问题记在本页第七节，模板随反馈改。

适用：已出 v0.1 的册，对**剩余待审格**做 AI 分析。判字总口径仍是 [合并判定](文意判字标点专名合并判定) 第八节，摘要存储是第十二节；本页是一份能照着做的完整 guidance。史记己已巳、日曰两组已跑过，可跳过。

## 一、两层分析

| 层 | 做什么 | 联网 | 级别 | 谁进这层 |
|---|---|---|---|---|
| **L2 浅层** | 候选＋前后各 20 字，不给机器字与参校字，盲判；一路正序、一路倒序（独立）；快、便宜 | 否 | `L2` | 全部待审格 |
| **L3 深层** | 只对 L2 判不定的格：整卷取本地／网络对位本，左右各 4–10 字对位取该处用字，再联网查他本、他书引文，配文意下结论 | 是 | `L3` | L2 判不了、中低置信、两路不同字、形近守卫命中 |

要点：
1. **先 L2 后 L3**，L2 过闸放行的不再深判。
2. **深搜做法**：维基文库同书原始 wikitext（如 `index.php?title=史記三家註/卷NNN&action=raw`，不限速；API 的 extracts 会 429）整卷取回，本地对位；对不上再联网。对位本本身用字不稳（如史记三家註己／已混用），**不能单凭它定，必须配文意**，己已巳尤其。
3. **级别别记错**：理由里写了「未联网」的一律记 L2；只有真联网检索并写了 `log` 的才记 L3（QTW 031 册 9 条曾全记成 L3，要改）。级别会影响网页标注，也影响人裁＞AI＞机器的比较。
4. 窗口、提示词版本：沿用 seed_admit 认的（如 `ctx-m1`），**不自造版本名**；换版本不整体重判。

## 一之二、L3 怎么真正取到对位本（QTW 11-27 试跑 313 格没取到出处，GM3 查明）

**搜索可以用，但只当线索，不能拿来定字**：搜索引擎只回链接和一小段摘要，摘要会截断，网上文本里己已巳、日曰这类字常混用，引擎还会自动归一。所以固定走**两步**：①**搜索定位**：用 WebSearch 找这段文字在哪个页面、哪一卷；②**取回全文再对位**：把那一页（或整卷）的完整原文取回本地，按前后文对位确认用字。**只有搜索摘要、没取回全文的，一律仍记 L2。**

**不要用维基文库 API**（`api.php`、extracts、搜索都会 429，同一出口持续限速）；维基文库走下面的整卷 `action=raw`。

**其他网站也一样两步走**：中国哲学书电子化计划（ctext.org）、国学大师、学术论文或数据库的全文页，先搜索定位，再取回含目标句的整页文字对位（WebFetch 或 `curl` 皆可；页面要核对确实是同一版本／同一篇，不是转引或改写）。**检索记录里写来源 URL 和对位结果**（同字／异字／查无／取不到）。

1. **取整卷原始 wikitext**（不限速、一卷一次请求）：`https://zh.wikisource.org/w/index.php?title=<标题 URL 编码>&action=raw`，请求头带普通 User-Agent（如 `Mozilla/5.0 guji-research`），卷与卷之间隔 1 秒。可用 `curl`，或 WebFetch。
2. **标题格式要对，错了回 404**（QTW 多半是标题写错了）：
   - 史记三家註：`史記三家註/卷001`（三位）。
   - 全唐文：`全唐文/卷0300`（**四位**）；`全唐文/卷一`、`卷300`、`卷01` 都 404。每卷页首有 `{{Collection header|previous=…|next=…}}`，可顺着前后卷找。**册号≠卷号**：先从该册书文第一个题名查它在哪卷（按作者目录），再取那一卷。
   - 其他书：先取书名页（`title=<书名>&action=raw`）看目录，再按目录里的子页标题取卷。
3. **对位**：以目标格的前后各 4–10 字在整卷里找（用本地脚本，不要逐格联网），取该处用字；对不上再换前后窗口，仍对不上记「异字／查无」。页内 `{{YL|…}}` 之类模板、`[[…]]` 链接先剥掉再比。
4. **取不到就如实记**：取不到的卷在 `log` 里写「来源｜取不到｜原因（404／429／无此卷）」，这一格**仍记 L2**，不要因为「试了联网」就升 L3。**只有真取到对位本并在 `log` 里写出同字／异字／查无结果，才记 L3**。
5. 对位本里的字也可能是维基文库自己录错或异体写法，**只作旁证，必须配文意**（己已巳尤其）；两个独立来源同字才算强证据。
6. 整卷取回的文件缓存到本机（如 `wk/<书>-卷NNNN.txt`），同册各格共用，别重复请求。

## 二、每格留三层摘要（放行、待审、判不了都要写）

写进中心库表 `ai_notes`（一格一轮一行，键＝册＋u，u 为字格永久编号），出待审单时挂到待审格的 `ai` 对象；网站一句话常显，详情与检索记录折叠。

1. **一句话 `s`**：≤40 字，常显。形如「倾向曰·高；三家註卷15同；现字日」。
2. **详情 `d`**：≤300 字，折叠。文意怎么断句、对位结果、为何这个置信、人审该看什么。别啰嗦。
3. **检索记录 `log`**：每条「来源｜结果（同字／异字／查无／取不到）｜一句说明」，**检索过的都写，包括没查到的**；L2 没检索就留空，网站显示「无检索」。出处链接 ≤5 条。

状态三选一：`released`（已放行）｜`pending`（有倾向没放行）｜`unsure`（判不了）。裁定库里 cv 的 `why` 限 60 字，只放一句话。

**放行格也要带分析**：待审单顶层 `released: [{u, ai}]`（manager `dian_trace.released_list`，ai-team `pending_list.py --released`），用户在网站点放行格也能看到 AI 为什么这么判。

倾向字不在候选里（如己已巳组漏己）时 `ai.out_of_cands=true`，网站会提示；**候选外的字不自动放行**。

## 三、放行口径与 released 状态（已迁 guji-agent）

放行标准（两次独立判断一致且都高置信即放行）、按刻形记字对与纯文意字组的例外、AI 字≠参校字的处理、人要看的字一律走线上待审单、`released` 状态怎么记，都是「怎么用」的经验，已迁到 guji-agent：[AI放行口径与留痕](https://github.com/open-guji/guji-agent/blob/main/plugins/guji/knowledge/3-%E6%96%87%E6%84%8F%E4%B8%8E%E7%9F%A5%E8%AF%86/AI%E6%94%BE%E8%A1%8C%E5%8F%A3%E5%BE%84%E4%B8%8E%E7%95%99%E7%97%95.md)。本页只留命令与字段规格。

涉及的工具仍在本仓：`tools/dianjiao/carve_pairs.py`（`blocked(判出字, 候选, 字对表, 书文现字)`，表路径可用环境变量 `GUJI_CARVE_PAIRS`）、`tools/dianjiao/context_pairs.py`（`load`／`gate_blocked`，名单 `tools/dianjiao/context_pairs/<书>.tsv`，数据目录 `config/groups/pair_attribution.yaml` 写 `attr: context`）。

## 四、和「v0.1 之后不重跑、直接改待审单」接上

用户 11-26 定（全文见 ai-team `domain/GM/GM4/v0.1之后不重跑-直接改待审单-规矩-2026-11-26.md`）：

1. 已出 v0.1 的册默认不整册重跑；要改的格直接更新待审单。
2. AI 放行＝产生裁定事件，`level=ai`，**必须过 seed_admit**，不过闸的不落 book-text；人定的写 `level=human`。
3. 各线处理待审格**只标人裁／AI 裁定事件**，随时、批量、轻量都行；事件进库这格就算完成，网站上不再出现。**`guji feedback collect` 与 `guji db sync` 各线不要自己随时跑，由 GM4 定时批量跑**（落 book-text dev 与推库都归它；book-text dev 照旧每日合 main）。以后 pipeline 重跑读钉，优先级人裁＞AI＞pipeline。
4. 换包用 `guji pipeline … --land-apply`。**manager 要 ≥0.6.43**（ai_notes 表自 0.6.43）再推库。
5. 本流程的摘要（notes）与放行（裁定事件）是两件事：notes 只给人看，不是钉；放行才是钉。

## 五、命令与脚本

```bash
# 1 L2：按字组/按原因类批跑（已落地）
tools/dianjiao/archive/run_groups.py  archive/run_all_pending.py（已存档）  prompt_wenyi.md
# 2 校验与修复（模型会无声归一写法、多/少一字）
tools/dianjiao/check_out.py   repair.py
# 3 写摘要：TSV → feedback/notes/<册>.jsonl
python3 tools/dianjiao/write_notes.py in.tsv <feedback>/notes/<册>.jsonl --level L2|L3 --model <模型> --batch <批名>
#   TSV 列：册 u 格号 AI判 置信 状态 一句话 详情 检索 出处 [候选]；检索多条用「 ; 」分隔，每条「来源|结果|说明」
# 4 推库（由 GM4 定时批量，notes 进 ai_notes）
# notes 文件与裁定事件写好即可；collect／db sync（notes 进 ai_notes、裁定落 book-text）由 GM4 定时批量跑，各线别自己推库
# 确需单独推 notes 先问 GM4（推前先 db pull、--dry-run）
# 5 land（挂卡）
guji audit alt <册>  # 写卡时已并入 notes；land 读同一份卡，再对账即补
```

放行再走 `llm_queue import`／`final-review` ctx-m1 路径（见第八节第 4 条）。

## 六、常见坑与摘要写法（已迁 guji-agent）

L2／L3 级别记错、候选缺己、夹注半格、律数表空白格、对位本用字不稳、推库前升 manager（≥0.6.43），以及「摘要给用户看的写法」和反馈记录，已迁到 guji-agent：[常见坑](https://github.com/open-guji/guji-agent/blob/main/plugins/guji/knowledge/3-%E6%96%87%E6%84%8F%E4%B8%8E%E7%9F%A5%E8%AF%86/%E5%B8%B8%E8%A7%81%E5%9D%91.md)（AI 分析两层做法的坑、AI 摘要写法两节）。写摘要的模板仍是本仓 `tools/dianjiao/prompt_ai_analysis.md`；机器兜底 `dian_trace.plain_zh`／`jargon_hits`、`write_notes.py` 的拦截规则见代码。
