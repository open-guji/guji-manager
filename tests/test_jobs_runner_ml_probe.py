"""执行方领单前的管线环境探测：包名与 import 名不同的（scikit-learn→sklearn）按 import 名找，不能永远判缺（manager 0.8.0 回归）。"""
import subprocess
import sys

from guji_manager.jobs import runner as R


def test_probe_uses_import_name_for_sklearn(tmp_path):
    (tmp_path / "sklearn").mkdir()
    (tmp_path / "sklearn" / "__init__.py").write_text("")
    src = R._ml_probe_src().replace("print(", "print(", 1)
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n{src}"],
                         capture_output=True, text=True, check=True).stdout.split()
    assert not any(t == "scikit-learn" for t in out)           # 找到了，印的是「scikit-learn=版本」不是裸名
    assert any(t.startswith("scikit-learn=") for t in out)


def test_probe_reports_missing_by_dist_name(monkeypatch):
    monkeypatch.setattr(R, "_ML_PKGS", ("scikit-learn", "no_such_pkg_xyz"))
    out = subprocess.run([sys.executable, "-c", R._ml_probe_src()], capture_output=True, text=True, check=True).stdout.split()
    assert "no_such_pkg_xyz" in out


def test_probe_survives_dist_with_none_version(tmp_path):
    """md.version 对元数据坏的包返回 None：不能让 m+'='+None 抛 TypeError 把整个自检打挂（srv-gcp-1 12-22）。"""
    d = tmp_path / "scikit_learn-0.0.dist-info"
    d.mkdir()
    (d / "METADATA").write_text("Metadata-Version: 2.1\nName: scikit-learn\n")     # 没有 Version 行
    (tmp_path / "sklearn").mkdir()
    (tmp_path / "sklearn" / "__init__.py").write_text("")
    src = R._ml_probe_src()
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r})\n{src}"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
