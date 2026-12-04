"""网站收件箱 ``web_inbox``（中心库 D1，Worker ``GET /v1/web/inbox``）读取：网站票、改字意见的新来源（A20，11-21）。

网站边缘函数在写 KV 的同时把同一份记录写进 D1 表 ``web_inbox``（过渡期双写，之后淘汰 KV）：

    GET /v1/web/inbox?kind=&book=&after=<seq>&limit=<≤500>
      → {items:[{seq, kind, key, book, ts, value}], next, hasMore}

``key`` 是网站 KV 的原键，``value`` 是写进 KV 的那份记录；同键再写覆盖（换新 seq）。所以这里取出来的 ``value``
与 ``--from-kv`` 管理读、中心库快照（``feedback/lists/web/<书>/…jsonl``）是同一份东西，下游照旧处理。

精校票两种键（A20 交接文档；M10 交接）：

- 按条目 ``cr:i:<书>:<条目>:<voter>`` ＝ ``/api/cellreview?items=1&book=`` 读到的（现行，网站 11-27 起只写这一种）；
- 按单版 ``cr:<rev>:<书>:<格>:<voter>``：已退役，旧票 986 张只读留在库里，本模块不再读（2026-11-29）。

改字／一段／专名（``kind=charfix``）的值是 ``fixes.jsonl`` 的一行（``cf:``／``cs:``／``ce:`` 键）。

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

KINDS = ("cellreview", "charfix", "thread", "feedback", "released_wrong")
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


def fetch(kind: str, book: str = "", after: int = 0, token_env: str | None = None, base: str | None = None,
          opener=urllib.request.urlopen, limit: int = PAGE, sleep=time.sleep) -> tuple[list[dict], int]:
    """按 seq 增量读全（翻页到 hasMore=false）。返回 (行, 读到的最大 seq；一行没有就是 after)。读失败直接抛。"""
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


# ---- 对账（双写期：KV 管理读 vs 收件箱）----

def vote_id(v: dict) -> str:
    """一票的身份（KV 键去掉前缀后的部分）：条目票 ``i:<条目>:<voter>``，单版票 ``<rev>:<格>:<voter>``。"""
    if v.get("item"):
        return f"i:{v['item']}:{v.get('voter')}"
    return f"{v.get('rev')}:{v.get('a')}:{v.get('voter')}"
