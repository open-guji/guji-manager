"""册名规整：账入口（advance／init／sync）把传进来的册名按册 yaml 换成现名。

单独成模块：要用 ``u_migrate``（它又 import ``uid.ledger``），放进 ``ledger`` 会成 import 环（tests/test_import_cycles）。"""
from __future__ import annotations

from pathlib import Path

from .ledger import default_root


def canon_book(book: str, root: Path | str | None = None) -> str:
    """册名按册 yaml（``books/*.yaml`` 的现名与 ``aliases``，认法同 ``jobs.book_check.resolve_name``）规整成现行写法。

    账文件名、行里的 ``book``、格号的册段、行 id 都由册名拼出；传进来的是旧名（``01`` 而现名 ``1``）会写出两种写法并存的账
    （朱楓林集册 1，12-06 advance／12-07 promote：同一页入了两行，键 ``01:`` 与 ``1:`` 混写，推库撞同主键）。
    所以 advance／init／sync 入口都先过这里。找不到册 yaml、认不出（含非数字册名）一律原样返回。"""
    book = str(book)
    try:
        from ..jobs.book_check import resolve_name
        from ..u_migrate import books_table
        fb = (Path(root).parent if root else default_root().parent)
        table = books_table(fb)
        name = resolve_name(book, table)[0] if table else None
    except Exception:  # noqa: BLE001 —— 认不了就原样，不挡入账
        return book
    return name or book
