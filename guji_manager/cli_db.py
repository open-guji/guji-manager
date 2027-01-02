"""`guji db`：中心库客户端（GUJI-606/608）。代码在 `open_guji_cv/datastore/`，不进任何 Step 的 code_deps。

写入切换（GUJI-608）后中心库是这些数据唯一的家：册 yaml、人裁事件、台账、批次、人工配置、字形库。
工作区里只留 workspace.yaml（身份）与 `.central.json` 标记；数据在工作区外的数据目录
（`$GUJI_DATA_HOME`，缺省 `~/.guji-data`，下面按 <分支>/<工作区 id>/）。

    guji db init    -w <工作区> [--dry-run]                   # 新开一部书：库里还没有的工作区，数据挪进数据目录，再 db push
    guji db migrate -w <工作区> [--keep-local] [--dry-run]   # 一次性：工作区里的数据挪进数据目录
    guji db pull    -w <工作区> [--force]                     # 中心库 → 数据目录（有新字形库才重建 glyph.db）
    guji db push    -w <工作区> [--dry-run] [--allow-delete] [--approve-voids 指纹]  # 数据目录 → 中心库，先比版本号；会作废人裁的缺省拒推
    guji db sync    -w <工作区> [--dry-run] [--watch 秒] [--no-admit]  # 拉＋合并＋顺带落库＋推；--watch 定时反复做
    guji db status  [-w <工作区>]                             # rev、令牌角色、本地落后几条、没推的文件
    guji db branch  list | create <exp/GUJI-号-说明> [--from-rev N] | indexes <名> | delete <名>
    guji db import  --from exp/<名> -w <工作区> [--events ids.txt] [--to main] [--dry-run]
    guji db diff    -w <工作区> --branch exp/<名> [--against main]   # 实验分支与正式库逐文件比
    guji db where                                            # 各库（中心库、网站收件箱、任务库、目录库）解析出的连法
    guji db history (-w <工作区> | --ws <id>) <文件>… [--tables files,source_files] [--limit N]  # 谁、哪一次改过这个文件（只读，走索引）

连接：databases.toml 的 `[central]`（见 doc/数据库/README.md）；老环境变量 `GUJI_DATA_URL`、`GUJI_DATA_TOKEN`、
`GUJI_DATA_BRANCH`（缺省 main）照旧能盖。
push 写中心库（2026-11-18 起 Cloudflare D1）：经 Worker `/v1/sql`（同一个 `GUJI_DATA_TOKEN`）；新图经 Worker 传正式桶。

实验分支（`--branch exp/GUJI-号-说明` 或 `GUJI_DATA_BRANCH`）：数据目录换成 `$GUJI_DATA_HOME/exp__GUJI-…/<工作区>/`，
glyph.db 与 products 也放进去；pull／push／sync 都对那个分支（D1 上每个实验分支是独立的库，开分支时按工作区从 main 复制），
新图传实验桶。只许 main 与 `exp/*`；ci 只给测试。
"""
from __future__ import annotations
from . import waive as _waive

import json
import os
import sys
from pathlib import Path


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))


def _ws_dir(args) -> Path | None:
    w = getattr(args, "workspace", None) or os.environ.get("GUJI_WORKSPACE")
    return Path(w).expanduser().resolve() if w else None


def _db_path(ws_dir: Path | None) -> Path | None:
    if ws_dir is None:
        return None
    os.environ["GUJI_WORKSPACE"] = str(ws_dir)
    from ._cv import glyph_db_path
    return Path(glyph_db_path())


from ._cv import export_db, glyph_hooks, rebuild_db  # noqa: E402,F401  （旧入口）


# 按分支连中心库挪到了 datastore/connect.py（12-07 拆反指边：cli_glyph 等不再 import CLI 模块）；旧名留着
from .datastore.connect import branch_conn as _pg_conn  # noqa: E402
from .datastore.connect import check_write_branch as _check_write_branch  # noqa: E402
from .datastore.connect import current_branch as _branch  # noqa: E402


def _bucket(branch: str) -> str:
    return "main" if branch == "main" else "exp"


def require_actor(dry_run: bool = False) -> str | None:
    """推库的操作人：``GUJI_ACTOR``，没有就用 ``USER``（``root`` 不算）。都没有就拒推——
    imports.actor 为空查不出谁推的（2026-11-04 殿本账本被清空，近 3 天 91 次推库 actor 为空）。
    干跑不要求。"""
    actor = os.environ.get("GUJI_ACTOR") or os.environ.get("USER") or None
    if actor == "root":
        actor = None
    if not actor and not dry_run:
        raise SystemExit("推中心库要有操作人：设 GUJI_ACTOR=<你的 Project／会话名>（imports.actor 为空，出事查不到是谁推的）")
    return actor


NO_GLYPH_ENV = "GUJI_DB_NO_GLYPH"
WITH_GLYPH_ENV = "GUJI_DB_WITH_GLYPH"


def with_glyph_wanted(flag: bool = False) -> bool:
    """``guji db push`` 要连字形库账本一起推：``--with-glyph`` 或 ``GUJI_DB_WITH_GLYPH=1``。缺省不推
    （2026-11-10 史記推 glyph_pin 时连带导出本机旧 glyph.db，中心库字形库 6,465→3,554；11-02、11-04 同类）。
    ``db sync`` 不受这个影响（它先合进库里的新行再推，且落库后要导出）。"""
    return bool(flag) or os.environ.get(WITH_GLYPH_ENV, "").strip().lower() in {"1", "true", "yes"}


def no_glyph_wanted(flag: bool = False) -> bool:
    """``--no-glyph`` 或环境变量 ``GUJI_DB_NO_GLYPH=1``：这次 push／sync 一概不碰字形库账本。"""
    return bool(flag) or os.environ.get(NO_GLYPH_ENV, "").strip().lower() in {"1", "true", "yes"}


def _glyph_args(ws_dir: Path, no_glyph: bool) -> dict:
    """不碰字形库时：不导出 glyph.db，字形库目录下的文件不推、基准也不动（换单、批量发布等只改待审单的流程用）。"""
    if not no_glyph:
        return {"glyph": glyph_hooks(ws_dir)}
    from .datastore.scope import GS
    return {"glyph": None, "skip_prefixes": (GS,)}


def push_workspace(ws_dir: Path, *, dry_run: bool = False, allow_delete: bool = False,
                   no_glyph: bool = False, with_glyph: bool = False) -> dict:
    """``guji db push`` 的实现（0.6.0 删掉的 ``guji store commit`` 原先在已迁移的工作区上也走这里）。

    缺省不导出本机 glyph.db、字形库账本不推（只推册 yaml／glyph_pin／人裁等）；要推字形库账本显式
    ``with_glyph``（``--with-glyph``／``GUJI_DB_WITH_GLYPH=1``）。``no_glyph`` 优先。"""
    from ._cv import upload_files
    from ._cv import workcopy_push as push
    actor = require_actor(dry_run)
    branch = _branch()
    _check_write_branch(branch)
    with _pg_conn(branch) as conn:
        res = push(conn, ws_dir, actor=actor, dry_run=dry_run, allow_delete=allow_delete,
                   uploader=lambda imgs, ext="png": upload_files(imgs, bucket=_bucket(branch), ext=ext),
                   **_glyph_args(ws_dir, no_glyph_wanted(no_glyph) or not with_glyph_wanted(with_glyph)))
    res["decisions"] = _decisions_push(ws_dir, branch, dry_run)
    if not dry_run and branch == "main":
        # R2 搬 GitHub 的旁路：本机有新的语料／模型清单就推进私有副本仓库；任何失败只警告，不影响 push
        try:
            from .ops import github_mirror
            mirrored = github_mirror.after_push(ws_dir)
            if mirrored:
                res["github_mirror"] = mirrored
        except Exception as e:  # noqa: BLE001
            print(f"⚠️  GitHub 副本同步出错（不影响 push）：{str(e)[:120]}", file=sys.stderr)
    return res


def _decisions_push(ws_dir: Path, branch: str, dry_run: bool) -> dict:
    """本机 decisions/pending（cv 新写的单字决定）→ 中心库 text_decision。失败只记在结果里，不让整次 push 失败（重跑即可，同 id 幂等）。"""
    from . import decisions_sync
    try:
        res = decisions_sync.push_pending(ws_dir, branch=branch, dry_run=dry_run)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        return {"error": f"推决定失败：{e}"}
    if res.get("failed"):
        print(f"⚠️  有 {len(res['failed'])} 个决定文件没推上去（留在 decisions/pending，重跑 guji db push 即可）：{res['failed'][0]['error']}", file=sys.stderr)
    return res


def _decisions_pull(ws_dir: Path, branch: str) -> dict:
    """中心库 text_decision → 本机 decisions/<册>.jsonl（只读缓存，增量）。"""
    from . import decisions_sync
    try:
        return decisions_sync.pull(ws_dir, branch=branch)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        if isinstance(e, ImportError) or "decision_rows" in str(e):
            # 本单钉的 cv 太旧（< 单字决定表那版，没有 core.decision_rows）：它本来就读不到 text_decision，拉了也没用。
            # 不当「拉库失败」：没人裁的册照跑；有人裁的册由执行机准备段的闸（runner._gate_old_cv_decisions：读到 0 条人裁而
            # 决定表里有）拦下并给人话理由，不在这里露出缺模块（12-22 #30517 钉 cv v0.10.57，白白重试两次）
            print("⚠️  本单钉的 cv 太旧，读不到单字人裁（决定表）：跳过拉决定；这册若有人裁，请升 cv 钉到 ≥0.10.68 再交", file=sys.stderr)
            return {"error": "cv_too_old", "skipped": True}
        print(f"⚠️  拉决定失败（cv 读不到最新的单字决定）：{e}", file=sys.stderr)
        # 旧名 GUJI_DECISIONS_STRICT：旧版 runner 进程起新版代码的子进程时会带过来（换版瞬间的混版），按新名认、不停单；
        # 其余值（人手设的）仍报错，提示去掉。其他地方不再给旧名赋值（tests/test_no_assign_retired_env.py 管）
        if os.environ.get("GUJI_DECISIONS_STRICT", "").strip() == "1":
            print("ⓘ 环境里带着旧名 GUJI_DECISIONS_STRICT=1（旧版执行方传的），按 _GUJI_DECISIONS_STRICT 处理", file=sys.stderr)
            os.environ["_GUJI_DECISIONS_STRICT"] = "1"
        else:
            from .retired_env import reject as _rej
            _rej("GUJI_DECISIONS_STRICT", "不用设：执行机由 runner 内部传 _GUJI_DECISIONS_STRICT")
        if os.environ.get("_GUJI_DECISIONS_STRICT") == "1":
            # 执行机（runner 的 env 带它）：拉决定失败＝拉库失败，不许只警告，否则 cv 少读人裁还照跑
            # （12-22 #30289：中心库 CPU 超限，decisions/ 0 个文件）；退出码 1 让准备段失败、单子退回重排
            raise SystemExit(f"拉决定失败（_GUJI_DECISIONS_STRICT=1，按失败处理）：{e}") from None
        return {"error": str(e)}


def only_workspace(action: str, ws_dir: Path, only, *, dry_run: bool = False, force: bool = False,
                   allow_delete: bool = False, bucket: str = "main", src=None, vol=None) -> dict:
    """``guji db pull|push|sync --only <路径>…``：只碰这些路径（``datastore/workcopy_only.py``），不碰字形库、不落库、
    不重建 glyph.db（换包按条目对账，GM4 11-24）。"""
    from ._cv import BlobCache, WorkerSource, upload_files
    from .datastore import workcopy_only as wo
    branch = _branch()
    # 单字决定（text_decision）跟着「feedback/events」走：--only 碰到事件目录、decisions 目录（或没限定）就一并拉／推决定；
    # 只碰 feedback/uid/、feedback/rulings/ 这类别的子目录不拉（12-14：身份账压缩时每次白读 ws 全部决定行，读量收费）
    with_dec = (not only) or any(str(o).startswith(("feedback/events", "feedback/decisions")) or str(o) in ("feedback", "feedback/") for o in only) or bool(vol)
    if action == "pull":
        if vol:
            res = wo.pull_vol(src or WorkerSource(branch=branch), ws_dir, vol, only or (), cache=BlobCache(),
                              bucket=bucket, force=force)
        else:
            res = wo.pull_only(src or WorkerSource(branch=branch), ws_dir, only, cache=BlobCache(), bucket=bucket,
                               force=force)
        if with_dec and isinstance(res, dict):
            res["decisions"] = _decisions_pull(ws_dir, branch)
        return res
    actor = require_actor(dry_run)
    _check_write_branch(branch)
    up = lambda imgs, ext="png": upload_files(imgs, bucket=_bucket(branch), ext=ext)  # noqa: E731
    with _pg_conn(branch) as conn:
        if action == "push":
            res = wo.push_only(conn, ws_dir, only, actor=actor, dry_run=dry_run, allow_delete=allow_delete,
                               uploader=up)
        else:
            res = wo.sync_only(src or WorkerSource(branch=branch), conn, ws_dir, only, actor=actor, cache=BlobCache(),
                               bucket=bucket, uploader=up, dry_run=dry_run)
    if with_dec and isinstance(res, dict):
        res["decisions_push"] = _decisions_push(ws_dir, branch, dry_run)
        if action == "sync" and not dry_run:
            res["decisions_pull"] = _decisions_pull(ws_dir, branch)
    return res


def _build_indexes(src, name: str) -> dict:
    """``POST /v1/branches/indexes {name}``：按 schema 一次补齐实验分支的二级索引（幂等）。旧 Worker 没有这个接口：报一行不抛。"""
    try:
        return src._call("POST", "/v1/branches/indexes", body={"name": name})
    except Exception as e:  # noqa: BLE001
        return {"error": f"补建索引失败（旧 Worker 没有这个接口，或网络错）：{e}；之后可 guji db branch indexes {name} 重跑"}


def _ensure_glyph_pins(ws_dir: Path, res: dict) -> None:
    """拉完以后，各册钉的字形库版本（有快照的）本机没建库就建（GUJI-727）。建不成只记一行，不让拉取失败。"""
    from ._cv import ensure_pins
    try:
        built = [r for r in ensure_pins(ws_dir, log=lambda s: print(s, file=sys.stderr)) if not r.get("reused")]
    except SystemExit as e:
        res["glyph_pins_error"] = str(e)
        return
    if built:
        res["glyph_pins_built"] = [r["pin"] for r in built]


def sync_workspace(ws_dir: Path, *, dry_run: bool = False, src=None, admit: bool = True,
                   no_glyph: bool = False) -> dict:
    """``guji db sync`` 一轮：库里有新改动先合进来（只追加台账两边的新行都留），再推本地的。

    合完之后把还没落库的人裁落进字形库（``feedback/auto_admit.py``，``admit=False`` 或 ``GUJI_AUTO_ADMIT=0`` 关），
    落了就再推一次，结果记在 ``glyph_admit``／``after_admit``。

    ``no_glyph``（或 ``GUJI_DB_NO_GLYPH=1``）：不碰字形库——不导出 glyph.db、字形库账本不推、不落库（换单用）。"""
    from ._cv import BlobCache, WorkerSource
    from ._cv import upload_files
    from ._cv import workcopy_sync as sync
    from .feedback import auto_admit
    actor = require_actor(dry_run)
    branch = _branch()
    _check_write_branch(branch)
    src = src or WorkerSource(branch=branch)
    no_glyph = no_glyph_wanted(no_glyph)
    if no_glyph:
        admit = False

    def once() -> dict:
        with _pg_conn(branch) as conn:
            return sync(src, conn, ws_dir, actor=actor, cache=BlobCache(), dry_run=dry_run,
                        uploader=lambda imgs, ext="png": upload_files(imgs, bucket=_bucket(branch), ext=ext),
                        replay=lambda ids: _reconsume(ws_dir, ids), **_glyph_args(ws_dir, no_glyph))

    res = once()
    res["decisions_push"] = _decisions_push(ws_dir, branch, dry_run)
    if not dry_run:
        res["decisions_pull"] = _decisions_pull(ws_dir, branch)
    if admit and auto_admit.enabled():
        res["glyph_admit"] = _admit_pending(ws_dir, dry_run)
        if not dry_run and auto_admit.touched(res["glyph_admit"]):
            res["after_admit"] = once()
    if not dry_run:
        note = _exclusion_hint(ws_dir)
        if note:
            res["exclusion_reconcile"] = note
            print(note, file=sys.stderr)
    return res


def _exclusion_hint(ws_dir: Path) -> str:
    """只演练：有「更新的人裁字被旧图片格排除压着」的格就提醒一行和要跑的命令，**不改名单**（改名单会让整个工作区 seed_admit 过期，由书线定何时撤）。
    读库失败不影响同步，返回空串。"""
    try:
        os.environ["GUJI_WORKSPACE"] = str(ws_dir)
        from ._cv import exclusions_path, workspace_id
        from .ops import exclusion_reconcile as XR
        ws = workspace_id(ws_dir)
        n = len(XR.run(ws, exclusions_path())["plan"]["retire"])
    except (Exception, SystemExit):        # noqa: BLE001 —— workspace_id 不是工作区时抛 SystemExit
        return ""
    return (f"⚠ 排除名单里有 {n} 格被旧的图片格／非字／破损排除压着，而同格有更新的人裁字（导出会是 □）；"
            f"先演练看清单：guji decision exclusions {ws} -w {ws_dir}；书线定好时机再加 --apply 并 guji db push"
            f"（名单一变本工作区各册 seed_admit 会过期）") if n else ""


# 漏消费报告挪到了 feedback/unconsumed.py（12-07 拆反指边：collect 不再 import CLI 模块）；旧名留着
from .feedback.unconsumed import unconsumed_report, unconsumed_warning  # noqa: E402,F401


def _admit_pending(ws_dir: Path, dry_run: bool) -> dict:
    """本工作区待落库的人裁跑一遍字形库两个消费者（消费者按 ``GUJI_WORKSPACE`` 找 glyph.db、产物与字块缓存）。"""
    from ._cv import feedback_root
    from .feedback.auto_admit import admit_pending
    from ._cv import EventLog
    os.environ["GUJI_WORKSPACE"] = str(ws_dir)
    try:
        return admit_pending(EventLog(feedback_root()), dry_run=dry_run)
    except Exception as e:                  # noqa: BLE001 —— 落库失败不挡同步本身，报出来、下一轮再试
        return {"error": f"{type(e).__name__}: {e}"}


def _carry_relevel(log) -> None:
    """新行认旧号（``payload.relevel_of``）：旧号各消费者已记账的，新号替它记，不重复消费（12-22 史記改记 AI）。"""
    try:
        from .feedback.relevel_consume import carry
        n = carry(log)
        if n:
            print(f"relevel_of 承接记账：{n}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001      承接失败不挡 sync，报出来
        print(f"⚠️ relevel_of 承接记账失败：{type(e).__name__}: {e}", file=sys.stderr)


def _reconsume(ws_dir: Path, ids: set[str]) -> dict:
    """sync 取了库里的字形库后，本地新人裁事件在它上面重新过一遍消费者（只有字形库消费者的记账被删了，别的跳过）。"""
    from ._cv import feedback_root, verdicts_root
    from ._cv import route_and_consume
    from ._cv import EventLog
    from ._cv import RouteTable
    from ._cv import GoldStore
    os.environ["GUJI_WORKSPACE"] = str(ws_dir)          # 消费者（glyph.db、排除名单）都按工作区找路径
    log = EventLog(feedback_root())
    _carry_relevel(log)
    out = route_and_consume(log, table=RouteTable.load(log.root / "routes.yaml"), store=GoldStore(verdicts_root()),
                            event_ids=ids)
    return {"events": len(ids), "results": [str(r) for r in out["results"]], "unrouted": len(out["unrouted"])}


def route_imported(ws_dir: Path, ids: set[str], *, branch: str) -> dict:
    """导回的事件经 Worker 直写进库，没走控制台「写完就 route」（规范 §9 F-7）：拉下来、只对这几条跑消费者、再推。

    本机副本不是 ``branch`` 那个分支的就不跑（消费者要写的是那个分支的工作区），返回里说明，留给那边补跑。"""
    from ._cv import feedback_root, verdicts_root
    from ._cv import route_and_consume
    from ._cv import EventLog
    from ._cv import RouteTable
    from ._cv import GoldStore
    if _branch() != branch:
        return {"skipped": f"本机副本在分支 {_branch()}，事件导进了 {branch}；到 {branch} 的副本上 guji db sync 后 "
                           f"guji events route"}
    pulled = sync_workspace(ws_dir, admit=False)     # 这几条下面连同别的消费者一起跑
    os.environ["GUJI_WORKSPACE"] = str(ws_dir)          # 消费者（glyph.db、排除名单）都按工作区找路径
    log = EventLog(feedback_root())
    _carry_relevel(log)
    out = route_and_consume(log, table=RouteTable.load(log.root / "routes.yaml"), store=GoldStore(verdicts_root()),
                            event_ids=ids)
    pushed = sync_workspace(ws_dir)
    return {"pulled": pulled.get("action"), "results": out["results"], "unrouted": len(out["unrouted"]),
            "pushed": pushed.get("action")}


def _watch(ws_dir: Path, interval: int, dry_run: bool) -> None:
    """定时 sync（替代旧的 guji-glyph-store-sync.timer）。冲突、网络错都只记一行，下一轮再试。"""
    import sys
    import time
    from datetime import datetime

    from ._cv import SyncConflict
    while True:
        at = datetime.now().isoformat(timespec="seconds")
        try:
            res = sync_workspace(ws_dir, dry_run=dry_run)
            admitted = {c: r.get("marked", r.get("events")) for c, r in (res.get("glyph_admit") or {}).items()
                        if isinstance(r, dict)}
            print(json.dumps({"at": at, "action": res["action"], "local": len(res["local_changes"]),
                              "merged": res.get("merged", []), "rev": res.get("rev_remote"),
                              **({"glyph_admit": admitted} if admitted else {})},
                             ensure_ascii=False), flush=True)
        except SyncConflict as e:
            print(json.dumps({"at": at, "conflict": str(e)}, ensure_ascii=False), file=sys.stderr, flush=True)
        except (Exception, SystemExit) as e:  # noqa: BLE001  断网、连库失败、读到一半有人写都下一轮再试
            print(json.dumps({"at": at, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False),
                  file=sys.stderr, flush=True)
        time.sleep(interval)


def _rev_gate_dropped(ws_dir: Path | None) -> dict[str, int]:
    """本地数据目录的人裁事件里，因换图源页表 rev 判据不采信的条数，按册（GUJI-748 §六：不静默丢）。"""
    from ._cv import EventLog
    try:
        from ._cv import data_root
        d = data_root(ws_dir) if ws_dir is not None else None
        log = EventLog(d / "feedback" if d is not None else None)
        for _ in log.iter_all():
            pass
    except Exception:                   # 没设工作区、日志读不了：status 照常出
        return {}
    out: dict[str, int] = {}
    for per_book in log.dropped.values():
        for b, n in per_book.items():
            out[b] = out.get(b, 0) + n
    return out


def _write_lock_guard(ws_dir, action: str, dry_run: bool) -> None:
    """写中心库前读 ai-team 的写库锁（全唐文、殿本；判法在 write_lock.py，与收单逐册闸 scripts/vol_gate.py 一致）。

    12-23 起缺省硬拦（用户线 GM2／CV0 定）：别人持锁且没过期就退出码 75（临时失败，批跑遇到应跳过这本、下次再推，不算失败），
    报错写清谁锁的、锁到几点。持锁人（GUJI_ACTOR 与锁里「谁：」相等或按 - 切首段相等）照推；
    锁写了「至 HH:MM」按时刻过期，没写的按锁文件最后一次提交起 2 小时过期（过期只提醒不拦）。
    状态写法认不出按已锁处理并报原文。放行：--waive lock_waive=<理由> --ticket <号>（记进 ~/.guji/lock_waive.log）；
    --waive lock_skip=<理由> --ticket <号> 仅给自带逐册闸的收单（同样记日志）。读不到锁（没网／没令牌）不拦，只提醒。"""
    if dry_run or action not in ("push", "sync", "settle", "ops"):          # settle＝pending-settle --apply（直连库写，12-28 补上；只干跑不查）
        return
    what = "pending-settle --apply" if action == "settle" else f"db {action}"
    try:
        from . import write_lock as WL
        from ._cv import workspace_id
        wid = ws_dir if isinstance(ws_dir, str) else workspace_id(ws_dir)       # 给字符串＝直接是工作区（书）id（ops 里没有工作区目录的直连库写用）
        try:
            _has_lock = wid in WL.LOCKS
        except (OSError, ValueError) as e:      # 书性质表读不到：不知道这本书有没有写库锁→从严（原写死表下殿本、全唐文会拦；迁移不能让它变成不拦，总管 12-28）
            _w = _waive.reason("lock_waive")
            if _w:
                _log_lock_waive(wid, action, _w, f"书性质表读不到（{type(e).__name__}），写库锁无法判断")
                print(f"⚠️  书性质表读不到（{type(e).__name__}），写库锁无法判断；已放行（理由：{_w}）", file=sys.stderr)
                return
            print(f"✗ 书性质表读不到（{type(e).__name__}: {str(e)[:80]}），不知道这本书有没有写库锁，按已锁处理、本次 {what} 不写中心库。"
                  f"装好 manager 包（config/book_traits.json）后重跑；确需越过：--waive lock_waive=理由 --ticket 号。", file=sys.stderr)
            raise SystemExit(1)
        if not _has_lock:
            return
        text, err = WL.fetch_lock(wid)
        if text is None:
            print(f"⚠️  读不到写库锁（{err}），这次不拦", file=sys.stderr)
            return
        why = WL.locked(text, committed_at=WL.fetch_commit_time(wid)) if text else ""
    except Exception as e:  # noqa: BLE001 — 读不到锁就不拦，不能让检查本身挡住写库
        print(f"⚠️  写库锁检查出错（{type(e).__name__}），这次不拦", file=sys.stderr)
        return
    if not why:
        return
    holder = WL.holder_of(text)
    if WL.is_holder(holder, os.environ.get("GUJI_ACTOR", "")):
        return
    msg = f"写库锁：{why}（持锁：{holder or '未写'}；范围：{wid}）；本次 {what} 会写中心库"
    waive = _waive.reason("lock_waive")
    if waive or _waive.on("lock_skip"):
        _log_lock_waive(wid, action, waive or "--waive lock_skip（收单自带逐册闸）", msg)
        print(f"⚠️  {msg}；已放行（理由：{waive or '收单逐册闸'}）", file=sys.stderr)
        return
    print(f"✗ {msg}。别人持锁，这本书先跳过、等锁解除或过期后再推（退出码 75＝临时失败，不算失败、结果不丢）；"
          f"确需越过：加 --waive lock_waive=理由 --ticket 号 再跑（记日志）。", file=sys.stderr)
    raise SystemExit(75)


def _log_lock_waive(ws: str, action: str, why: str, msg: str) -> None:
    """越过写库锁的记录：~/.guji/lock_waive.log（时间、工作区、动作、操作人、理由、当时锁的状态）。"""
    import datetime as dt
    try:
        p = Path(os.environ.get("GUJI_LOCK_WAIVE_LOG") or Path.home() / ".guji" / "lock_waive.log")
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}\t{ws}\t{action}\t"
                    f"{os.environ.get('GUJI_ACTOR', '?')}\t{why}\t{msg}\n")
    except OSError:
        pass


def _archive_book_cmd(args) -> dict:
    """整本归档的导出与恢复（不删中心库）：db archive-book <目录> --ws <工作区>；db restore-book <目录>。
    目录里放 <表>.jsonl.gz 和 manifest.json；连的库由 --branch／GUJI_DATA_BRANCH 定（本机节点见 doc/数据库/本机节点.md）。"""
    from .datastore import book_archive as ba
    if len(args.args) != 1:
        raise SystemExit(f"db {args.action} 要一个位置参数：存放目录")
    store = ba.DirStore(args.args[0])
    if args.action == "restore-book":
        conn = _pg_conn(args.branch)
        res = ba.restore_book(conn, store, "", commit=getattr(conn, "commit", None))
        if any(v != "ok" for v in res.values()):
            raise SystemExit(f"恢复后核对不符：{ {t: v for t, v in res.items() if v != 'ok'} }")
        return {"restored": len(res), "tables": res}
    if not args.ws or len(args.ws) != 1:
        raise SystemExit("db archive-book 要且只要一个 --ws <工作区 id>")
    conn = _pg_conn(args.branch)
    lenders = ba.borrowers_of(conn, args.ws[0])
    if lenders and not _waive.on("archive_lender_ok"):
        raise SystemExit(f"{args.ws[0]} 还被这些工作区借着字形库：{', '.join(x['ws'] for x in lenders)}。归档删库后它们 db-pull 会报「借到 0 行」。"
                         "先处理借库（改借、或做共享库），确要归档加 --waive archive_lender_ok=<理由> --ticket <号>")
    man = ba.export_book(conn, args.ws[0], store, "")
    bad = {t: v for t, v in ba.verify_archive(store, "").items() if v != "ok"}
    if bad:
        raise SystemExit(f"导出读回核对不符：{bad}")
    res = {"ws": args.ws[0], "rows": {t: m["rows"] for t, m in man.items() if t != "_meta"}, "verified": True, "deleted": False}
    if getattr(args, "repo_dir", None):   # 自动备份进书仓（待审、决定、裁定类表放 archive/central-db-<日期>/，核对哈希后提交，--repo-push 再推）
        res["repo_backup"] = ba.backup_to_repo(args.args[0], args.repo_dir, push=bool(getattr(args, "repo_push", False)))
    return res


def _with_web_sync(res: dict, ws_dir: Path, gitmode, dry_run: bool) -> dict:
    """git 推完再把待审条目新行同步进 D1（网站读）；同步失败不算推送失败，记下来下次 ``db web-sync`` 补。"""
    if dry_run:
        return res
    try:
        res["web_sync"] = gitmode.web_sync(ws_dir, runner=only_workspace, dry_run=dry_run)
    except Exception as e:  # noqa: BLE001
        res["web_sync_error"] = f"{type(e).__name__}: {str(e)[:300]}（git 已推；稍后 guji db web-sync -w … 补同步）"
        print("⚠️ " + res["web_sync_error"], file=sys.stderr)
    return res


def _git_refresh_shared(ws_dir: Path) -> dict:
    """git 模式 pull 之后，借来的共享层（配置组 group-*、底库、PUA 码表、借字形库 glyphlib-*）照旧从中心库拉成只读副本
    （GM 1-01：后汉书／三国志钉了 wenyuange@30，git 模式 pull 没拉 group-wenyuange → product overlay 报 BookConfigError）。
    书没钉任何共享层时什么都不拉、不连库。拉不到（钉了的）→ 报错退出，不当成没组。"""
    from ._cv import BlobCache, WorkerSource
    from .datastore import workcopy as wc
    out: dict = {}
    src = WorkerSource(branch=_branch())
    cache = BlobCache()
    r = wc._refresh_readonly_copies(src, ws_dir, cache=cache, bucket="main")
    bad = {k: v for k, v in r.items() if isinstance(v, str) and v.startswith("失败")}
    if bad:
        raise SystemExit(f"✗ 借来的共享层没拉成：{bad}")
    out.update(r)
    if wc.borrow_entries(ws_dir):
        try:                       # 借字形库只为重建 glyph.db；借库名写旧等问题不拦 pull（D1 模式同样会报），只提示
            out["borrow"] = wc.borrow_stores(src, ws_dir, cache=cache, bucket="main")[1]
        except SystemExit as e:
            print(f"⚠ 借字形库没拉成（不影响 pull）：{e}", file=sys.stderr)
            out["borrow_warning"] = str(e)[:200]
    return {"shared": out} if out else {}


def git_ensure_glyph_db(ws_dir: Path, *, force: bool = False) -> dict:
    """书仓模式 pull 之后：本机 ``output/glyph.db``（被 .gitignore 的派生库）缺失、是空库、或比账本
    ``output/glyph_store/`` 旧（账本树哈希／借库签名与上次重建时不同）就重建。中心库模式的 db pull 顺带做这件事，
    书仓模式原先漏了（01-02 汉书收单干跑「no such table: instances」）。账本有实例而重建后仍是空库 → 报错停下，不当空库继续。
    书没有字形库账本（没有 output/glyph_store）时什么都不做。"""
    import subprocess
    from ._cv import BlobCache, WorkerSource
    from .datastore import workcopy as wc
    from .datastore.scope import GS
    from .ops.central_glyph import glyph_hooks
    ws_dir = Path(ws_dir)
    store = ws_dir / GS.rstrip("/")
    if not store.is_dir():
        return {}
    hooks = glyph_hooks(ws_dir)
    db = Path(hooks.db_path)
    tree = subprocess.run(["git", "-C", str(ws_dir), "rev-parse", f"HEAD:{GS.rstrip('/')}"],
                          capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(ws_dir), "status", "--porcelain", "--", GS],
                                capture_output=True, text=True).stdout.strip())
    extras, bsig = [], []
    if wc.borrow_entries(ws_dir):
        extras, bsig = wc.borrow_stores(WorkerSource(branch=_branch()), ws_dir, cache=BlobCache(), bucket="main")
    stamp = db.with_name(".glyph_db_git_stamp")
    want = f"{tree}{'+dirty' if dirty else ''}|{'|'.join(bsig)}"
    have = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else None
    n = wc._db_instances(db)
    if not force and db.is_file() and n and have == want and not dirty:
        return {"glyph_db": "up_to_date", "instances": n}
    summary = hooks.rebuild(ws_dir, store, db, extras)
    n = wc._db_instances(db)
    inst_ledger = store / "instances"
    has_rows = any(f.stat().st_size > 0 for f in store.rglob("*.jsonl") if f.parent == inst_ledger or f.name == "instances.jsonl")
    if not n and has_rows:
        raise SystemExit(f"✗ 重建 glyph.db 后仍是空库（0 个实例），账本 {store} 有内容：不能当空库继续，停下。")
    stamp.write_text(want, encoding="utf-8")
    return {"glyph_db": "rebuilt", "instances": n, "summary": summary if isinstance(summary, (dict, str)) else str(summary)[:200]}


def git_prepare_workspace(ws_dir: Path) -> dict:
    """书仓克隆好之后、跑流水线之前要补齐的本机派生物，等同书仓模式 ``guji db pull`` 的后半（收单、land-web 不走 db pull，
    01-02 汉书 glyph.db、朱楓林集 feedback/decisions 缺失都是漏了这一步）：借来的共享层只读副本、glyph.db 重建、
    中心库单字决定缓存（text_decision → feedback/decisions，拉不到或拉空而中心库有则报错停下）。"""
    from .datastore import gitmode
    from . import decisions_sync
    ws_dir = Path(ws_dir)
    # Actions 的收单／land-web 步骤只给 GUJI_DATA_TOKEN_PROD（读令牌 GUJI_DATA_TOKEN_READ 可选），库客户端认 GUJI_DATA_TOKEN：
    # 进程内临时补上，用完还原（不打印、不落盘）
    old = os.environ.get("GUJI_DATA_TOKEN")
    if not old:
        alt = os.environ.get("GUJI_DATA_TOKEN_READ") or os.environ.get("GUJI_DATA_TOKEN_PROD")
        if alt:
            os.environ["GUJI_DATA_TOKEN"] = alt
    try:
        res = dict(_git_refresh_shared(ws_dir))
        res["glyph"] = git_ensure_glyph_db(ws_dir)
        gitmode.ignore_decisions(ws_dir)
        res["decisions"] = _decisions_pull(ws_dir, _branch())
        if res["decisions"].get("error") and not res["decisions"].get("skipped"):
            raise gitmode.GitModeError(f"拉单字决定失败，书仓里的人裁不全，停下：{res['decisions']['error']}")
        decisions_sync.require_decisions(ws_dir, branch=_branch())
        return res
    finally:
        if not old:
            os.environ.pop("GUJI_DATA_TOKEN", None)

#: 跨书共享库（仍放中心库，01-02 Sheldon 还没定搬不搬）：这些工作区的 db push／sync 照旧
SHARED_WS_PREFIXES = ("glyphlib-", "group-", "corpus-base", "pua-")


def _refuse_d1_book(ws_dir: Path, action: str) -> None:
    """书数据只走书仓（01-02 Sheldon）：中心库模式的书（有 .central.json、不是跨书共享库）不再往中心库推。"""
    import json as _j
    f = Path(ws_dir) / ".central.json"
    if not f.is_file():
        return
    try:
        ws = str(_j.loads(f.read_text(encoding="utf-8")).get("ws") or "")
    except (OSError, ValueError):
        return
    if ws and not ws.startswith(SHARED_WS_PREFIXES):
        raise SystemExit(f"db {action}：{ws} 的书数据现在只走书仓，不再推中心库。先 `guji db to-git -w {ws_dir}`（把它迁成书仓），"
                         "再在书仓里 git commit／push；已迁的书请 clone 书仓（guji-workspace 组织）。")


def _refuse_new_d1_book(ws_dir: Path) -> None:
    """新书一律书仓为真源（01-02）：workspace.yaml 不是 ``storage: git`` 且不是跨书共享库，不许 ``db init`` 建中心库模式的书。"""
    import re as _re
    from .datastore import gitmode
    try:
        txt = (Path(ws_dir) / "workspace.yaml").read_text(encoding="utf-8")
    except OSError:
        return
    if gitmode.is_git_mode(ws_dir):
        return
    m = _re.search(r"^id:\s*(\S+)", txt, _re.M)
    if m and not m.group(1).startswith(SHARED_WS_PREFIXES):
        raise SystemExit(f"db init：{m.group(1)} 不是跨书共享库，新书一律书仓为真源：在 workspace.yaml 顶格加一行 `storage: git`，"
                         "建书仓（guji-workspace 组织）提交推送，再 `guji db git-register`；不再往中心库建书。")


def _git_mode_cmd(args, ws_dir: Path, gitmode) -> dict:
    """git 模式（workspace.yaml 有 ``storage: git``）：pull／push／sync／status 走书仓。"""
    if args.action in ("push", "sync"):
        _write_lock_guard(ws_dir, args.action, args.dry_run)      # 写库锁（全唐文、殿本）git 模式也要认
    only = list(args.only) if getattr(args, "only", None) else None
    try:
        if args.action == "pull":
            res = gitmode.pull(ws_dir)
            res.update(_git_refresh_shared(ws_dir))
            res["glyph"] = git_ensure_glyph_db(ws_dir)        # 派生的 glyph.db 按账本重建（缺／空／旧）；缺库不当空库继续
            if not only:        # 单字决定在 D1 text_decision：拉成本机 decisions/ 缓存（不进 git）
                gitmode.ignore_decisions(ws_dir)
                res["decisions"] = _decisions_pull(ws_dir, _branch())
                if res["decisions"].get("error") and not res["decisions"].get("skipped"):
                    raise gitmode.GitModeError(f"拉单字决定失败，书仓里的人裁不全，停下：{res['decisions']['error']}")
                from . import decisions_sync
                decisions_sync.require_decisions(ws_dir, branch=_branch())
            return res
        if args.action == "push":
            res = _with_web_sync(gitmode.push(ws_dir, dry_run=args.dry_run, only=only), ws_dir, gitmode, args.dry_run)
            res["decisions"] = _decisions_push(ws_dir, _branch(), args.dry_run)
            return res
        if args.action == "sync":
            res = gitmode.sync(ws_dir, dry_run=args.dry_run) if not only else {"pull": gitmode.pull(ws_dir), "push": gitmode.push(ws_dir, dry_run=args.dry_run, only=only)}
            if not args.dry_run:
                res["shared"] = _git_refresh_shared(ws_dir)
                res["glyph"] = git_ensure_glyph_db(ws_dir)
            res["push"] = _with_web_sync(res["push"], ws_dir, gitmode, args.dry_run)
            res["decisions"] = {"pull": _decisions_pull(ws_dir, _branch()) if not only else None, "push": _decisions_push(ws_dir, _branch(), args.dry_run)}
            return res
        return gitmode.status(ws_dir)
    except gitmode.GitModeError as e:
        raise SystemExit(f"✗ {e}")


def _to_git_cmd(args, ws_dir: Path | None) -> dict:
    """``guji db to-git -w <工作区仓>``：D1 模式 → git 模式（拉全、核对、搬进仓、改 yaml；不提交不推送）。"""
    if ws_dir is None:
        raise SystemExit("db to-git 要 -w <工作区仓>")
    from ._cv import BlobCache, WorkerSource, central_data_dir, workspace_id, workcopy_pull as pull
    from .datastore import gitmode
    if gitmode.is_git_mode(ws_dir):
        raise SystemExit("✗ 已经是 git 模式")
    if args.dry_run:
        return {"dry_run": True, "note": "会 pull 全部数据后搬进仓、改 workspace.yaml；--dry-run 不动任何东西"}
    ws_id = workspace_id(ws_dir)
    src = WorkerSource(branch=args.branch)
    res = pull(src, ws_dir, cache=BlobCache(), bucket=args.bucket, force=args.force, glyph=None,
               exclude=("feedback/lists/proofing/",))
    try:
        out = gitmode.migrate_from_data_dir(ws_dir, central_data_dir(ws_id, _branch()))
    except gitmode.GitModeError as e:
        raise SystemExit(f"✗ {e}")
    out["rev"] = res.get("snapshot_rev") or res.get("rev")
    out["next"] = "git add -A && git commit && git push；之后 db pull/push 走 git"
    return out


def cmd_db(args) -> None:
    if args.action == "where":
        from . import dbconfig
        _print(dbconfig.describe())
        return
    if args.action == "history":
        _print(history_cmd(args))
        return
    if args.action in ("archive-book", "restore-book"):
        _print(_archive_book_cmd(args))
        return
    if args.args and args.action in ("pull", "push", "sync", "status", "diff", "migrate", "init", "verify"):
        # 多出的位置参数原先被静默吞掉：`--only A B C`（老写法只认 A）时 B、C 没推也不报（11-26 全唐文救回人裁漏推）
        raise SystemExit(f"db {args.action} 不收这些参数：{args.args[:3]}（路径请放在 --only 后）")
    from ._cv import BlobCache, WorkerSource
    ws_dir = _ws_dir(args)
    need_ws = {"pull", "push", "sync", "migrate", "import", "init"}
    if args.action in need_ws | {"diff"} and ws_dir is None:
        raise SystemExit(f"db {args.action} 要 -w <工作区>（或 GUJI_WORKSPACE）")
    if args.action in ("pull", "push", "sync", "status") and ws_dir is not None:
        from .datastore import gitmode
        if gitmode.is_git_mode(ws_dir):
            _print(_git_mode_cmd(args, ws_dir, gitmode))
            return
    if args.action in ("push", "sync") and ws_dir is not None and not (getattr(args, "branch", None) or os.environ.get("GUJI_DATA_BRANCH")):
        _refuse_d1_book(ws_dir, args.action)     # 实验分支（--branch／GUJI_DATA_BRANCH）不算正式库，照旧
    if args.action == "to-git":
        _print(_to_git_cmd(args, ws_dir))
        return
    if args.action == "git-register":
        # 把工作区登记成「书仓为真源」：Worker 对它的事件／整文件写口回 409 git_storage（待审条目文件除外）。写 main 库，要主令牌
        from .datastore import gitmode
        from .datastore.d1conn import HttpBackend
        from ._cv import workspace_id
        if ws_dir is None or not gitmode.is_git_mode(ws_dir):
            raise SystemExit("db git-register 只用于 git 模式的工作区（先 db to-git 并把仓推上去）")
        ws_id = workspace_id(ws_dir)
        if args.dry_run:
            _print({"dry_run": True, "would_register": ws_id})
            return
        _write_lock_guard(ws_dir, "ops", args.dry_run)
        # 登记前核：书仓 HEAD 里要有中心库 source_files 登记的每个文件且 sha 一致；登记后 D1 旧行就可能被清，少了就找不回（汉书 01-01）
        from .datastore.d1conn import connect as _connect
        _c = _connect(_branch())
        _rows = []
        for _t in ("source_files", "corpus_files", "anchor_patches_meta"):       # 都是按路径＋sha256 登记的整文件表
            _rows += [(r[0], r[1], _t if _t != "source_files" else (r[2] if len(r) > 2 else _t)) for r in _c.execute(
                f"SELECT src_path, sha256{', tbl' if _t == 'source_files' else ''} FROM {_t} WHERE ws = ?", (ws_id,)).fetchall()]
        _ref = gitmode.remote_ref(ws_dir)
        _bad = gitmode.check_repo_vs_d1(ws_dir, _rows, _ref) if _ref else ["书仓没有远端分支（先 git push 上去再登记）"]
        if _bad and not _waive.on("gitreg_check_ok"):
            raise SystemExit("✗ 书仓远端和中心库登记对不上，不登记 git_ws（登记后 D1 旧行可能被清，补不回来）：\n  " + "\n  ".join(_bad)
                             + "\n先把缺的文件提交并推到远端（检查 .gitignore），再重跑；确需越过：--waive gitreg_check_ok=<理由> --ticket <号>")
        b = HttpBackend(branch=_branch())
        b.batch([("INSERT OR REPLACE INTO db_meta (key, value) VALUES (?, ?)", [f"git_ws:{ws_id}", "1"])], None)
        _print({"registered": ws_id, "key": f"git_ws:{ws_id}"})
        return
    if args.action == "web-sync":
        from .datastore import gitmode
        if ws_dir is None or not gitmode.is_git_mode(ws_dir):
            raise SystemExit("db web-sync 只用于 git 模式的工作区（-w <仓>，workspace.yaml 有 storage: git）")
        _write_lock_guard(ws_dir, "push", args.dry_run)
        try:
            _print(gitmode.web_sync(ws_dir, runner=only_workspace, only=args.only, dry_run=args.dry_run))
        except gitmode.GitModeError as e:
            raise SystemExit(f"✗ {e}")
        return
    if getattr(args, "approve_voids", None):
        os.environ["GUJI_APPROVE_VOIDS"] = args.approve_voids.strip()
    if getattr(args, "allow_delete", False) and not args.dry_run and args.action in ("push", "sync"):
        from .hard_delete import HardDeleteRefused, record_text
        try:                       # 真删库里的文件／台账行：要删单号和批准出处，连同操作人一起记进 imports.actor（CV0 12-25）
            rec = record_text("db push --allow-delete", args.delete_ticket, args.delete_approval)
        except HardDeleteRefused as e:
            raise SystemExit(f"✗ {e}（--delete-ticket 删单号、--delete-approval 批准出处）")
        os.environ["GUJI_ACTOR"] = f"{os.environ.get('GUJI_ACTOR') or os.environ.get('USER') or '?'}｜{rec}"[:300]
    if args.branch and args.action not in ("branch", "import"):
        # --branch 等于设 GUJI_DATA_BRANCH：数据目录、glyph.db、products、连库都跟着换（core.workspace.central_marker）
        os.environ["GUJI_DATA_BRANCH"] = args.branch

    if args.dry_run and args.action in ("pull", "branch"):
        # 这两个动作不支持干跑，收了 --dry-run 却照做会让人以为没动（12-23 decision push 同类事故）
        raise SystemExit(f"db {args.action} 不支持 --dry-run（支持的：init、migrate、push、sync、import）")
    _write_lock_guard(ws_dir, args.action, args.dry_run)
    if args.vol and args.action != "pull":
        raise SystemExit("--vol 只用于 pull")
    if (args.only or args.vol) and args.action in ("pull", "push", "sync"):
        _print(only_workspace(args.action, ws_dir, args.only, dry_run=args.dry_run, force=args.force,
                              allow_delete=args.allow_delete, bucket=args.bucket, vol=args.vol))
        return
    if args.only and args.action != "verify":
        raise SystemExit("--only 只用于 pull／push／sync／verify")

    if args.action == "push":
        res = push_workspace(ws_dir, dry_run=args.dry_run, allow_delete=args.allow_delete,
                             no_glyph=args.no_glyph, with_glyph=args.with_glyph)
        _print(res)
        if with_glyph_wanted(args.with_glyph) and not args.no_glyph and not args.dry_run and not res.get("glyph_exported"):
            print("⚠️  --with-glyph 但没导出字形库账本：本机 glyph.db 与上次记录的指纹一致（没有变化），字形库表没推。"
                  "要确认写进了中心库，请从中心库读回，别读本机工作区。", file=sys.stderr)
        return

    if args.action == "sync":
        if args.watch:
            _watch(ws_dir, args.watch, args.dry_run)
        res = sync_workspace(ws_dir, dry_run=args.dry_run, admit=not args.no_admit, no_glyph=args.no_glyph)
        if not args.dry_run:
            _ensure_glyph_pins(ws_dir, res)
        _print(res)
        left = {c: r.get("left") for c, r in (res.get("glyph_admit") or {}).items() if isinstance(r, dict) and r.get("left")}
        if left:
            print(f"⚠️  还有人裁没落进字形库（多为本机没有那一页的产物和字块缓存）：{json.dumps(left, ensure_ascii=False)}"
                  "——到有产物的机器上 guji db sync，或交 CV3 扫尾", file=sys.stderr)
        warn = unconsumed_warning(ws_dir)
        if warn:
            print(warn, file=sys.stderr)
        return

    src = WorkerSource(branch=args.branch)

    if args.action == "verify":
        from ._cv import workspace_id
        from .datastore.workcopy import verify_workspace
        wss = list(args.ws or ()) or ([workspace_id(ws_dir)] if ws_dir is not None else [])
        if len(wss) != 1:
            raise SystemExit("db verify 要且只要一个工作区：-w <工作区> 或 --ws <工作区 id>")
        res = verify_workspace(src, wss[0], tuple(args.only) if args.only else None)
        _print(res)
        if res["mismatch"]:
            if res["moved"]:
                print("⚠️  读的过程中有人写过这个工作区，对不上的结果不作数，稍后重跑", file=sys.stderr)
            raise SystemExit(1)
        return

    if args.action == "diff":
        from ._cv import diff_branches, workspace_id
        if src.branch == args.against:
            raise SystemExit("db diff 要 --branch exp/<名>（与 --against 不同的分支）")
        other = WorkerSource(token=src.token, branch=args.against)
        _print(diff_branches(src, other, workspace_id(ws_dir), show=args.show))
        return

    if args.action == "status":
        from ._cv import pull_status as status
        res = status(src, ws_dir)
        dropped = _rev_gate_dropped(ws_dir)
        if dropped:
            res["rev_gate_dropped"] = dropped
            print(f"⚠️  本地人裁事件里有 {sum(dropped.values())} 条因页表 rev 不符不采信（换图源前的旧页号）："
                  f"{json.dumps(dropped, ensure_ascii=False)}", file=sys.stderr)
        _print(res)
        return

    if args.action == "pull":
        from ._cv import workcopy_pull as pull, pull_exclude
        res = pull(src, ws_dir, cache=BlobCache(), bucket=args.bucket, force=args.force,
                   glyph=None if args.no_rebuild else glyph_hooks(ws_dir), exclude=pull_exclude(args.exclude or ()),
                   repair_gaps=args.repair_gaps)
        res["worker_requests"] = src.requests
        if not args.no_rebuild:
            _ensure_glyph_pins(ws_dir, res)
        res["decisions"] = _decisions_pull(ws_dir, _branch())
        _print(res)
        return

    if args.action == "init":
        _refuse_new_d1_book(ws_dir)
        from ._cv import workcopy_init as init
        res = init(src, ws_dir, dry_run=args.dry_run)
        if not args.dry_run:
            print(f"✓ {res['ws']}：{res['pending']} 个文件待推；接着 guji db push -w {ws_dir}（要正式令牌）", file=sys.stderr)
        _print(res)
        return

    if args.action == "migrate":
        from ._cv import workcopy_migrate as migrate
        res = migrate(src, ws_dir, cache=BlobCache(), bucket=args.bucket, keep_local=args.keep_local,
                      dry_run=args.dry_run, glyph=glyph_hooks(ws_dir))
        res["worker_requests"] = src.requests
        _print(res)
        return

    if args.action == "branch":
        op = args.args[0] if args.args else "list"
        if op == "list":
            _print(src.branches())
        elif op == "local-copy":
            # 把工作区从 main 复制进「本机节点」（worker/local/serve.mjs 起的本机 Worker＋SQLite，写入不计费）
            wss = list(args.ws or [])
            if ws_dir is not None:
                from ._cv import workspace_id
                wss.append(workspace_id(ws_dir))
            if not wss:
                raise SystemExit("用法：guji db branch local-copy --ws <工作区 id>…（或 -w 工作区；还要带上它依赖的 corpus-base、group-*、字形库）")
            import os as _os
            from .datastore.branchcopy import copy_workspaces
            from .datastore.d1conn import Conn, HttpBackend
            url = _os.environ.get("GUJI_LOCAL_URL", "http://127.0.0.1:8787")
            tok = _os.environ.get("GUJI_LOCAL_TOKEN")
            if not tok:
                raise SystemExit("要设 GUJI_LOCAL_TOKEN（和 serve.mjs 用的是同一串）")
            with _pg_conn("main") as main:
                dst = Conn(HttpBackend("main", base=url, token=tok), "main")
                _print({"local": url, "copied": copy_workspaces(main, dst, sorted(set(wss)), with_changes=args.with_changes)})
        elif op == "create" and len(args.args) == 2:
            from .datastore.branchcopy import check_branch_name
            check_branch_name(args.args[1])
            from .retired_env import reject as _reject_env
            _reject_env("GUJI_ALLOW_REMOTE_EXP", "命令行 --remote（要建线上实验分支才加）")
            if not args.remote:
                # 12-19 用户定：实验写入一律走本地（线上实验库每写 1 行计费，11-18 以来实验占总写入近一半）
                raise SystemExit("实验默认走本机节点，不再建线上实验分支：\n"
                                 "  1) 起本机节点：guji-workspace-data/worker 里 node local/serve.mjs（见 doc/数据库/本机节点.md）\n"
                                 "  2) guji db branch local-copy --ws <工作区> --ws corpus-base …（把工作区复制进本机）\n"
                                 "  3) export GUJI_DATA_URL=http://127.0.0.1:8787 GUJI_DATA_TOKEN=$GUJI_LOCAL_TOKEN 后照常 guji db pull／sync\n"
                                 "确实要线上实验库（别的会话要读它等）：加 --remote，复制超 200 万行还要 --yes-cost")
            if args.reuse:                      # 已有分支只补差异（不新建）
                from ._cv import workspace_id
                wss = list(args.ws or [])
                if ws_dir is not None:
                    wss.append(workspace_id(ws_dir))
                if not wss:
                    raise SystemExit("--reuse 要同时给 --ws／-w（和第一次复制时一样的工作区）")
                from .datastore.branchcopy import copy_workspaces
                with _pg_conn("main") as main, _pg_conn(args.args[1]) as exp:
                    _print({"reused": args.args[1],
                            "copied": copy_workspaces(main, exp, sorted(set(wss)), reuse=True)})
                return
            # D1：新分支是空库，按工作区从 main 复制（-w 的工作区，加上 --ws 给的）
            wss = list(args.ws or [])
            if ws_dir is not None:
                from ._cv import workspace_id
                wss.append(workspace_id(ws_dir))
            if wss and not args.yes_cost:
                # 12-19：实验写入一律优先本机（guji db branch local-copy）；远程分支复制要写这么多行，超线先停
                from .datastore.branchcopy import REMOTE_COPY_MAX_ROWS, estimate_copy_rows
                with _pg_conn("main") as _m:
                    est = estimate_copy_rows(_m, sorted(set(wss)), with_changes=args.with_changes)
                total = sum(est.values())
                print(f"预计复制 {total} 行到远程实验库（D1 每写 1 行计费，约 ${total / 1e6:.2f}，索引另算）；"
                      "实验请优先用本机节点：guji db branch local-copy（见 doc/数据库/本机节点.md）", file=sys.stderr)
                if total > REMOTE_COPY_MAX_ROWS:
                    raise SystemExit(f"超过 {REMOTE_COPY_MAX_ROWS} 行，拒绝建远程实验库；确认要花这笔写入费请加 --yes-cost，"
                                     "或改用本机节点。各表行数：" + json.dumps(est, ensure_ascii=False))
            # 要复制数据：建库带 indexes:false（新 Worker 只建表不建二级索引），灌完再一次补建（D1 写入计费，CV0 12-06）；
            # 旧 Worker 忽略这个字段、返回里没有 indexes，就当没这回事
            body = {"name": args.args[1], **({"from_rev": int(args.from_rev)} if args.from_rev is not None else {}),
                    **({"indexes": False} if wss else {})}
            res = src._call("POST", "/v1/branches", body=body) if wss else src.create_branch(args.args[1], from_rev=args.from_rev)
            if wss and res.get("empty"):
                from .datastore.branchcopy import copy_workspaces
                with _pg_conn("main") as main, _pg_conn(args.args[1]) as exp:
                    res["copied"] = copy_workspaces(main, exp, sorted(set(wss)), with_changes=args.with_changes)
                if "indexes" in res:                       # 新 Worker：缺省不补建（索引写入是 D1 计费大头，CV0 12-07）；--with-indexes 才补
                    if args.with_indexes:
                        res["indexes_built"] = _build_indexes(src, args.args[1])
                    else:
                        res["indexes_hint"] = ("没建二级索引（缺省）。要整套：guji db branch indexes <名>；"
                                               "只要某条：经 /v1/sql 发 CREATE INDEX IF NOT EXISTS …，见 doc/数据库/中心库.md「实验分支」")
            elif res.get("empty"):
                res["hint"] = "新分支是空库：加 -w <工作区> 或 --ws <工作区 id> 从 main 复制数据（--ws 可重复，如 --ws 99k3i35yww --ws corpus-base）"
            elif wss:
                # 已有的分支不补复制：分支上自己推过的 rev／import_id 会和 main 撞号。要多带工作区就删了重开，一次给齐 --ws。
                res["hint"] = ("分支不是空库，没复制 --ws 的工作区；要多带工作区请 branch delete 后重开，"
                               "一次给齐（--ws 可重复）")
            _print(res)
        elif op == "indexes" and len(args.args) == 2:       # 补建二级索引（可重跑；旧 Worker 没这接口）
            _print(_build_indexes(src, args.args[1]))
        elif op == "delete" and len(args.args) == 2:
            _print(src.delete_branch(args.args[1]))
        else:
            raise SystemExit("用法：guji db branch list | create <exp/GUJI-号-说明> [--ws <工作区 id>]...（--ws 可重复，一次带多个工作区）"
                             " [--with-changes] [--with-indexes] | create <已有分支> --ws … --reuse | delete <名>")
        return

    if args.action == "import":
        if not args.from_branch:
            raise SystemExit("db import 要 --from exp/<名>")
        from ._cv import import_events, workspace_id
        ids = None
        if args.events:
            ids = {x.strip() for x in Path(args.events).read_text(encoding="utf-8").splitlines()
                   if x.strip() and not x.startswith("#")}
        src_from = WorkerSource(token=src.token, branch=args.from_branch)
        res = import_events(src_from, src, workspace_id(ws_dir), ids, dst_branch=args.to, dry_run=args.dry_run)
        if not args.dry_run and res["ids"] and not args.no_route:
            res["route"] = route_imported(ws_dir, set(res["ids"]), branch=args.to)
        res.pop("ids")
        _print(res)
        return


def history_cmd(args) -> dict:
    """``guji db history``：文件改动记录（只读；见 datastore/history.py）。"""
    from .datastore.history import DEFAULT_TABLES, file_history
    wss = list(args.ws or [])
    ws_dir = _ws_dir(args)
    if ws_dir is not None:
        from ._cv import workspace_id
        wss.append(workspace_id(ws_dir))
    wss = sorted(set(wss))
    if len(wss) != 1:
        raise SystemExit("db history 要且只要一个工作区：-w <工作区> 或 --ws <工作区 id>（如 siku-zongmu）")
    tables = tuple(t.strip() for t in args.tables.split(",") if t.strip()) if args.tables else DEFAULT_TABLES
    with _pg_conn(args.branch) as conn:
        return file_history(conn, wss[0], list(args.args), tables=tables, limit=args.limit)


def add_parser(sub) -> None:
    p = sub.add_parser("db", help="中心库：init / migrate / pull / push / status / branch / import（GUJI-606/608）；verify 只读核对库里的文件拼不拼得回；where 看各库连到哪")
    p.add_argument("action", choices=["status", "init", "migrate", "pull", "push", "sync", "branch", "import", "diff", "where", "history", "verify", "archive-book", "restore-book", "to-git", "web-sync", "git-register"])
    p.add_argument("args", nargs="*", help="branch 的子命令与分支名；history 的文件路径")
    p.add_argument("-w", "--workspace", default=None, help="工作区仓根（含 workspace.yaml）；不给读 GUJI_WORKSPACE")
    p.add_argument("--branch", default=None,
                   help="读写哪个分支（缺省 GUJI_DATA_BRANCH 或 main）；exp/* 时数据目录、glyph.db、products 换到该分支自己的")
    p.add_argument("--against", default="main", help="diff：和哪个分支比（缺省 main）")
    p.add_argument("--show", type=int, default=20, help="diff：每类最多列几个路径")
    p.add_argument("--repair-gaps", action="store_true",
                   help="pull：库里某逐行文件缺了几行（旧 push 把同主键重复行覆盖丢了）、还原后 sha 对不上时，按库里现有的行还原并列在 "
                        "repaired；之后 db push 会把修好的文件推回去（史記 anchors/04.jsonl，2026-11-10）")
    p.add_argument("--only", action="extend", nargs="+", default=None, metavar="路径",
                   help="pull/push/sync/verify：只碰这些路径（一个 --only 后可跟多个，也可多次；目录以 / 结尾，否则是单个文件），范围外库里本机都不动，"
                        "不碰字形库、不重建 glyph.db（例 feedback/lists/pending/<书>/001.items.jsonl）")
    p.add_argument("--vol", action="extend", nargs="+", default=None, metavar="册",
                   help="pull：只拉这几册的数据（册 yaml、uid／notes／anchors／wenyi、待审条目、锚图；轻量单册模式，"
                        "不碰字形库、不重建 glyph.db，范围外本机不动）。事件／裁定按批名存、不分册，要的另加 --only")
    p.add_argument("--no-rebuild", action="store_true", help="pull：不重建 glyph.db")
    p.add_argument("--force", action="store_true", help="pull：丢掉本地没推的改动")
    p.add_argument("--exclude", action="append", default=None, metavar="前缀",
                   help="pull：这个路径前缀下的文件不拉（可多次；`run` = 只跑 pipeline 用不着的那组，"
                        "现为 feedback/lists/proofing/）。也读 GUJI_PULL_EXCLUDE（逗号分隔）。"
                        "这样拉的是部分副本，之后 push／sync 拒绝")
    p.add_argument("--bucket", choices=["main", "exp"], default="main", help="pull/migrate：图从哪个桶拉")
    p.add_argument("--keep-local", action="store_true",
                   help="migrate：工作区里与库不一致的文件以本地为准，迁完成为待推改动")
    p.add_argument("--allow-delete", action="store_true",
                   help="push：允许删库里的文件、只追加台账里的行（确认是真删）")
    p.add_argument("--delete-ticket", default=None, help="--allow-delete 必给：删单号（记进推库操作者，不写会员号）")
    p.add_argument("--delete-approval", default=None, help="--allow-delete 必给：批准出处（谁在哪里同意删）")
    p.add_argument("--approve-voids", default=None, metavar="指纹",
                   help="push／sync：这次推库会作废人裁（stale_verdicts.tsv 新增行）时缺省拒推；先 --dry-run 演练看 "
                        "voids 清单，用户点头后带演练报出的 voids.fingerprint 实推（等于设 GUJI_APPROVE_VOIDS）")
    p.add_argument("--with-changes", action="store_true",
                   help="branch create：连 changes 历史一起复制（缺省不带：D1 写入计费，殿本约 26 万行；本机副本遇占位记录会整拉）")
    p.add_argument("--remote", action="store_true",
                   help="branch create：真要建线上（D1）实验分支才加；缺省拒绝，实验请用本机节点（branch local-copy，doc/数据库/本机节点.md）。也可设 GUJI_ALLOW_REMOTE_EXP=1")
    p.add_argument("--yes-cost", action="store_true",
                   help="branch create：要复制的行数超过 200 万时必须加（远程实验库每写 1 行计费；实验请优先用本机节点，见 branch local-copy）")
    p.add_argument("--with-indexes", action="store_true",
                   help="branch create 灌完后补建全部二级索引（缺省不建：索引写入贵，按需经 /v1/sql 建单条）")
    p.add_argument("--reuse", action="store_true",
                   help="branch create <已有分支> --ws …：只把 main 上复制点之后的行补进去（分支上推过库则拒绝）")
    p.add_argument("--from-rev", type=int, default=None, help="branch create：从哪个 rev 开（D1 起停用）")
    p.add_argument("--ws", action="append", default=None, metavar="工作区 id",
                   help="branch create：从 main 复制哪些工作区到新分支（可多次，一次带齐；-w 的工作区自动带上；只读借的库——借字形库、corpus-base、"
                        "PUA 码表、配置组——不用复制，分支里没有时自动读 main；"
                        "已建好的分支不补复制，要加工作区就删了重开）；history／verify：查哪个工作区")
    p.add_argument("--repo-dir", default=None, help="archive-book：书仓本地目录；导出后把待审、决定、裁定类表放进 archive/central-db-<日期>/ 并提交")
    p.add_argument("--repo-push", action="store_true", help="archive-book：配 --repo-dir，提交后推到书仓远端并核对远端提交")
    p.add_argument("--tables", default=None,
                   help="history：查哪几张表的改动，逗号分隔（缺省 files,source_files；逐行表如 events 也可）")
    p.add_argument("--limit", type=int, default=200, help="history：每个文件最多列几条（新的在前）")
    p.add_argument("--from", dest="from_branch", default=None, help="import：实验分支名")
    p.add_argument("--to", default="main", help="import：导入到哪个分支（缺省 main）")
    p.add_argument("--events", default=None, help="import：事件 id 清单文件（一行一个）；不给就导入目标没有的全部")
    p.add_argument("--no-route", action="store_true",
                   help="import：导完不在本机副本上跑消费者（缺省会拉下来、只对导入的事件 route、再推）")
    p.add_argument("--dry-run", action="store_true", help="migrate/push/sync/import：只列计划不写")
    p.add_argument("--watch", type=int, default=None, metavar="秒", help="sync：每隔这么多秒做一轮，不退出")
    p.add_argument("--no-glyph", action="store_true",
                   help="push／sync：不碰字形库——不导出 glyph.db、字形库账本不推（也可设 GUJI_DB_NO_GLYPH=1）；换单用这个")
    p.add_argument("--with-glyph", action="store_true",
                   help="push：连字形库账本一起推（缺省 push 不导出 glyph.db、不推字形库；也可设 GUJI_DB_WITH_GLYPH=1）；"
                        "推前必须 db pull 重建并 --dry-run 核对账本没有成批 delete")
    p.add_argument("--no-admit", action="store_true",
                   help="sync：不顺带把待落库的人裁落进字形库（缺省落；也可设 GUJI_AUTO_ADMIT=0）")


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`；cv 侧由 `cli_v2.MANAGER_CLI_MODULES` 登记，拆分 P1）
COMMANDS = {"db": (add_parser, cmd_db)}
