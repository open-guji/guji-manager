"""`guji exclusion-lift [--write]`：现算 cv 的排除失效名单（见 `feedback/exclusion_lift.py`）。重放、换包开跑前跑一次。"""
from __future__ import annotations


def cmd_exclusion_lift(args) -> None:
    from .feedback.exclusion_lift import build_lift, summary, write_lift
    from .exclusion_page import default_sha_of
    try:
        doc = build_lift(args.exclusions, sha_of=default_sha_of(), books=args.book or None)
    except Exception as e:  # noqa: BLE001  读不到事件日志或排除名单：拒绝写，退出码非 0（GM4 2089）
        raise SystemExit(f"✗ 排除失效名单没写：{type(e).__name__}：{e}") from e
    print(summary(doc))
    if args.write:
        print(f"✓ 写入 {write_lift(doc, args.exclusions)}")
    else:
        print("（只算不写；加 --write 才写进工作区）")


def add_parser(sub) -> None:
    p = sub.add_parser("exclusion-lift", help="[v2] 现算 cv 的排除失效名单（重放、换包护真字：认不出而书文是真字等格不按排除名单排除）")
    p.add_argument("--exclusions", default=None, help="排除名单路径，缺省工作区 config/crop_exclusions.jsonl")
    p.add_argument("--book", action="append", help="只算这几册（缺省名单里有 figure 行的册）")
    p.add_argument("--write", action="store_true", help="写进名单同目录的 exclusion_lift.json")


COMMANDS = {"exclusion-lift": (add_parser, cmd_exclusion_lift)}


def _provider(path) -> None:
    """cv 在名单缺、过旧、名单变了时回头调：现算并写（重放、换包、执行机、定时任务只要经 `guji`／加载了本插件就自动覆盖）。"""
    from .exclusion_page import default_sha_of
    from .feedback.exclusion_lift import build_lift, summary, write_lift
    doc = build_lift(path, sha_of=default_sha_of())
    write_lift(doc, path)
    print("   " + summary(doc))


try:                                   # 插件一加载就把现算入口交给 cv（cv 不引用 manager 代码；没装 cv 的环境略过）
    from open_guji_cv.clustering import exclusion_lift as _cv_lift
    _cv_lift.register_provider(_provider)
except Exception:  # noqa: BLE001
    pass
