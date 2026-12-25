import io

import pytest

from guji_manager import cli_env_check, secret_mask

PAT = "github_pat_" + "A1b2C3d4E5" * 5
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdEFGH1234"


def test_mask_positive_cases_all_hidden():
    cases = [
        f"GUJI_API={PAT}",                              # 名字不含 TOKEN，靠 API 与值形状
        f"git clone https://x-access-token:{PAT}@github.com/a/b",
        "remote: https://user:pw123456@github.com/o/r.git",
        f"Authorization: Bearer {JWT}",
        f"ghp_{'a1B2' * 6}",
        f"SECRETS_AGE_KEY=AGE-SECRET-KEY-{'Q' * 30}",
        f"JOBSDB_TOKEN_RW='{JWT}'",
        "DATABASE_URL=postgres://u:p@h/db",
    ]
    for c in cases:
        out = secret_mask.mask(c)
        for frag in (PAT, JWT, "pw123456", "a1B2a1B2", "QQQQQQ", "u:p@h"):
            assert frag not in out, (c, out)
        assert "***" in out


def test_mask_negative_cases_unchanged():
    for c in ["第 3 册 p12 已存包 cv0.12.17", "GUJI_JOBS_WHO=GM2", "key_page=12 pages=3", "状态: ok  token 数 3",
              "https://github.com/open-guji/guji-manager", "已设 GUJI_DATA_TOKEN"]:
        assert secret_mask.mask(c) == c, c


def test_mask_is_idempotent():
    s = secret_mask.mask(f"X_TOKEN={PAT} and {JWT}")
    assert secret_mask.mask(s) == s


def test_runner_redact_and_booktext_scrub_use_mask():
    pytest.importorskip("open_guji_cv")      # runner 导入时要 cv；没装 cv 的机器只跑 scrub
    from guji_manager.jobs.runner import redact
    from guji_manager.swap.booktext import scrub
    for fn in (redact, scrub):
        assert PAT not in fn(f"fatal: {PAT}") and JWT not in fn(f"hdr {JWT}")
        assert "GUJI_API=***" in fn(f"GUJI_API={PAT}")


def test_env_check_shows_only_name_and_presence():
    env = {"GUJI_DATA_TOKEN_READ": "VALUE123456XYZ", "GUJI_ACTOR": "", "PATH": "/bin", "OTHER_TOKEN": "zz"}
    buf = io.StringIO()
    rc = cli_env_check.run([], environ=env, out=buf)
    out = buf.getvalue()
    assert rc == 0
    assert "GUJI_DATA_TOKEN_READ\t有" in out and "OTHER_TOKEN\t有" in out
    assert "GUJI_ACTOR\t无" in out and "GH_TOKEN\t无" in out          # 常备令牌没设报「无」；空值也算无
    assert "PATH" not in out
    for frag in ("VALUE", "123456", "XYZ", "14"):
        assert frag not in out


def test_env_check_named_exit_code():
    buf = io.StringIO()
    assert cli_env_check.run(["A", "B"], environ={"A": "x"}, out=buf) == 1
    assert buf.getvalue().splitlines() == ["A\t有", "B\t无"]
    assert cli_env_check.run(["A"], environ={"A": "x"}, out=io.StringIO()) == 0
