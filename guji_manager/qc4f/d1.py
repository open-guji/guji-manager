"""D1 SQL Worker 只读客户端（仅用标准库，不打印任何令牌）。

重要安全边界（2026-12-28 殿本事故复盘）：
- 本模块**严禁提供任何写库能力**。绕过正常推库流程直连 `/v1/sql` 写 `verdicts` 或
  `glyph_instances`，不会更新文件校验值与收尾元数据，会导致执行机拉库校验失败、整部书派单暂停。
- `qc4f` 所有检查均严格只读；需要改库的候选（如 `raw.u` 回填或 `manual-cells` 钉子）
  只导出 JSON/TSV 计划文件，必须交由官方推库/导入命令写入并完成校验值更新与收尾。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "https://data.open-guji.com"


def _read_token() -> str:
    val = os.environ.get("GUJI_DATA_TOKEN_READ", "").strip()
    if not val:
        val = os.environ.get("GUJI_DATA_TOKEN_PROD", "").strip()
    if not val:
        raise RuntimeError("缺少环境变量 GUJI_DATA_TOKEN_READ（严禁在日志中打印令牌值）")
    return val


def _assert_read_only_sql(sql: str) -> None:
    stripped = sql.lstrip().upper()
    if not (stripped.startswith("SELECT ") or stripped.startswith("WITH ")):
        raise ValueError("qc4f D1 客户端严格只读：仅允许 SELECT / WITH 查询")


def _normalize_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """兼容 `/v1/sql` 的 `columns + rows` 二维数组返回与字典行返回。"""
    rows: Any = []
    cols: Any = None
    if "rows" in data and isinstance(data["rows"], list):
        rows = data["rows"]
        cols = data.get("columns")
    else:
        results = data.get("results") or []
        if results and isinstance(results, list) and isinstance(results[0], dict):
            first = results[0]
            rows = first.get("rows") or first.get("results") or []
            cols = first.get("columns")
    if not rows:
        return []
    if isinstance(rows[0], dict):
        return rows
    if isinstance(cols, list) and cols:
        return [dict(zip(cols, r)) for r in rows]
    return rows


def query_sql(
    sql: str,
    params: list[Any] | None = None,
    *,
    src: str = "query",
    branch: str = "main",
    base_url: str = DEFAULT_BASE_URL,
    timeout: int = 60,
    retries: int = 3,
) -> list[dict[str, Any]]:
    """执行单条只读 SELECT 并返回行字典列表。"""
    _assert_read_only_sql(sql)
    url = f"{base_url.rstrip('/')}/v1/sql?branch={branch}"
    body = json.dumps({"query": {"sql": sql, "params": params or []}}, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {_read_token()}",
        "Content-Type": "application/json",
        "x-guji-src": f"qc4f/{src}",
        "User-Agent": "guji-manager-qc4f/0.1",
    }
    last_err: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw) if raw else {}
                break
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (409, 429, 500, 502, 503, 504) and attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            detail = e.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"D1 HTTP {e.code} ({src}): {detail}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"D1 网络错误 ({src}): {e}") from e
    else:
        raise RuntimeError(f"D1 请求失败 ({src}): {last_err}")

    return _normalize_rows(data)
