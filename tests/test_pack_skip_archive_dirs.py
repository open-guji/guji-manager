"""册级 `_` 开头目录是留档不是步：不进推的包（cv #2669 migrate-name 合并后的 `_seed_admit_pre_merge/`，GM2 12-05）。"""
import io
import tarfile

from guji_manager.datastore.packs import _tar_book
from guji_manager.recompute.gates import _step_dirs


def _mk(root):
    b = root / "15"
    (b / "char_decide").mkdir(parents=True)
    (b / "char_decide" / "p0001.json").write_text("{}")
    (b / "_seed_admit_pre_merge").mkdir()
    (b / "_seed_admit_pre_merge" / "p0001.json").write_text("{}")
    (b / "_migrate_char_decide.json").write_text("{}")
    return b


def test_tar_book_skips_underscore_dirs(tmp_path):
    _mk(tmp_path)
    data, n, per = _tar_book(tmp_path, "15", None)
    names = tarfile.open(fileobj=io.BytesIO(data)).getnames()
    assert "15/char_decide/p0001.json" in names
    assert not any("_seed_admit_pre_merge" in x for x in names)
    assert "15/_migrate_char_decide.json" in names          # 册级清单文件照旧随包（小、可核）
    assert set(per) == {"char_decide"}


def test_gate_step_dirs_skip_underscore(tmp_path):
    b = _mk(tmp_path)
    assert set(_step_dirs(b)) == {"char_decide"}
