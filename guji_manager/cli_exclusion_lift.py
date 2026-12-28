"""`guji exclusion-lift [--write]`：现算 cv 的排除失效名单（见 `feedback/exclusion_lift.py`）。重放、换包开跑前跑一次。"""
from __future__ import annotations


def cmd_exclusion_lift(args) -> None:
    from .feedback.exclusion_lift import build_lift, summary, write_lift
    from .exclusion_page import default_sha_of
    doc = build_lift(args.exclusions, sha_of=default_sha_of(), books=args.book or None)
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
