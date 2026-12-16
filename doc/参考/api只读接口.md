# `guji-manager api`：给插件调用的只读 JSON 接口

插件检查参数和权限后调这个接口，不自己写 SQL；读法留在 manager（`guji_manager/api/`）。现只有读操作。

```
guji-manager api <操作> [--input request.json] [--json]
```

`--input -` 从标准输入读；不给就是空参数。输出总是 JSON，`--json` 可写可不写。

## 请求

```json
{"api_version": 1, "params": {"book_id": "<书 ID>", "limit": 20}}
```

两个键都可省；别的顶层键、不认识的参数都报错。UTF-8（带 BOM 也认），不超过 64 KB。参数给 `null` 等于没给。

## 返回

stdout 只有**一个** JSON 对象（一行，纯 ASCII，中文是 `\uXXXX`）；日志走 stderr。

```json
{"api_version": 1, "ok": true, "op": "job_list", "data": {"jobs": []},
 "page": {"limit": 30, "offset": 0, "returned": 0, "has_more": false, "next_offset": null}}
```

```json
{"api_version": 1, "ok": false, "op": "job_list",
 "error": {"code": "credential_missing", "message": "…", "details": {"env": "JOBSDB_TOKEN_RO"}}}
```

- `op`：认出操作之前就失败时是 `null`。
- `page` 只有翻页的操作有。翻页把 `next_offset` 当下一次的 `offset`；`has_more` 为真而 `next_offset` 为空＝到了 `offset` 上限，要用过滤条件缩小范围。`pack_list`、`pending_list` 另有 `total`。按偏移翻页，翻页中途数据变了可能重或漏。
- `api_version`：只加字段、加操作不升。调用方要忽略不认识的字段。

### 错误码与退出码

| 退出码 | 错误码 | 意思 |
|---|---|---|
| 0 | — | 成功 |
| 1 | `internal_error` | 接口内部错误（stderr 只记异常类型名） |
| 2 | `invalid_request` | 命令行或请求文件不合法 |
| 2 | `unknown_operation` | 没有这个操作 |
| 2 | `invalid_params` | 参数不合法（`details.param`，或 `details.unknown`／`allowed`） |
| 3 | `credential_missing` | 缺只读令牌（`details.env`） |
| 3 | `credential_not_readonly` | 令牌角色不是要求的只读角色 |
| 3 | `credential_rejected` | 令牌被拒绝，或变量值不像令牌 |
| 4 | `not_found` | 没有这条任务、这个包，或这册没有 main |
| 5 | `config_error` | 连库配置有问题（含地址不是 https、SQLite 文件打不开） |
| 5 | `dependency_missing` | 这个操作要装 open-guji-cv |
| 5 | `unsupported_backend` | 当前 driver 不支持（任务库非 d1-worker／sqlite；产物包非 Worker） |
| 6 | `upstream_unavailable` | 连不上、429、5xx，可稍后重试 |
| 6 | `upstream_error` | 数据服务回了别的错误，或问不出令牌角色 |

错误信息是代码里写死的文字，不带下游异常原文、地址、路径、令牌，也不回显调用方传的值。

## 只读凭据

| 用哪个库 | 只认这个环境变量 | Worker `/v1/whoami` 须回 |
|---|---|---|
| 中心库、产物包 | `GUJI_DATA_TOKEN_READ` | `role = "read"` |
| 任务库 | `JOBSDB_TOKEN_RO` | `role = "jobsread"` |

- **不回退**：`GUJI_DATA_TOKEN`、`_PROD`、`_EXP`、`JOBSDB_TOKEN` 一概不读。`databases.toml` 里的 `token` 列表对本接口无效，只用它的地址、库名、driver。
- 每次调用先问 `whoami`，角色不对或问不到就拒绝。
- 执行期间凭据类环境变量（名字含 TOKEN、SECRET、PASSWORD、PASSWD、`_KEY`、DSN、AUTH）从进程环境里拿掉，子进程拿不到。
- 连接外面另套只读层：只放 SELECT，产物包只发 GET。查中心库、任务库走 Worker `POST /v1/sql`（查询也是 POST）。
- `driver = "sqlite"`（`GUJI_DATA_SQLITE`，或配置文件里写 `path`）不要令牌，按只读模式打开已有文件。

## 操作

参数的类型、范围、缺省以 `guji-manager api describe --json` 为准。带 `*` 的必填。`limit`／`offset` 括号里是缺省／上限。

| 操作 | 参数 | 需要 |
|---|---|---|
| `describe` | `name` | 无（不连库） |
| `volume_status` | `book_id`、`ws`、`vol`、`stage`、`limit`（50／200）、`offset` | 中心库 |
| `pack_list` | `ws`*、`book`*、`limit`（20／40）、`offset` | 中心库令牌（经 Worker） |
| `pack_get` | `ws`*、`book`*、`label`（缺省 main） | 同上 |
| `pending_stats` | `ws`*、`book_id`*、`vol` | 中心库、open-guji-cv |
| `pending_list` | `ws`*、`book_id`*、`vol`、`reason`、`limit`（50／200）、`offset` | 同上 |
| `job_list` | `status`、`book`、`book_id`、`limit`（30／100）、`offset`（上限 1000） | 任务库 |
| `job_get` | `id`*、`events_limit`（30／200）、`events_offset` | 任务库 |

`ws` 是工作区名，`book` 是 cv 册名（如 `vol01`），`book_id` 是书 ID，`vol` 是纯数字的册号字符串（`01` 与 `001` 同一册）。开头先用 `volume_status` 查到 `ws`、`cv_book`。

### 返回字段（`data` 下）

- `describe`：`operations[]`（`name`、`mode`、`help`、`credential_env`、`requires`、`paginated`、`params`、`returns`）、`errors[]`。
- `volume_status`：`volumes[]`：`book_id`、`vol`、`book_title`、`vol_title`、`ws`、`cv_book`、`stage`、`text_version`、`punct_version`、`entity_version`、`proofing`、`frozen_version`、`cv_version`、`corpus`、`glyph_pin`、`cells_total`、`pending_review`、`human_judged`、`pending_at`、`punct_status`、`updated_at`、`board_main_label`、`board_pack_label`。这是**看板记的值**，可能落后；现行 main 以 `pack_get` 为准，现行待审以 `pending_stats` 为准。
- `pack_list`：`ws`、`book`、`main`（`{at, label}` 或 `null`）、`packs[]`：包字段＋`is_main`、`manifest_ok`（假＝这个包的 manifest 读不出，只有 `label`）。按标签名排序，不按时间。
- `pack_get`：`ws`、`book`、`main`、`pack`：包字段＋`is_main`。
  - 包字段：`label`、`cv_version`、`cv_commit`、`versions`、`created`、`note`、`files`、`steps`、`bytes`、`n_parts`、`pack_sha256`、`digest`、`unchanged_from`、`pure`。不给 R2 键。
- `pending_stats`：`ws`、`book_id`、`total`、`recheck`、`by_reason`（原因码 → 数，没原因码记 `unknown`）、`by_vol[]`（`vol`、`total`、`by_reason`）。口径＝open 条目扣掉已落定的格（同网站）；**不分正文与非正文页**，与 `guji-manager pending-stats` 的「待审」数可能不同。
- `pending_list`：`items[]`：`id`、`ver`、`vol`（三位）、`cell`、`u`、`card`（`why`、`note`、`detail`、`pending_reason` 及其 `_detail`／`_cause`／`_cause_detail`、`conf`、`margin`、`ctx`、`grp`、`prior`、`recheck`、`audience`、`cands`、`alt`、`lib_top`、`ref`、`refc`，有才出；不带单格图 `img`）。按册、页、列、格排。
- `job_list`：`jobs[]`：`id`、`kind`、`book`、`book_id`、`status`、`priority`、`depends_on`、`duplicate_of`、`submitted_by`、`why`、`stage`、`progress`、`attempts`、`max_attempts`、`cancel_requested`、`error`、`run_after`、`created_at`、`started_at`、`finished_at`、`worker`。顺序：在跑、排队，其余新的在前。
- `job_get`：`job`（上面的字段，不含 `worker`，另有 `spec`：只给 `pipeline`、`cv`、`cv_ref`、`steps`、`pages`、`base`、`ws_glob`、`ws_repo`、`manager_min`）、`attempts[]`（`n`、`worker`、`cv_commit`、`started_at`、`heartbeat_at`、`finished_at`、`outcome`、`exit_code`）与 `attempts_total`、`events[]`（`id`、`at`、`stage`、`level`、`msg`、`secs`，**新的在前**）与 `events_page`、`results[]`（`id`、`kind`、`name`、`at`）与 `results_total`。`attempts`、`results` 最多给最近 100 条。不给日志尾巴、主机名、`env`、命令内容。

任务和包里的自由文字，地址换成 `<url>`、IP 换成 `<ip>`；任何返回值里出现本机的凭据值都换成 `***`。

## 调用方注意

- 超时放宽：连不上时查询会退避重试，单次请求超时 45–120 秒，最坏要几分钟。
- 用量：每次调用要问一次 `whoami`；`pack_list` 每个包再读一次 manifest；`pending_*` 每次读全书开着的条目（翻页也是读全再切）。别高频轮询。
- 中心库读哪个分支照连库配置（缺省 main；`GUJI_DATA_BRANCH` 能改）。实验分支上的产物包操作要装 open-guji-cv。

## 加操作

在 `guji_manager/api/ops.py` 的 `OPS` 登记：名字、参数（`P`）、返回字段、要的凭据；取数用现有读函数。不加接受 SQL、表名、R2 键的参数。写操作以后另用写凭据和 `mode = "write"`，不复用本页的只读连接。
