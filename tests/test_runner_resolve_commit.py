import subprocess

from guji_manager.jobs.runner import _resolve_commit


def _g(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True).stdout.strip()


def test_annotated_tag_object_resolves_to_commit(tmp_path):
    _g(tmp_path, "init", "-q")
    _g(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    head = _g(tmp_path, "rev-parse", "HEAD")
    _g(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "tag", "-a", "v1", "-m", "v1")
    tag_obj = _g(tmp_path, "rev-parse", "v1")
    assert tag_obj != head
    assert _resolve_commit(tmp_path, tag_obj) == head
    assert _resolve_commit(tmp_path, head) == head


def test_unresolvable_ref_returned_as_is(tmp_path):
    _g(tmp_path, "init", "-q")
    assert _resolve_commit(tmp_path, "deadbeef" * 5) == "deadbeef" * 5
