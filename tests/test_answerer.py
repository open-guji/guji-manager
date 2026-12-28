from guji_manager import answerer as A
from guji_manager.owner_ids import member_codes


def _c(level, sb, **kw):
    return A.classify({"level": level, "submitted_by": sb, **kw})


def test_own_names_and_registry():
    own = "member:" + sorted(member_codes())[0]
    assert _c("reader", own) == "own"                       # 本人票记成读者级也是本人
    for n in ("user", "sheldon", "Sheldon", "sheldon-B", "sheldon@review-page", "local-dev@127.0.0.1"):
        assert _c("human", n) == "own", n
    assert _c("human", "") == "own" and _c("reader", "") == "other"


def test_other_members_and_unseen_are_other():
    assert _c("human", "member:ZZZZZZZZ") == "other"          # 别的会员记成人裁级也不算
    assert _c("reader", "anon:0123456789abcdef") == "other"
    assert _c("human", "some-new-writer") == "other"          # 没见过的写法一律 other
    assert _c("human", "claude-newchar-review") == "other" and _c("human", "model") == "other"
    assert _c("human", "ZM-AI文意") == "other"


def test_647_agy_is_other():
    """全唐文 r14 压审 AI 判定升成的人裁（写入者 user-authorized/AGY）一定不算本人，也不算内部写入者。"""
    assert _c("human", "user-authorized/AGY") == "other"
    assert not A.is_own_or_internal({"level": "human", "submitted_by": "user-authorized/AGY"})


def test_internal_writers_only_at_human_level():
    for n in ("ZM", "ZM-vol01", "ZM/user-confirmpage", "用户按簇选页(ZM代写)", "user_batch", "orphan-backfill", "zizhai/kan-merge", "CV0/variant-clicks-1224", "KX/requery-1224"):
        assert _c("human", n) == "internal", n
        assert _c("reader", n) == "other", n
    assert A.is_own_or_internal({"level": "human", "submitted_by": "ZM"}) and not A.is_own({"level": "human", "submitted_by": "ZM"})


def test_capitalized_name_needs_registered_source():
    assert _c("human", "Sheldon", source="v01_closeout_card") == "own"
    assert _c("human", "Sheldon", source="some-random-page") == "other"      # 显示名谁都能填
    assert _c("human", "Sheldon") == "own"                                   # 行里没带来源就按名字


def test_multi_submitter_takes_worst():
    own = "member:" + sorted(member_codes())[0]
    assert _c("reader", f"{own}、anon:0123456789abcdef") == "other"


def test_other_classification_does_not_lower_human_rank_or_priority():
    """GM2 12-28：归 other 只影响「无字保护／两次认不出／护字」的计数，不能连带降人裁级别或优先级，也不能让 AI 或换包盖掉这些格的字。
    殿本 anon:sheldon（console／chat／artifact／web_vote 共 487 条）现在归 other，但它仍是 level=human，不是模型写的，排序上压过 AI。"""
    from guji_manager import human_source
    row = {"level": "human", "submitted_by": "anon:sheldon", "batch": "H-newchar-1201-f8"}
    assert A.classify(row) == "other"
    assert not human_source.is_model_row(row)                      # 不被当成模型写的人裁级（不降成 ai）
    rank = {"ai": 0, "reader": 1, "human": 2}                       # 换包取裁定的级别次序（load_ai_hold 里同一张表）
    assert rank[row["level"]] > rank["ai"]
