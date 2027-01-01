"""text_decision 的本地副本：``guji db pull`` 把表行落成 ``<数据目录>/feedback/decisions/<册>.jsonl``，
``guji db push`` 把 cv 写的 ``decisions/pending/*.jsonl`` 交给 Worker（2026-12-12，Sheldon 定：单字决定搬出 events，不双写）。

    pull(ws_dir)         中心库 → decisions/<册>.jsonl（只读缓存；按落库先后 rowid 增量；未确认的读者票每次整刷，免得漏掉被 editor 确认）
    push_pending(ws_dir) decisions/pending/*.jsonl → POST /v1/decision/submit-many；成功才把行并进 decisions/<册>.jsonl、删 pending 文件

**为什么独立于 ``datastore/workcopy``**：workcopy 管的是「文件 ↔ 行」按字节镜像（events 的 raw 行、src_line），决定表不是这个形状；
``classify('feedback/decisions/…')`` 返回 None，workcopy 不扫、不推、不算「本地有未推改动」，所以这里自己管，两边不打架。

**读写口径都在 cv 的 ``core.decision_rows``**（表行 ↔ 事件互转、落盘路径），本模块只搬运，不解释行的内容；规则（级别、是否确认）在 Worker。
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path

from .decisions_client import DecisionsClient, DecisionError, IdCollision

PAGE = 1000
FLUSH_ROWS = 20000                  # 内存里攒这么多行就落一次盘（殿本约 7.5 万行、每行约 1.5 KB）
STATE = ".pull-state.json"
CALLER = {"kind": "script", "id": "db-push"}


def _dirs(ws_dir: Path, ws: str, branch: str) -> tuple[Path, Path]:
    from ._cv import central_data_dir
    from .datastore import gitmode
    # git 模式书仓：cv 读写的是 <书仓>/feedback/decisions（数据目录就是书仓），落到 ~/.guji-data 会全部读不到（01-01 康熙事故）。
    # 只是本机缓存（书仓 .gitignore 掉），正本仍在中心库 text_decision。旧 cv 兜底（.central.json＋数据目录软链指书仓）同样走这里。
    base = Path(ws_dir) if gitmode.is_git_mode(ws_dir) else Path(central_data_dir(ws, branch))
    root = base / "feedback" / "decisions"
    return root, root / "pending"


def require_decisions(ws_dir: Path | str, *, branch: str = "main", client=None) -> None:
    """git 模式的书：书仓里一份单字决定缓存都没有、而中心库有本书的决定时报错停下（不许按「没有人裁」往下跑）。
    非 git 模式直接放过。中心库读不到也报错（核不了就当没拉到）。"""
    from .datastore import gitmode
    ws_dir = Path(ws_dir)
    if not gitmode.is_git_mode(ws_dir):
        return
    d = ws_dir / "feedback" / "decisions"
    if any(d.glob("*.jsonl")):
        return
    from ._cv import workspace_id
    ws = str(workspace_id(ws_dir))
    try:
        rows = (client or DecisionsClient(branch=branch)).rows_page(ws, since_seq=0)[0]
    except Exception as e:  # noqa: BLE001
        raise gitmode.GitModeError(f"{ws}：书仓里没有 feedback/decisions，中心库又读不到（{e}），不能当没有人裁往下跑") from None
    if rows:
        raise gitmode.GitModeError(f"{ws}：中心库有本书的单字决定，书仓 feedback/decisions 里一条都没有（没拉到或落错目录）。"
                           f"先 `guji db pull -w {ws_dir}`；还不行就停下报 CV0")


def _safe_book(book: str) -> str:
    from ._cv import decision_rows
    return decision_rows.safe_batch_name(book or "_nobook")


def _read_lines(path: Path) -> list[dict]:
    out: list[dict] = []
    if path.is_file():
        with path.open(encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if ln:
                    try:
                        out.append(json.loads(ln))
                    except ValueError:
                        continue          # 坏行不留（下次整刷读者票、增量取新行时由中心库补回）
    return out


def _write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, path)


def _merge_into_files(root: Path, by_book: dict[str, list[dict]]) -> int:
    """把行并进各册文件：同 id 以新给的为准（中心库为准），新 id 追加在后。返回写了几个文件。"""
    n = 0
    for book, rows in by_book.items():
        path = root / f"{_safe_book(book)}.jsonl"
        have = _read_lines(path)
        pos = {r["id"]: i for i, r in enumerate(have) if "id" in r}
        changed = False
        for r in rows:
            i = pos.get(r["id"])
            if i is None:
                pos[r["id"]] = len(have)
                have.append(r)
                changed = True
            elif have[i] != r:
                have[i] = r
                changed = True
        if changed or not path.exists():
            _write_rows(path, have)
            n += 1
    return n


def _load_state(root: Path, ws: str, branch: str) -> dict:
    p = root / STATE
    try:
        st = json.loads(p.read_text(encoding="utf-8"))
        if st.get("ws") == ws and st.get("branch") == branch:
            return st
    except (OSError, ValueError):
        pass
    return {"ws": ws, "branch": branch, "seq": 0}


def _save_state(root: Path, st: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (STATE + ".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, root / STATE)


def _void_conn(branch: str):
    from .datastore import d1conn
    return d1conn, d1conn.connect(branch)


def _void_max(ws: str, branch: str = "main") -> int | None:
    """撤销留档（decision_void_log）里这个工作区现有的最大 seq；读不到返回 None。"""
    try:
        d1, conn = _void_conn(branch)
        with d1.query_source("gm2/decisions-pull-void"):
            r = conn.execute("SELECT max(seq) FROM decision_void_log WHERE ws = ?", (ws,)).fetchone()
        return int(r[0] or 0)
    except Exception:
        return None


def _void_since(ws: str, since: int, branch: str = "main") -> tuple[list[str], int] | None:
    """seq > since 的撤销留档：返回（未恢复的被撤 id 列表，读到的最大 seq）；读不到返回 None（调用方不前进游标）。
    恢复过的（restored_at 非空）不剔：restore 把行放回表里，会以新的 rowid 被增量取到。"""
    ids: list[str] = []
    last = since
    try:
        d1, conn = _void_conn(branch)
        with d1.query_source("gm2/decisions-pull-void"):
            while True:
                rows = conn.execute("SELECT seq, id, restored_at FROM decision_void_log WHERE ws = ? AND seq > ? ORDER BY seq LIMIT 1000",
                                    (ws, last)).fetchall()
                for sq, i, rest in rows:
                    last = max(last, int(sq))
                    if not rest:
                        ids.append(i)
                if len(rows) < 1000:
                    break
    except Exception:
        return None
    return ids, last


def _drop_ids(root: Path, ids: set[str]) -> int:
    """把这些 id 的行从本机 decisions/<册>.jsonl 剔掉（整册空了删文件）；pending/ 不动。返回剔了几行。"""
    n = 0
    for path in sorted(root.glob("*.jsonl")):
        have = _read_lines(path)
        keep = [r for r in have if r.get("id") not in ids]
        if len(keep) != len(have):
            n += len(have) - len(keep)
            if keep:
                _write_rows(path, keep)
            else:
                path.unlink()
    return n


def _changes_enabled(branch: str) -> bool:
    """用 Worker 的变更流（/v1/decision/changes）增量拉；只在 main 上，GUJI_DECISIONS_CHANGES=0 关（回到 rowid 增量＋撤销留档＋整刷读者票）。"""
    return branch == "main" and os.environ.get("GUJI_DECISIONS_CHANGES", "1") != "0"


def _probe_changes(client: DecisionsClient, ws: str) -> tuple[str, int] | None:
    """变更流现在的 (epoch, max_seq)；接口不可用（旧 Worker、404、读失败、回的不是变更流形状）返回 None，调用方走旧路。"""
    try:
        j = client.changes(ws, since=0, limit=1)
    except DecisionError:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("changes"), list) or "max_seq" not in j or "epoch" not in j:
        return None
    return str(j["epoch"]), int(j["max_seq"])


def _files_containing(root: Path, ids) -> list[Path]:
    """文本里出现过这些 id 的 decisions/<册>.jsonl（先按子串筛，免得每次把全部册都解析一遍）。"""
    import re
    ids = [i for i in ids if i]
    if not ids:
        return []
    rx = re.compile("|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)))
    out = []
    for path in sorted(root.glob("*.jsonl")):
        try:
            if rx.search(path.read_text(encoding="utf-8")):
                out.append(path)
        except OSError:
            continue
    return out


def _remove_from_other_books(root: Path, want: dict[str, str]) -> int:
    """want：{id: 应在的文件名}。别的册文件里留着的同 id 旧行剔掉（改册名：同 id、新册）。返回剔了几行。"""
    n = 0
    for path in _files_containing(root, want):
        have = _read_lines(path)
        keep = [r for r in have if not (r.get("id") in want and want[r["id"]] != path.name)]
        if len(keep) != len(have):
            n += len(have) - len(keep)
            if keep:
                _write_rows(path, keep)
            else:
                path.unlink()
    return n


def _drop_ids_fast(root: Path, ids: set[str]) -> int:
    n = 0
    for path in _files_containing(root, ids):
        have = _read_lines(path)
        keep = [r for r in have if r.get("id") not in ids]
        if len(keep) != len(have):
            n += len(have) - len(keep)
            if keep:
                _write_rows(path, keep)
            else:
                path.unlink()
    return n


def _apply_changes(root: Path, changes: list[dict]) -> tuple[int, int]:
    """按 seq 先后把一批变更落到本机：同 id 以最后一条为准；i／u 整行覆盖（同时剔别册文件里的旧行），d 或 row 为空就删。→（写入行数，剔除行数）。"""
    final: dict[str, dict | None] = {}
    for c in sorted(changes, key=lambda c: int(c["seq"])):
        i = str(c["id"])
        row = c.get("row")
        if c.get("op") == "d" or not row:
            final[i] = None
        else:
            r = dict(row)
            r.pop("seq", None)
            final[i] = r
    deletes = {i for i, r in final.items() if r is None}
    ups = {i: r for i, r in final.items() if r is not None}
    dropped = _drop_ids_fast(root, deletes) if deletes else 0
    if ups:
        dropped += _remove_from_other_books(root, {i: f"{_safe_book(r['book'])}.jsonl" for i, r in ups.items()})
        by_book: dict[str, list[dict]] = defaultdict(list)
        for r in ups.values():
            by_book[r["book"]].append(r)
        _merge_into_files(root, by_book)
    return len(ups), dropped


def _chase_changes(root: Path, ws: str, st: dict, client: DecisionsClient, since: int, epoch: str) -> dict | None:
    """从 since 起一页页取变更并落盘，游标（chg_cursor）每页后存盘。返回统计；要整拉重来（epoch 变了、游标早于 purged_upto、游标超过 max_seq）返回 None。
    读失败直接抛（和 rows_page 一样，不静默用旧数）。"""
    pages = ups = drops = 0
    while True:
        j = client.changes(ws, since=since, limit=1000)
        if str(j.get("epoch")) != epoch or since < int(j.get("purged_upto") or 0) or int(j.get("max_seq") or 0) < since:
            return None
        ch = j.get("changes") or []
        u_, d_ = _apply_changes(root, ch) if ch else (0, 0)
        ups += u_
        drops += d_
        pages += 1
        since = int(j["cursor"])
        st["chg_epoch"], st["chg_cursor"] = epoch, since
        _save_state(root, st)
        if not j.get("has_more"):
            break
    return {"pages": pages, "upserts": ups, "dropped": drops, "cursor": since}


def pull(ws_dir: Path, ws: str | None = None, *, branch: str = "main", client: DecisionsClient | None = None, full: bool = False) -> dict:
    """决定表拉库。来源细分（GM4 12-25）：原来只有 ``guji.db.pull``（无工作区、无拉法），用量页分不出「新工作区从 0 整拉」和「增量」；
    补成 ``guji.db.pull:<ws>.dec_new／dec_full／dec_inc``（只在没有别的细分时补，不盖 workcopy 的 .new／.d 等）。只改来源标签。"""
    own_ctx = "GUJI_SRC_CTX" not in os.environ
    if own_ctx:
        try:
            from ._cv import workspace_id
            w = ws or workspace_id(ws_dir)
            root, _ = _dirs(ws_dir, w, branch)
            seq0 = int(_load_state(root, w, branch).get("seq") or 0) == 0
            os.environ["GUJI_SRC_CTX"] = f"{w}.{'dec_full' if full else 'dec_new' if seq0 else 'dec_inc'}"[:30]
        except Exception:  # noqa: BLE001  —— 标签补不上不挡拉库
            own_ctx = False
    try:
        return _pull_impl(ws_dir, ws, branch=branch, client=client, full=full)
    finally:
        if own_ctx:
            os.environ.pop("GUJI_SRC_CTX", None)


def _pull_impl(ws_dir: Path, ws: str | None = None, *, branch: str = "main", client: DecisionsClient | None = None, full: bool = False) -> dict:
    """中心库 → 本机 decisions/。增量：记 seq（text_decision 的 rowid），每次只取之后新落库的；再整刷未确认的读者票。

    **增量取不到「被撤掉的行」**（rowid 只增不减）：中心库里 void／删掉的决定，本机 decisions/ 里的旧行会一直留着，cv 还会照读。
    撤过决定（ruling_void、Web 删行）之后每台机器要跑一次 ``full=True``（``guji decision pull <ws> --full``）：整表重取，并剔掉中心库已没有的行。"""
    from ._cv import workspace_id
    ws = ws or workspace_id(ws_dir)
    client = client or DecisionsClient(branch=branch)
    root, _ = _dirs(ws_dir, ws, branch)
    st = {"ws": ws, "branch": branch, "seq": 0} if full else _load_state(root, ws, branch)
    # 变更流增量（12-25，CV0 Worker v0.2.0）：本机记过 chg_epoch／chg_cursor 就只取之后的变更（新增、改动、撤销一次取完），不再整刷读者票、不读撤销留档。
    # 三种情况整拉重来：epoch 不同、游标早于 purged_upto、游标超过 max_seq。首次接入（本机没有游标）：先记变更流 max_seq 当 S，再整拉，再从 S 追。
    chg_probe = None
    if _changes_enabled(branch):
        if not full and st.get("chg_epoch") is not None and st.get("chg_cursor") is not None:
            got = _chase_changes(root, ws, st, client, int(st["chg_cursor"]), str(st["chg_epoch"]))
            if got is not None:
                return {"ws": ws, "mode": "changes", "new_rows": got["upserts"], "dropped": got["dropped"], "pages": got["pages"],
                        "chg_cursor": got["cursor"], "files_written": None, "seq": st.get("seq"), "reader_rows": 0, "pruned": 0, "void_dropped": 0}
            full = True                                    # 要整拉重来
            st = {"ws": ws, "branch": branch, "seq": 0}
        chg_probe = _probe_changes(client, ws)             # 整拉之前先记 S（整拉期间的变更之后从 S 追回来）
        if chg_probe is not None:
            full = True                                    # 首次接入：整拉并剔本机多出来的旧行
    # 撤销留档做增量删除（0.8.116）：中心库撤决定是硬删，rowid 只增不减，增量取不到；留档表有递增 seq，按本机记的 void_seq 取新留档剔本机旧行。
    # 新工作区（seq=0，执行机每单清缓存就是这种）和 full：先取留档最大 seq 再拉表，拉下来的表已不含这些撤销，不用剔，也不整表重拉。
    # 旧工作区没有 void_seq：从头重放整张留档（全库至多一两千行，只读两三页），不做整表；12-22 23:00Z 前的撤销没有留档，要核请手动 --full。
    void_dropped = 0
    void_note = ""
    if branch == "main":
        if full or int(st.get("seq") or 0) == 0:
            mx = _void_max(ws, branch)
            if mx is not None:
                st["void_seq"] = mx
        else:
            legacy = st.get("void_seq") is None
            got = _void_since(ws, int(st.get("void_seq") or 0), branch)
            if got is None:
                void_note = "读撤销留档失败，本次不前进游标"
            else:
                vids, vlast = got
                if vids:
                    void_dropped = _drop_ids(root, set(vids))
                st["void_seq"] = vlast
                _save_state(root, st)
                if legacy:
                    void_note = "旧工作区首次按留档重放；12-22 23:00Z 前的撤销没有留档，要核请 decision pull --full"
    new = files = 0
    buf: dict[str, list[dict]] = defaultdict(list)
    buffered = 0
    seq = int(st["seq"])
    alive: dict[str, set] = defaultdict(set)      # full：中心库现有的 (册 → id)，末了用它剔本机多出来的旧行
    while True:
        rows, nxt, more = client.rows_page(ws, since_seq=seq)
        for r in rows:
            r.pop("seq", None)             # rowid 只在本次取数里有意义，不落盘（各分支的 rowid 不同）
            buf[r["book"]].append(r)
            if full:
                alive[r["book"]].add(r["id"])
        new += len(rows)
        buffered += len(rows)
        seq = nxt
        if buffered >= FLUSH_ROWS or not more:
            files += _merge_into_files(root, buf)
            buf = defaultdict(list)
            buffered = 0
            st["seq"] = seq
            _save_state(root, st)
        if not more:
            break
    # 读者票：被 editor 确认会改 confirmed／confirmed_by，rowid 不动，增量取不到——整刷这一小部分
    readers: dict[str, list[dict]] = defaultdict(list)
    nreaders = 0
    s2 = 0
    while True:
        rows, s2, more = client.rows_page(ws, since_seq=s2, level="reader")
        for r in rows:
            r.pop("seq", None)
            readers[r["book"]].append(r)
        nreaders += len(rows)
        if not more:
            break
    files += _merge_into_files(root, readers)
    pruned = _prune_local(root, alive) if full else 0
    chase = None
    if chg_probe is not None:
        chase = _chase_changes(root, ws, st, client, chg_probe[1], chg_probe[0])
        if chase is None:                                  # 整拉期间 epoch 变了：不记游标，下次再整拉
            st.pop("chg_epoch", None); st.pop("chg_cursor", None)
            _save_state(root, st)
    return {"ws": ws, "mode": "full+changes" if chg_probe is not None else "rows", "chase": chase, "new_rows": new, "reader_rows": nreaders, "files_written": files, "seq": seq, "pruned": pruned,
            "void_dropped": void_dropped, "void_seq": st.get("void_seq"), "void_note": void_note}


def _prune_local(root: Path, alive: dict[str, set]) -> int:
    """full 拉完后：本机 decisions/<册>.jsonl 里中心库已没有的行（被撤、被删）剔掉；整册都没了的文件删除。pending/ 不动。返回剔了几行。"""
    by_file = {f"{_safe_book(b)}.jsonl": ids for b, ids in alive.items()}
    n = 0
    for path in sorted(root.glob("*.jsonl")):
        have = _read_lines(path)
        keep_ids = by_file.get(path.name, set())
        keep = [r for r in have if r.get("id") in keep_ids]
        if len(keep) != len(have):
            n += len(have) - len(keep)
            if keep:
                _write_rows(path, keep)
            else:
                path.unlink()
    return n


def _row_has_page_sha(r: dict) -> bool:
    """pending 行／事件里有没有页状态戳（anchor.page_sha 或字符串形 cells_sha）。只用来在推库时报「无戳」的数，不拦。"""
    a = ((r.get("target") or {}).get("anchor")) or r.get("anchor") or {}
    return isinstance(a, dict) and bool(a.get("page_sha") or isinstance(a.get("cells_sha"), str) and a.get("cells_sha"))


def push_pending(ws_dir: Path, ws: str | None = None, *, branch: str = "main", client: DecisionsClient | None = None,
                 dry_run: bool = False) -> dict:
    """本机 pending → 中心库。同 id 幂等，失败的文件原样留着，重跑即可。成功的行并进 decisions/<册>.jsonl（立刻可读），pending 文件删掉。"""
    from ._cv import decision_submit_input, workspace_id
    ws = ws or workspace_id(ws_dir)
    root, pend = _dirs(ws_dir, ws, branch)
    files = sorted(pend.glob("*.jsonl")) if pend.is_dir() else []
    out = {"ws": ws, "files": len(files), "rows": 0, "inserted": 0, "failed": [], "no_page_sha": 0}
    if not files:
        return out
    client = client or DecisionsClient(branch=branch)
    from . import old_key_guard
    for f in files:
        rows = _read_lines(f)
        out["rows"] += len(rows)
        out["no_page_sha"] += sum(1 for r in rows if isinstance(r, dict) and not _row_has_page_sha(r))
        if dry_run or not rows:
            continue
        try:
            inputs = []
            for r in rows:
                if not r.get("ws"):  # cv 写 pending 行时 ws 是空串（events.py 写死 ws=""），setdefault 不覆盖空串
                    r["ws"] = ws
                inputs.append(decision_submit_input(r))
            check_keys(inputs)
            conf = old_key_guard.check(ws, inputs, client, raise_=False)   # 旧格号重录／keep-human 没有 u：这几条不写，列单（12-25 殿本 06 册）
            conf_ids = {str(b["id"]) for b in conf}
            if conf:
                lst = f.with_name(f.name + ".旧号重录.tsv")
                lst.write_text("id\t册\t格号\tu\t字\t原因\t已有\n" + "".join(
                    f"{b['id']}\t{b['book']}\t{b['cellKey']}\t{b['u']}\t{b['value']}\t{b['why']}\t{';'.join(b['with'])}\n" for b in conf), encoding="utf-8")
                out.setdefault("old_key_conflicts", []).extend(conf)
            inputs = [i for i in inputs if str(i.get("id")) not in conf_ids]
            try:
                res = client.submit_many(inputs, by=CALLER["id"], caller_kind=CALLER["kind"]) if inputs else {"inserted": 0, "rejected": []}
            except IdCollision as ic:                  # 同 id 不同内容：这几条换成带内容指纹的新 id 再交，其余照旧（幂等）
                from .event_ids import fp_id, row_content
                bad_ids = set(map(str, ic.ids))
                rid = {str(r_.get("id")): r_ for r_ in rows}
                for i_ in inputs:
                    if str(i_.get("id")) in bad_ids:
                        old_ = str(i_["id"]); nid = fp_id(old_, *row_content(i_))
                        i_["id"] = nid
                        if old_ in rid:
                            rid[old_]["id"] = nid
                out.setdefault("reid", []).extend(sorted(bad_ids))
                res = client.submit_many(inputs, by=CALLER["id"], caller_kind=CALLER["kind"])
        except (DecisionError, KeyError, ValueError) as e:
            out["failed"].append({"file": f.name, "error": str(e)[:300]})
            continue
        out["inserted"] += res["inserted"]
        bad = rejected_ids(res) | conf_ids
        ok_rows = [r for r in rows if str(r.get("id")) not in bad]
        by_book: dict[str, list[dict]] = defaultdict(list)
        for r in ok_rows:
            by_book[str(r.get("book") or "")].append(r)
        _merge_into_files(root, by_book)
        if bad:                              # 被拒的行不并进本机、不丢：pending 文件只留这几行，报出原因，改好再推
            _write_rows(f, [r for r in rows if str(r.get("id")) in bad])
            out.setdefault("rejected", []).extend(res.get("rejected") or [])
            out["failed"].append({"file": f.name, "error": f"{len(bad)} 行被拒（中心库拒收见 rejected；旧号重录见 old_key_conflicts 与 .旧号重录.tsv），其余已写入；被拒行留在 pending"})
        else:
            f.unlink()
    return out


def submit_events(ws: str, events: list[dict], *, branch: str = "main", client: DecisionsClient | None = None, by: str = "land-web") -> dict:
    """脚本直接交事件（不经本机 pending 文件）：事件 dict（cv 的 Event 信封）→ 表行 → ``submit-many``。给 land-web 这类「读票→写人裁」的快道用。
    同 id 幂等：重跑不会重复写。返回 {submitted, inserted}。"""
    from ._cv import decision_event_to_row, decision_submit_input
    from .anchor_check import check_events
    check_events(events)                     # 锚框对现行切分产物核一次（缺省告警，GUJI_ANCHOR_CHECK=reject 拒写；12-24 康熙镜像框教训）
    client = client or DecisionsClient(branch=branch)
    inputs = [decision_submit_input(decision_event_to_row(e, ws)) for e in events]
    check_keys(inputs)
    from . import old_key_guard
    old_key_guard.check(ws, inputs, client)      # 旧格号重录：拒写（抛 OldKeyConflict，列单在消息里）
    res = client.submit_many(inputs, by=by, caller_kind="script")
    if res.get("rejected"):                  # 不静默丢行：调用方（land-web、divert）见异常就不动原文件
        raise ValueError(f"{len(res['rejected'])} 条决定被中心库拒收：{res['rejected'][:5]}")
    return res


def rejected_ids(res: dict) -> set[str]:
    """submit_many 回应里被拒行的 id（rejected 项可以是 {id, reason} 或直接是 id）。"""
    out: set[str] = set()
    for x in (res.get("rejected") or []):
        out.add(str(x.get("id") if isinstance(x, dict) else x))
    return out


def check_keys(inputs: list[dict]) -> None:
    """Worker v0.1.33 起单字决定必须带 cellKey，缺了整批 400。提交前先查，报出缺的 id（前 5 个），免得整批被拒还不知道哪条。"""
    miss = [i.get("id") for i in inputs if i.get("unit", "cell") == "cell" and not i.get("cellKey")]
    if miss:
        raise ValueError(f"{len(miss)} 条单字决定缺 cellKey（事件 target.key 为空）：{miss[:5]}")
    check_target_ints(inputs)
    from .decisions_client import check_target_required
    for i in inputs:
        check_target_required(i)


def check_target_ints(inputs: list[dict]) -> None:
    """信封里 ``extra._ev.target`` 的 page／col／slot 必须是整数（或没有）。夹注半格的 ``8a`` 只能在 key 里，
    不能整个写进 slot：cv 读口 ``Event.model_validate`` 会炸，整本书的「准备人裁自检」都失败
    （12-23 后汉书 sanshi-gold-1222 批，#31105 等）。提交前就拒，报出前 5 个 id。"""
    bad = []
    for i in inputs:
        ev = (i.get("extra") or {}).get("_ev") if isinstance(i.get("extra"), dict) else None
        t = ev.get("target") if isinstance(ev, dict) else None
        if not isinstance(t, dict):
            continue
        for k in ("page", "col", "slot"):
            v = t.get(k)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
                bad.append(f"{i.get('id')}（target.{k}={v!r}）")
                break
    if bad:
        raise ValueError(f"{len(bad)} 条决定的 target.page／col／slot 不是整数（夹注半格字母只能放 key，不能写进 slot）：{bad[:5]}")


def refuse_events_path(out: str) -> None:
    """12-12 起单字人裁（kind=confirm）不再写 events：``--out`` 指到 feedback/events/ 下会把它们推进 events 表（旧路径，Web 要求停）。
    改用 ``--ws <工作区>`` 直接交 text_decision，或把文件放别处自己 ``guji decision`` 提交。"""
    if "feedback/events" in str(out).replace("\\", "/"):
        raise SystemExit(f"{out}：单字人裁已搬到 text_decision，不要再写进 feedback/events/；改用 --ws <工作区> 直接提交")


def divert_event_files(ws: str, files: list, *, branch: str = "main", client: DecisionsClient | None = None, dry_run: bool = False) -> dict:
    """旧写法的出口（12-13，Sheldon 令停旧流程）：事件文件（``feedback/events/*.jsonl``）里 ``kind=confirm`` 的行交给 text_decision
    （``submit-many``，同 id 幂等），成功后从文件里拿掉这些行（别的行原样不动，逐字节），文件空了就留空文件。
    ``db push`` 因为这些行拒收时，提示里让跑的就是这个。返回每个文件的 {moved, kept}。"""
    out: dict = {"ws": ws, "files": {}, "submitted": 0, "inserted": 0}
    for f in files:
        path = Path(f)
        keep: list[str] = []
        moved: list[dict] = []
        decision_rows = 0
        for ln in path.read_text(encoding="utf-8").splitlines(keepends=True):
            try:
                e = json.loads(ln) if ln.strip() else None
            except ValueError:
                e = None
            if isinstance(e, dict) and e.get("kind") == "confirm":
                moved.append(e)
            else:
                if isinstance(e, dict) and e.get("kind") is None and ("cell_key" in e or "cellKey" in e or "_ev" in (e.get("extra") or {})):
                    decision_rows += 1
                keep.append(ln)
        if decision_rows and not moved:
            raise ValueError(f"{path}：这是决定行格式（feedback/decisions/pending，{decision_rows} 行），不是事件文件；请用 guji decision push {ws}，不用 from-events")
        out["files"][str(path)] = {"moved": len(moved), "kept": len(keep)}
        if not moved or dry_run:
            continue
        res = submit_events(ws, moved, branch=branch, client=client, by="from-events")
        out["submitted"] += len(moved)
        out["inserted"] += int(res.get("inserted", 0))
        path.write_text("".join(keep), encoding="utf-8")
    return out

