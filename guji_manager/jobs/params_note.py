"""单子 params 覆盖了书层没写的键：提示，不拦（CV0 12-01）。

起因：全唐文 031–060 切分尾巴补跑单把 `cell_shrink.manual_ink_fit: true` 只写在单子 params，书层没写。产物按单子
参数出，书层却复现不出这份产物：`guji status`／close-check 按书层算指纹会判过期（一重跑就把开关丢了），冻结包按这份
产物打、bench 按书层现跑也对不上（cv #2424 `frozen_config_drift`）。消法是把键写进书层；这里只负责把它亮出来——
交单时打一行、单子结果里记一笔（`check/params_not_in_book`）、存包的说明里带上，护栏总表据此把冻结包漂移单列
「单子层开关未入书层」，不归「书层换钉·需重冻」。

只看「键」：书层（组、基础配置、册 yaml，不含运行覆盖）任一层写了这个步骤的这个键就算写了，值不同不算（那是有意盖书层）。
收尾步旧名 `seed_admit` 与现名 `char_decide` 当同一步。
"""
from __future__ import annotations

import json
import re

#: 收尾步新旧名（P3a-3）：两边写哪个都算同一步
_ALIASES = {"seed_admit": "char_decide"}

#: 执行方 venv 里跑：打出各书层的 params（不含运行覆盖），`[[层名, {step: {键: 值}}], …]`
LAYERS_PROBE = (
    "import sys,json\n"
    "from open_guji_cv.core.book import _book_yaml_path\n"
    "from open_guji_cv.core.book_config import layers\n"
    "ls=layers(_book_yaml_path(sys.argv[1]),apply_override=False)\n"
    "print(json.dumps([[n,((l or {}).get('params') or {}) if isinstance(l,dict) else {}] for n,l in ls],"
    "ensure_ascii=False,default=str))\n")

#: 写进存包说明的前缀（护栏总表按它认）
NOTE_TAG = "单子层参数未入书层："


def _step(s: str) -> str:
    return _ALIASES.get(s, s)


def written_keys(layers: list) -> dict[str, set[str]]:
    """各书层 params 里写过的键：{步: {键…}}（层名为「运行覆盖」的跳过）。"""
    out: dict[str, set[str]] = {}
    for name, params in layers or []:
        if name == "运行覆盖" or not isinstance(params, dict):
            continue
        for sid, kv in params.items():
            if isinstance(kv, dict):
                out.setdefault(_step(sid), set()).update(kv)
    return out


def not_in_book(params: dict | None, layers: list) -> dict[str, list[str]]:
    """单子 params 里书层没写的键：{步: [键…]}（按步、键排序）；都写了回空字典。"""
    have = written_keys(layers)
    out: dict[str, list[str]] = {}
    for sid, kv in (params or {}).items():
        if not isinstance(kv, dict):
            continue
        miss = sorted(k for k in kv if k not in have.get(_step(sid), set()))
        if miss:
            out[sid] = miss
    return dict(sorted(out.items()))


def fmt(miss: dict[str, list[str]]) -> str:
    """{步: [键]} → 「步.键、步.键」。"""
    return "、".join(f"{s}.{k}" for s, ks in miss.items() for k in ks)


def message(book: str, miss: dict[str, list[str]]) -> str:
    return (f"⚠ 单子 params 覆盖了书层没写的键（{book}）：{fmt(miss)}。产物按单子参数出，书层复现不出："
            "guji status／close-check 会判过期、冻结包与 bench 对不上；请把这些键写进书层（不拦本单）")


def parse_probe(out: str) -> list | None:
    """LAYERS_PROBE 的输出 → 层列表；读不出回 None。"""
    for ln in reversed((out or "").strip().splitlines()):
        ln = ln.strip()
        if ln.startswith("["):
            try:
                v = json.loads(ln)
            except ValueError:
                return None
            return v if isinstance(v, list) else None
    return None


def local_layers(book: str) -> list | None:
    """交单机本地读得到这册配置时给出各层（不含运行覆盖）；读不到回 None（交单机常没有书仓，执行方会再核）。"""
    try:
        from .._cv import book_config_layers as layers
        from .._cv import book_yaml_path
        p = book_yaml_path(book)
        if not p.exists():
            return None
        return [[n, ((ly or {}).get("params") or {}) if isinstance(ly, dict) else {}]
                for n, ly in layers(p, apply_override=False)]
    except Exception:  # noqa: BLE001 — 只是提示，读不到就不提示
        return None


_NOTE_RE = re.compile(re.escape(NOTE_TAG) + r"([^；（）]+)")
_JOB_RE = re.compile(r"任务 #(\d+)）\s*$")


def note_keys(note: str) -> dict[str, list[str]]:
    """存包说明里带的「单子层参数未入书层：步.键、步.键」→ {步: [键]}。"""
    m = _NOTE_RE.search(note or "")
    if not m:
        return {}
    out: dict[str, list[str]] = {}
    for x in m.group(1).split("、"):
        s, _, k = x.strip().partition(".")
        if s and k:
            out.setdefault(s, []).append(k)
    return out


def note_job(note: str) -> int | None:
    """存包说明末尾的「（任务 #N）」→ N。"""
    m = _JOB_RE.search((note or "").strip())
    return int(m.group(1)) if m else None
