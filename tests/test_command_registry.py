"""命令登记表的快照：`commands.COMMANDS` 统一 `**mod.COMMANDS` 合并（12-07 深度清理二期），命令名一个不少一个不多；
`guji-manager` 的模块入口与 `steps.PASSTHROUGH` 同一张表。加、删命令时连同这里的快照一起改。"""

from __future__ import annotations

import pytest

from guji_manager import cli, commands, steps

#: 12-07 改造前从 dev 记下的 83 条（含步前缀 start／text／feedback／output 与 PASSTHROUGH）
SNAPSHOT = {
    "archive", "audit", "bench", "book-check", "book-effective", "cache", "cellvotes", "pick2", "central-gc", "char-diff", "check", "close-check",
    "closeout", "code", "collate", "cut-health", "juanti-check", "collation-report", "collect", "config", "config-group", "corpus", "crops", "ctx-ruling", "cluster",
    "datastore", "db", "env-check", "policy", "entity", "eval", "events", "exit-check", "exp", "export", "family", "feedback", "final-review", "font", "mirror",
    "freeze", "exclusion-lift", "glyph-db", "glyphlib", "gold", "groups", "human-conflicts", "iterate", "job", "land", "land-web", "fmt-land", "decision", "launch",
    "live-check", "model", "near-wenyi", "jiaoji", "new", "new-book", "online-lists", "opinions", "output", "page-edges", "page-zero-check", "cell", "pagekinds-detect", "pagekinds", "pair-attr", "pending",
    "pending-parity", "pending-settle", "pending-stats", "perf", "pins-ingest", "pins-sample", "pinstate", "product",
    "products", "progress", "progress-sync", "promote", "pua-table", "punct", "publish-batch", "recheck",
    "recut-precheck", "ref-accuracy", "refvotes", "rekey-cells", "rerun", "review-pages", "round-check", "rulings-hits", "seg", "snap",
    "source", "stage-export", "start", "suggest", "swap", "text", "triage", "uid", "vol-key", "wenyi-batch", "wenyi-from-events", "basis-supplement", "pair-clf-watch",
}


def test_command_names_unchanged():
    got = set(commands.COMMANDS)
    assert got == SNAPSHOT, f"多了 {sorted(got - SNAPSHOT)}，少了 {sorted(SNAPSHOT - got)}（有意的就改快照）"


@pytest.mark.parametrize("name,mod,fn", [
    ("opinions", "guji_manager.cli_opinions", "cmd_opinions"),
    ("source", "guji_manager.cli_source", "cmd_source"),
    ("cellvotes", "guji_manager.cli_cellvotes", "cmd_cellvotes"),
    ("refvotes", "guji_manager.cli_refvotes", "cmd_refvotes"),
    ("land-web", "guji_manager.land_web", "cmd_land_web"),
    ("freeze", "guji_manager.cli_freeze", "cmd_freeze"),
])
def test_former_hand_wired_commands_keep_handlers(name, mod, fn):
    h = commands.COMMANDS[name][1].__wrapped__          # 外层是 _dry_aware
    assert (h.__module__, h.__name__) == (mod, fn)


def test_guji_manager_subcommands_follow_passthrough(capsys):
    with pytest.raises(SystemExit):
        cli.main(["-h"])
    out = capsys.readouterr().out
    choices = out.split("{", 1)[1].split("}", 1)[0].split(",")
    assert choices == ["version", "check", *steps.PASSTHROUGH, *cli.EXTRA]
    # 改造前 guji-manager 手写的那几条一条不能少
    assert {"pending-stats", "central-gc", "triage", "review-pages", "progress-sync", "iterate", "suggest",
            "pair-attr", "final-review", "api"} <= set(choices)


def test_guji_manager_passes_rest_to_module(monkeypatch):
    seen = {}
    monkeypatch.setitem(steps.PASSTHROUGH, "pair-attr", ("guji_manager.pair_attribution:main", "x"))
    from guji_manager import pair_attribution
    monkeypatch.setattr(pair_attribution, "main", lambda argv: seen.setdefault("argv", argv) and 7)
    assert cli.main(["pair-attr", "--foo", "bar"]) == 7
    assert seen["argv"] == ["--foo", "bar"]
