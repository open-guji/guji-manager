"""字格身份账自检：有账的书，每册现行 main 包入过账没有（11-25 主线程：标 main 钩子靠不住，要兜底）。

判断（只读，便宜）：中心库 ``uid_ledger`` 表里这册最晚一行的入账时间晚于 main 指针时间，就算入过
（``sync`` 入了页行；包的切分没变时也写一笔 page 0「已对过」记号，带 ``label``）；否则算缺。main 指针一律从 R2 ``main-ptr`` 读（键名带时间）。缺的册看指针里有没有 ``manager_version``
（0.6.16 起标 main 时记），没有或低于 ``MIN_MANAGER``，就是旧 manager 标的（钩子不在），一并报出来。

``submit=True`` 时给缺的册交 ``uidsync`` 单（同册同标签指纹相同，多台执行方重复交只记 duplicate）。
"""
from __future__ import annotations

import json
import os
import re

#: 标 main 自动入账（post_promote uid_ledger）从这个 manager 版本起才有
MIN_MANAGER = (0, 6, 9)
#: 中心库工作区名 → 书 ID（工作区名本身就是书 ID 的不用写）
WS_BOOK_ID = {"siku-zongmu": "96mid1ogzk", "beixing-guben": "988g7gsqhd"}
_ID = re.compile(r"^[0-9a-z]{10}$")


def _ver(v: str | None) -> tuple | None:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def book_id_of(ws: str) -> str | None:
    return WS_BOOK_ID.get(ws) or (ws if _ID.match(ws) else None)


def mains(src, ws: str) -> dict[str, tuple[str, str]]:
    """册 → (现行 main 标签, 指针时间 20261125T071000Z)。"""
    from ..datastore.packs import MAIN_DIR, _bucket
    rows = src._call("GET", "/v1/packs", query={"bucket": _bucket(src), "prefix": f"products/{ws}/"})["packs"]
    out: dict[str, str] = {}
    for r in rows:
        k = r["key"]
        parts = k.split("/")
        if len(parts) == 5 and parts[3] == MAIN_DIR and k.endswith(".json"):
            if parts[2] not in out or k > out[parts[2]]:
                out[parts[2]] = k
    res = {}
    for b, k in out.items():
        ts, lab = k.rsplit("/", 1)[1][:-len(".json")].split("-", 1)
        res[b] = (lab, ts)
    return res


def ledger_state(conn, ws: str) -> dict[str, str]:
    """册 → 这册账最晚一行的入账时间（2026-11-25T07:10:00Z；用 events.ts 列，不解 raw）。"""
    cur = conn.cursor()
    cur.execute("SELECT book, max(ts) FROM uid_ledger WHERE ws = ? GROUP BY book", (ws,))
    return {b: (ts or "") for b, ts in cur.fetchall()}


def _ptr_ts_iso(ts: str) -> str:
    """20261125T071000Z → 2026-11-25T07:10:00Z（与账行 ts 同格式，好比大小）。"""
    return f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}T{ts[9:11]}:{ts[11:13]}:{ts[13:15]}Z" if len(ts) >= 15 else ts


def missing(conn, src, ws: str) -> list[dict]:
    st = ledger_state(conn, ws)
    out = []
    for b, (lab, ts) in sorted(mains(src, ws).items()):
        last = st.get(b)
        if last is None:
            continue                    # 这册没账：首次入账由 sync 判断（书已启用 u 才建），自检只管已有账的册
        if last >= _ptr_ts_iso(ts):     # 标 main 之后入过账（sync 包没变也记一笔「已对过」，同样算）
            continue
        out.append({"ws": ws, "book": b, "label": lab, "promoted_at": ts})
    return out


def promoted_by(src, ws: str, m: dict) -> str | None:
    """这条 main 指针是哪个 manager 版本标的（没记 → None）。"""
    from ..datastore.packs import MAIN_DIR, _call
    try:
        rec = json.loads(_call(src, "GET", f"products/{ws}/{m['book']}/{MAIN_DIR}/{m['promoted_at']}-{m['label']}.json",
                               raw=True))
    except Exception:  # noqa: BLE001
        return None
    return rec.get("manager_version")


#: main 包标签开头的 cv 版本（cv0.7.104-c76-…）
_LABEL_CV = re.compile(r"^cv(\d+\.\d+\.\d+)\b")


#: 文渊阁组三书（后汉书 988g25ri0x、三国志 988g44mdch、汉书 988g89tszv）：group wenyuange@19 起引用 pair_clf_wyg，cv v0.11.5 才登记；
#: 册钉的 cv 更早，uidsync 单 prep 的 status 段就 GlyphMatchParams 校验失败（12-14）。uidsync 只把 main 包入账，不重算，cv 取不低于这个下限
#: 12-20：汉书书层 book_defaults 写了 period_prior（12-17，cv ≥0.11.26 才许写在书层），v0.11.5 的单 prep 报 BookConfigError（#29161）→ 三书下限抬到 0.11.29
#: （GM3 12-27：原写死表 CV_FLOOR_BY_WS 并入书性质 cv.floor_uidsync，下限值与出处在 config/book_traits.json）


def cv_for(label: str, fallback: str = "main", resolve=None, pinned: str | None = None, ws: str | None = None) -> str:
    """uidsync 单用哪版 cv，依次：册 yaml 声明的 ``cv_version``（``pinned``，册配置钉版本的老办法）→ 产出这个 main 包
    的那版（标签开头的 cv 版本）→ ``fallback``。前两样都取 tag ``v<版本>``，解析不出（tag 不在、连不上）就往下退。
    为什么不一律 main：各书 patch 线的册 yaml 可能用了 cv main 还不认的写法（全唐文 052／054 的
    ``page_kinds: table_cols`` 只有 v0.7.104 与 dev 认，钉 main 的自检单准备时就报 BookConfigError，11-25 A30）。"""
    if resolve is None:
        from ..jobs.spec import resolve_cv as resolve
    m = _LABEL_CV.match(label or "")
    from .. import book_policy as _bp
    floor = _bp.behavior(ws or "").get("cv.floor_uidsync")
    for v in (pinned, m.group(1) if m else None):
        if not v:
            continue
        if floor and (_ver(str(v).strip().lstrip("v")) or (0, 0, 0)) < _ver(floor):
            v = floor
        tag = "v" + str(v).strip().lstrip("v")
        try:
            resolve(tag)
        except Exception:  # noqa: BLE001 —— tag 不在、连不上：往下退
            continue
        return tag
    return fallback


def pinned_cv(conn, ws: str, book: str) -> str | None:
    """中心库里这册 yaml 钉的 ``cv_version``（没钉、读不到 → None）。"""
    import yaml
    try:
        cur = conn.cursor()
        cur.execute("SELECT raw FROM books WHERE ws = ? AND book = ?", (ws, book))
        row = cur.fetchone()
        v = (yaml.safe_load(row[0]) or {}).get("cv_version") if row and row[0] else None
    except Exception:  # noqa: BLE001
        return None
    return str(v) if v else None


def paused_books() -> dict[str, str]:
    """例外登记（tools/dianjiao/ai_hold/账校准登记表.tsv，机制 uid_audit_skip、状态 暂停）里暂不自检的书 → 原因。
    ws 列写书 ID 或工作区名；读不出登记表就当没有（自检照跑，最多多交几张会失败的单）。"""
    try:
        from .. import account_registry
        return account_registry.holds("uid_audit_skip")
    except Exception:  # noqa: BLE001
        return {}


def run(*, submit: bool = False, cv: str | None = None, by: str = "GM", say=print) -> dict:
    from ..datastore import d1conn
    from ..datastore.packs import _client
    conn = d1conn.connect()
    src = _client()
    cur = conn.cursor()
    # 每个 ws 只探一行（走 uid_ledger 的主键前缀），不 DISTINCT 扫全表（12-09 D1 读量排查）
    cur.execute("SELECT ws FROM workspaces w WHERE EXISTS (SELECT 1 FROM uid_ledger e WHERE e.ws = w.ws)")
    wss = sorted(r[0] for r in cur.fetchall())
    from ..datastore import archived, gitmode          # git 模式的书账在书仓（12-31）：本机带着它的书仓才审
    wss = gitmode.audit_scope(wss, archived.git_books(conn), say)
    gaps = []
    paused = paused_books()           # 只停交单，检查照做：缺账照样报出来（CV0 复核）
    for ws in wss:
        for m in missing(conn, src, ws):
            m["paused"] = paused.get(ws) or paused.get(book_id_of(ws))
            v = promoted_by(src, ws, m)
            m["manager_version"] = v
            m["old_manager"] = (_ver(v) or (0, 0, 0)) < MIN_MANAGER
            m["pinned_cv"] = pinned_cv(conn, ws, m["book"])
            gaps.append(m)
            say(f"缺：{ws}/{m['book']} main {m['label']}（{m['promoted_at']} 标，manager {v or '未记版本（<0.6.16）'}）"
                + ("；⚠ 旧 manager 标的，钩子不在" if m["old_manager"] and v else ""))
    sub = []
    todo = [g for g in gaps if not g.get("paused")]
    for g in gaps:
        if g.get("paused"):
            say(f"不交单 {g['ws']}/{g['book']} main {g['label']}：这本书暂停提单（例外登记 uid_audit_skip：{g['paused']}）；缺账照报")
    if submit and todo:
        sub = submit_jobs(todo, cv=cv, by=by, say=say)
    say(f"字格身份账自检：{len(wss)} 部书，缺 {len(gaps)} 册" + (f"，交单 {len(sub)} 条" if submit else ""))
    return {"workspaces": wss, "missing": gaps, "submitted": sub}


#: 同一张 uidsync 单（指纹相同）在这个时间窗内失败达到这个次数，自检就不再交（12-14：三国志 11 的 cv 缺模型、后汉书 events 残留，
#: 失败的单不算 duplicate，每台执行方的自检轮流重交，7 分钟一张，循环失败）。0 关
FAIL_COOLDOWN_N = int(os.environ.get("GUJI_UID_AUDIT_FAIL_N") or 2)
FAIL_COOLDOWN_H = int(os.environ.get("GUJI_UID_AUDIT_FAIL_H") or 6)


def _recent_failures(S, conn, book_id: str, book: str, h: str) -> int:
    if FAIL_COOLDOWN_N <= 0:
        return 0
    from datetime import datetime, timedelta, timezone
    since = datetime.now(timezone.utc) - timedelta(hours=FAIL_COOLDOWN_H)
    try:
        rows = S.list_jobs(conn, status=["failed"], book=book, book_id=book_id, limit=200)
    except Exception:  # noqa: BLE001 —— 查不到就照旧交，不拦自检
        return 0
    n = 0
    for r in rows:
        if r.get("spec_hash") != h:
            continue
        t = str(r.get("finished_at") or r.get("updated_at") or "")
        try:
            ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= since:
            n += 1
    return n


#: 同一册、同一个 main 包（spec.base）的 uidsync 单失败累计达到这个次数，不管 cv／指纹是否相同，自检就停交（后汉书 32 第 51 页 #31976／#31990／#31991，
#: 同因连失败 3 张）；窗口内（小时）数，账入了（册不再缺账）或 main 包换了（base 变）自然解除。0 关
BASE_FAIL_N = int(os.environ.get("GUJI_UID_AUDIT_BASE_FAIL_N") or 2)
BASE_FAIL_H = int(os.environ.get("GUJI_UID_AUDIT_BASE_FAIL_H") or 48)


def _base_failures(S, conn, book_id: str, book: str, base: str, *, now=None) -> int:
    if BASE_FAIL_N <= 0 or not base:
        return 0
    from datetime import datetime, timedelta, timezone
    since = (now or datetime.now(timezone.utc)) - timedelta(hours=BASE_FAIL_H)
    try:
        rows = S.list_jobs(conn, status=["failed"], book=book, book_id=book_id, limit=200)
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for r in rows:
        sp = r.get("spec") or {}
        if sp.get("kind") != "uidsync" or sp.get("base") != base:
            continue
        t = str(r.get("finished_at") or r.get("updated_at") or "")
        try:
            ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= since:
            n += 1
    return n


#: 同一册 uidsync 单因「要人核才能放行」的原因失败（blocked_retire＝账里已有的号会合并／消失；号上旧字与新认字对不上＝疑换图错绑；还原被挡页＝退回旧切分、当初的号还不回去），
#: 重交只会同样失败，换 main 包标签（b51→b51r2）也一样；窗口内（小时，固定值）有一张就停交（12-27 脉经 1/3/5 和后汉书 32 每 4 小时每台机器一轮）
NEED_HUMAN_H = 12
NEED_HUMAN_MARKS = ("blocked_retire", "号上的旧字", "还原被挡页")


#: 同册**同一个 main 包标签**的要人核失败：包没换，重交只会同样失败（12-27 #32175、12-28 #32467 脉经 1 同包同号：12 小时窗一过又交）。
#: 这种单停交 30 天；账或包变了（换了 main 标签）就不算；书线核完手交（guji job submit／guji uid sync）不受限。
NEED_HUMAN_SAME_BASE_H = 24 * 30


def _need_human_failures(S, conn, book_id: str, book: str, *, now=None, base: str = "") -> int:
    if NEED_HUMAN_H <= 0:
        return 0
    from datetime import datetime, timedelta, timezone
    since = (now or datetime.now(timezone.utc)) - timedelta(hours=NEED_HUMAN_H)
    since_same = (now or datetime.now(timezone.utc)) - timedelta(hours=NEED_HUMAN_SAME_BASE_H)
    try:
        rows = S.list_jobs(conn, status=["failed"], book=book, book_id=book_id, limit=200)
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for r in rows:
        if (r.get("spec") or {}).get("kind") != "uidsync":
            continue
        if not any(m in str(r.get("error") or "") for m in NEED_HUMAN_MARKS):
            continue
        t = str(r.get("finished_at") or r.get("updated_at") or "")
        try:
            ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if ts >= since or (base and (r.get("spec") or {}).get("base") == base and ts >= since_same):
            n += 1
    return n


def _base_inflight(S, conn, book_id: str, book: str, base: str) -> dict | None:
    """同册同 main 包已有排队／在跑的 uidsync（不论指纹）：不再塞第二张（两台机器几分钟内先后自检，第一张还没失败就算不上失败次数）。"""
    if not base:
        return None
    try:
        rows = S.list_jobs(conn, status=["queued", "running"], book=book, book_id=book_id, limit=200)
    except Exception:  # noqa: BLE001
        return None
    for r in rows:
        sp = r.get("spec") or {}
        if sp.get("kind") == "uidsync" and sp.get("base") == base:
            return r
    return None


def _inflight(S, conn, book_id: str, book: str, h: str) -> dict | None:
    """同指纹的 uidsync 单正排队／在跑就返回它（不再交，免得每台执行机自检各塞一条 duplicate 行，12-20 #29176–#29179 67 秒内重交）。"""
    try:
        rows = S.list_jobs(conn, status=["queued", "running"], book=book, book_id=book_id, limit=200)
    except Exception:  # noqa: BLE001 —— 查不到就照旧交（submit 自带 duplicate 兜底）
        return None
    for r in rows:
        if r.get("spec_hash") == h:
            return r
    return None


def submit_jobs(gaps: list[dict], *, cv: str | None = None, by: str = "GM", say=print,
                resolve=None) -> list[dict]:
    """给缺账的册交 uidsync 单。``cv`` 不给就按册用产出 main 包的那版（``cv_for``），给了就一律用它。"""
    from ..jobs import spec as SP
    from ..jobs import store as S
    out = []
    conn = S.connect()
    try:
        for m in gaps:
            bid = book_id_of(m["ws"])
            if not bid:
                say(f"跳过 {m['ws']}/{m['book']}：不知道书 ID")
                continue
            spec = SP.normalize({"kind": "uidsync", "book": m["book"], "cv": cv or cv_for(m["label"], resolve=resolve,
                                                                        pinned=m.get("pinned_cv"), ws=m["ws"]),
                                 "base": m["label"],
                                 "ws_glob": f"{bid}-*",
                                 "why": "字格身份账自检：main 包没入账（来源：执行方空闲时自动自检 guji uid audit --submit，非人工提交；失败单请告诉 GM）"})
            h = SP.spec_hash(spec)
            n_fail = _recent_failures(S, conn, bid, m["book"], h)
            if n_fail >= FAIL_COOLDOWN_N:
                say(f"跳过 {m['ws']}/{m['book']} {m['label']}：同单 {FAIL_COOLDOWN_H} 小时内已失败 {n_fail} 次，先查原因再手交（不循环重交）")
                continue
            nb = _base_failures(S, conn, bid, m["book"], m["label"])
            if nb >= BASE_FAIL_N:
                say(f"跳过 {m['ws']}/{m['book']} {m['label']}：同册同 main 包的 uidsync 单 {BASE_FAIL_H} 小时内已失败 {nb} 次（cv／指纹不同也算），"
                    f"停交并报：先查失败原因（看最近失败单的错误），账入了或 main 包换了才会再交")
                continue
            nh = _need_human_failures(S, conn, bid, m["book"], base=m["label"])
            if nh:
                say(f"跳过 {m['ws']}/{m['book']} {m['label']}：这册 {NEED_HUMAN_H} 小时内有 {nh} 张 uidsync 单因要人核的原因失败（退号被拦／旧字对不上／还原被挡页），"
                    "重交同样失败：先看最近失败单的错误。退号被拦、旧字对不上：核过用 --retire-list 或整册换包处理；"
                    "还原被挡页（--retire-list 解不了）：书线处理挡因（改挂卡或人裁、uid remap-page／align-page，或出改好的包标 main），"
                    "再手跑 guji uid sync <册> -w <工作区> --label <main 标签> 或手交 uidsync 单（手动不受停交限制）")
                continue
            bl = _base_inflight(S, conn, bid, m["book"], m["label"])
            if bl:
                say(f"跳过 {m['ws']}/{m['book']} {m['label']}：同册同 main 包的 uidsync 单 #{bl['id']}（{bl['status']}）还没跑完，不再塞")
                continue
            live = _inflight(S, conn, bid, m["book"], h)
            if live:
                say(f"跳过 {m['ws']}/{m['book']} {m['label']}：同单 #{live['id']}（{live['status']}）还没跑完，不重交")
                continue
            row = S.submit(conn, spec, h, by=by, why=spec.get("why"), priority=50)
            out.append({"book": m["book"], "ws": m["ws"], "job": row["id"], "dup": row.get("dup_status")})
            say(f"交单 #{row['id']} uidsync {m['ws']}/{m['book']} {m['label']}" + ("（已有同单）" if row.get("dup_status") else ""))
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    return out
