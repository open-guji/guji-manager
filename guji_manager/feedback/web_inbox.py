"""网站收件箱 ``web_inbox``（中心库 D1，Worker ``GET /v1/web/inbox``）读取：网站票、改字意见的新来源（A20，11-21）。

网站边缘函数在写 KV 的同时把同一份记录写进 D1 表 ``web_inbox``（过渡期双写，之后淘汰 KV）：

    GET /v1/web/inbox?kind=&book=&after=<seq>&limit=<≤500>
      → {items:[{seq, kind, key, book, ts, value}], next, hasMore}

``key`` 是网站 KV 的原键，``value`` 是写进 KV 的那份记录；同键再写覆盖（换新 seq）。所以这里取出来的 ``value``
与 ``--from-kv`` 管理读、中心库快照（``feedback/lists/web/<书>/…jsonl``）是同一份东西，下游照旧处理。

精校票两种键（A20 交接文档；M10 交接）：

- 按条目 ``cr:i:<书>:<条目>:<voter>`` ＝ ``/api/cellreview?items=1&book=`` 读到的（现行，网站 11-27 起只写这一种）；
- 按单版 ``cr:<rev>:<书>:<格>:<voter>``：已退役，旧票 986 张只读留在库里，本模块不再读（2026-11-29）。

改字／一段／专名（``kind=charfix``；2027-01-01 起 Worker 存成 feedback 行，读出形状不变）的值是 ``fixes.jsonl`` 的一行（``cf:``／``cs:``／``ce:`` 键）。

**排序**：KV 列键按键名字典序回，这里也按 ``key`` 排，让产出与 ``--from-kv`` 逐字节一致（同格同来源取最新时，
时间相同才看先后）。读令牌：``GUJI_DATA_TOKEN``、``GUJI_DATA_TOKEN_PROD``、``GUJI_DATA_TOKEN_READ`` 依次试，401 换下一把
（同 ``datastore.d1conn``）；网站令牌 ``CELLREVIEW_TOKEN`` 读不了这里。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

KINDS = ("cellreview", "charfix", "thread", "feedback", "released_wrong", "pick2")
TOKEN_ENVS = ("GUJI_DATA_TOKEN", "GUJI_DATA_TOKEN_PROD", "GUJI_DATA_TOKEN_READ")   # 缺省；实际以 databases.toml [webinbox] 为准
PAGE = 500
RETRIES = 6          # 5xx／超时重试次数（含首次），间隔 RETRY_WAIT×第几次 秒
RETRY_WAIT = 3
_UA = {"User-Agent": "open-guji-manager/web-inbox"}


def base_url() -> str:
    from .. import dbconfig
    return dbconfig.url("webinbox") or "https://data.open-guji.com"


def _tokens(token_env: str | None = None) -> list[str]:
    from .. import dbconfig
    names = [token_env] if token_env else (dbconfig.token_names("webinbox") or list(TOKEN_ENVS))
    out = []
    for n in names:
        t = os.environ.get(n or "")
        if t and t not in out:
            out.append(t)
    if not out:
        raise SystemExit(f"读网站收件箱要中心库读令牌（{'、'.join(names)}）")
    return out


#: 网站精校票（按条目记）12-13 起存 text_decision，seq 取 BALLOT_SEQ_BASE＋落库序号（比 web_inbox 的 seq 大得多，一个游标管两处）
BALLOT_SEQ_BASE = 10 ** 9
from ..textid import WS_ALIAS  # noqa: E402,F401  旧工作区名 → 书 ID（共用，见 textid）

#: 各工作区网站票的最大落库序号（游标/闸用，只扫 text_decision_to_confirm 局部索引，几千个条目，不整表读）。
#: 票被 editor 确认后会离开这个索引，最大值只会变小，闸只看「是否比游标大」，不受影响。
BALLOT_TOPS_SQL = ("SELECT ws, MAX(rowid) FROM text_decision "
                   "WHERE level = 'reader' AND confirmed = 0 AND source = 'web_ballot' GROUP BY ws")


def ballot_tops(rows) -> dict[str, int]:
    """``BALLOT_TOPS_SQL`` 的结果行 ``(ws, max_rowid)`` → ``{网站书 ID: BALLOT_SEQ_BASE＋max_rowid}``（与 ``fetch`` 的 seq 同一口径）。"""
    return {ws: BALLOT_SEQ_BASE + int(m or 0) for ws, m in rows if ws}


def vote_time(vote: dict) -> int:
    """这张票的点选时刻（毫秒）：优先 ``t``（网站 12-22 起带，用户点选的那一刻；同字歸並一次确认的几十格 t 相同），没有 t 的旧票用 ``ts``。
    t 容忍毫秒／秒（<1e11 当秒）／ISO 字符串；读不出就退回 ts。"""
    t = vote.get("t")
    try:
        if isinstance(t, str) and not t.strip().lstrip("-").replace(".", "", 1).isdigit():
            import datetime as _dt
            return int(_dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() * 1000)
        if t is not None and t != "":
            f = float(t)
            if f > 0:
                return int(f * 1000) if f < 1e11 else int(f)
    except (ValueError, TypeError, OverflowError):
        pass
    return int(vote.get("ts") or 0)


def fetch_ballots(book: str = "", after: int = 0, token_env: str | None = None, client=None) -> tuple[list[dict], int]:
    """网站精校票（text_decision 里 source=web_ballot 的读者行）还原成 web_inbox 行的样子：
    ``{kind:'cellreview', key:<原键>, book, value:<整张票>, ts, seq}``，同原键只留最新一张（同 web_inbox 同键覆盖的口径）。
    value 里多一个 ``_td: {ws, id}``，指回 text_decision 的行。``book`` 是网站书 ID；不给就读所有工作区。"""
    from ..decisions_client import DecisionsClient
    dc = client or DecisionsClient(token=_tokens(token_env)[0] if token_env else None)
    since = max(0, int(after) - BALLOT_SEQ_BASE)
    if book:
        wss = [WS_ALIAS.get(book, book)]
    else:
        from ..datastore.d1conn import HttpBackend
        _, rs = HttpBackend().read("SELECT ws FROM workspaces ORDER BY ws", [])
        wss = [r[0] for r in rs]
    latest: dict[str, dict] = {}
    top = int(after)
    for ws in wss:
        for r in dc.iter_ballots(ws, since):
            ex = r.get("extra") or {}
            vote, key = ex.get("_vote"), ex.get("_key")
            if not isinstance(vote, dict) or not key:
                continue
            seq = BALLOT_SEQ_BASE + int(r["seq"])
            top = max(top, seq)
            vt = vote_time(vote)
            row = {"kind": "cellreview", "key": key, "book": str(vote.get("book") or ""),
                   "value": {**vote, **({"ts": vt, "ts_srv": vote.get("ts")} if vote.get("t") is not None and vt != int(vote.get("ts") or 0) else {}),
                             "_td": {"ws": ws, "id": r["id"]}},
                   "ts": vt, "seq": seq}
            old = latest.get(key)
            if old is None or (row["ts"], row["seq"]) >= (old["ts"], old["seq"]):
                latest[key] = row
    return list(latest.values()), top


def fetch(kind: str, book: str = "", after: int = 0, token_env: str | None = None, base: str | None = None,
          opener=urllib.request.urlopen, limit: int = PAGE, sleep=time.sleep) -> tuple[list[dict], int]:
    """按 seq 增量读全（翻页到 hasMore=false）。返回 (行, 读到的最大 seq；一行没有就是 after)。读失败直接抛。

    ``kind=cellreview`` 的按条目票（键 ``cr:i:``）12-13 起存在 text_decision，这里合并读：web_inbox 里的行（老按批号票、补描述 ``ud:``、
    还没清的旧按条目票）＋ text_decision 的网站票，同键取新（seq 加了 BALLOT_SEQ_BASE，``after`` 一个游标管两处）。"""
    if kind == "cellreview":
        leg, lseq = _fetch_inbox(kind, book, min(int(after), BALLOT_SEQ_BASE - 1), token_env, base, opener, limit, sleep) if int(after) < BALLOT_SEQ_BASE else ([], int(after))
        bal, bseq = fetch_ballots(book, after, token_env)
        # 同键取更新的一张（时间相同取 text_decision 的）：web_inbox 里还留着的旧票与回填过去的是同一张，换新后到 web_inbox 的（迁移窗口内）也不丢
        by_key = {r["key"]: r for r in leg}
        for r in bal:
            o = by_key.get(r["key"])
            if o is None or r["ts"] >= int(o.get("ts") or 0):
                by_key[r["key"]] = r
        return list(by_key.values()), max(lseq, bseq)
    return _fetch_inbox(kind, book, after, token_env, base, opener, limit, sleep)


def _fetch_inbox(kind: str, book: str, after: int, token_env: str | None, base: str | None,
                 opener, limit: int, sleep) -> tuple[list[dict], int]:
    if kind not in KINDS:
        raise ValueError(f"kind 须是 {'、'.join(KINDS)}：{kind}")
    base = (base or base_url()).rstrip("/")
    toks = _tokens(token_env)
    rows: list[dict] = []
    cur = int(after)
    while True:
        q = {"kind": kind, "after": str(cur), "limit": str(limit), **({"book": book} if book else {})}
        url = f"{base}/v1/web/inbox?{urllib.parse.urlencode(q)}"
        d = None
        for i, t in enumerate(toks):
            req = urllib.request.Request(url, headers={**_UA, "Authorization": f"Bearer {t}"})
            for k in range(RETRIES):               # 读是幂等的：5xx／429／超时／断连重试（12-01 Worker 访问 D1 随机 500，约一半请求失败）
                try:
                    with opener(req, timeout=60) as r:
                        d = json.load(r)
                    break
                except urllib.error.HTTPError as e:
                    if (e.code >= 500 or e.code == 429) and k + 1 < RETRIES:
                        sleep(RETRY_WAIT * (k + 1)); continue
                    if e.code == 401 and i + 1 < len(toks):
                        break
                    raise SystemExit(f"读网站收件箱失败：HTTP {e.code}（{url.split('?')[0]}）") from e
                except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                    if k + 1 < RETRIES:
                        sleep(RETRY_WAIT * (k + 1)); continue
                    raise SystemExit(f"读网站收件箱失败：{type(e).__name__}: {e}（{url.split('?')[0]}）") from e
            if d is not None:
                break
        items = (d or {}).get("items") or []
        rows += items
        if items:
            cur = max(cur, max(int(r["seq"]) for r in items))
        if not d.get("hasMore"):
            return rows, cur
        nxt = d.get("next")
        if nxt is None or int(nxt) <= int(q["after"]):
            raise SystemExit(f"读网站收件箱翻页游标不前进（after={q['after']}，next={nxt}）")
        cur = max(cur, int(nxt))


def is_tombstone(r: dict) -> bool:
    """墓碑（A20 11-21）：网站删了 KV 键（撤票、站方删除），收件箱同 kind＋key 写 ``value.deleted: true``。读到跳过，
    等同 KV 里这个键已不存在。"""
    return (r.get("value") or {}).get("deleted") is True


def live_rows(rows: list[dict]) -> list[dict]:
    """去掉探测条目（``probe:`` 键）与墓碑，按键排序（同 KV 列键顺序）。"""
    return sorted((r for r in rows if not r["key"].startswith("probe:") and not is_tombstone(r)), key=lambda r: r["key"])


def _sorted_values(rows: list[dict], pred) -> list[dict]:
    return [r["value"] for r in live_rows(rows) if pred(r["key"])]


def item_votes(rows: list[dict], book: str) -> list[dict]:
    """按条目记的票（``cr:i:<书>:``），同 ``/api/cellreview?items=1&book=``。"""
    pre = f"cr:i:{book}:"
    return _sorted_values(rows, lambda k: k.startswith(pre))


def by_value(rows: list[dict]) -> list[dict]:
    """不看键前缀、取全部活行的值（released_wrong 这类无条目的票）。"""
    return [r["value"] for r in live_rows(rows)]


def fix_values(rows: list[dict]) -> list[dict]:
    """改字／一段／专名的 KV 原值（``fixes.jsonl`` 的行）。"""
    return _sorted_values(rows, lambda k: True)


def by_prefix(kind: str, prefix: str, token_env: str | None = None, **kw) -> list[dict]:
    """不按书过滤、按键前缀取（A20 11-21：``thread`` 等值里没有 ``book``／``book_id`` 的，表里 book 为空，按书读不到）。
    返回值（已去墓碑、探测条目，按键排序）。"""
    rows, _ = fetch(kind, "", token_env=token_env, **kw)
    return _sorted_values(rows, lambda k: k.startswith(prefix))
