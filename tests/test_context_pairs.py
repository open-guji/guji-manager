"""纯文意字组表（tools/dianjiao/context_pairs.py）：己已巳、日曰 不被易混守卫／异体闸挡，其余对照拦。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao"))
import confuse_guard as CG  # noqa: E402
import context_pairs as CP  # noqa: E402


def test_load_and_symmetry():
    cp = CP.load(book="全唐文")
    assert CP.is_context(cp, "已", "巳") and CP.is_context(cp, "巳", "已") and CP.is_context(cp, "日", "曰")
    assert not CP.is_context(cp, "日", "目")
    assert CP.load(book="史記") == CP.load()                            # 所有书并缺省表（Sheldon 12-01）；没有书表的书＝缺省表
    assert CP.is_context(cp, "汩", "汨") and not CP.is_context(CP.load(), "汩", "汨")   # 书表（全唐文.tsv）只加不减
    assert all(CP.is_context(cp, a, b) for a, bs in CP.load().items() for b in bs)
    assert CP.is_context(CP.load(book="史記"), "己", "巳")


def test_gate_exempts_only_context_pairs():
    cp = CP.load(book="全唐文")
    guard = lambda ai, oth: CG.blocked(ai, oth)  # noqa: E731
    variant = lambda ai, oth: ai == "已" and "巳" in oth  # 异体表里 已巳 互为异体  # noqa: E731
    assert CP.gate_blocked("已", ["巳", "已"], [variant]) is True       # 不给纯文意表：异体闸照拦
    assert CP.gate_blocked("已", ["巳", "已"], [guard, variant], cp) is False
    assert CP.gate_blocked("十", ["千", "十"], [guard], cp) is True


def test_confuse_guard_all_books_context():
    """己已巳、日曰 所有书都放过（史記、没书名也一样），其余易混对照拦。"""
    for bk in ("史記", "全唐文", "殿本", "default", "脉经"):
        assert not CG.blocked("已", ["巳"], bk) and not CG.blocked("日", ["曰"], bk) and not CG.blocked("己", ["已", "巳"], bk)
        assert CG.blocked("十", ["千"], bk)


def test_book_table_only_adds(tmp_path, monkeypatch):
    monkeypatch.setattr(CP, "HERE", tmp_path)
    (tmp_path / "某书.tsv").write_text("pair\ta\tb\n末未\t末\t未\n", encoding="utf-8")
    cp = CP.load(book="某书")
    assert CP.is_context(cp, "末", "未") and CP.is_context(cp, "已", "巳")   # 缺省表仍在


def test_attribution_merge(tmp_path):
    f = tmp_path / "pa.yaml"
    f.write_text("schema: pair_attribution/1\npairs:\n  末未: {attr: context}\n  淸清: {attr: shape}\n", encoding="utf-8")
    cp = CP.load(book="全唐文", attribution=f)
    assert CP.is_context(cp, "末", "未") and not CP.is_context(cp, "淸", "清")


def test_attribution_from_env(tmp_path, monkeypatch):
    f = tmp_path / "pa.yaml"
    f.write_text("schema: pair_attribution/1\npairs:\n  末未: {attr: context}\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_PAIR_ATTRIBUTION", str(f))
    assert CP.is_context(CP.load(book="史記"), "末", "未")
    monkeypatch.delenv("GUJI_PAIR_ATTRIBUTION")
    assert not CP.is_context(CP.load(book="史記"), "末", "未")
