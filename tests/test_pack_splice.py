import json
from guji_manager.ops import pack_splice as SP


def _mk(root, steps, pages, tag):
    for s in steps:
        d = root / s
        d.mkdir(parents=True)
        rows = []
        for p in pages:
            k = f"p{p:04d}"
            (d / f"{k}.json").write_text(json.dumps({"s": s, "p": p, "v": tag}))
            rows.append({"key": k, "tag": tag})
        (d / "_manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (root / "_source.json").write_text(tag)


def test_splice_keeps_other_pages_and_drops_old_steps(tmp_path):
    base, cand = tmp_path / "b", tmp_path / "c"
    _mk(base, ["row_segment", "seed_admit"], [1, 2, 3], "old")
    _mk(cand, ["row_segment", "char_decide"], [1], "new")
    st = SP.splice(base, cand, [1], tmp_path / "o")
    o = tmp_path / "o"
    assert json.loads((o / "row_segment/p0001.json").read_text())["v"] == "new"
    assert json.loads((o / "row_segment/p0002.json").read_text())["v"] == "old"
    assert not (o / "seed_admit/p0001.json").exists() and (o / "seed_admit/p0002.json").exists()
    assert (o / "char_decide/p0001.json").exists()
    assert st["dropped"] == {"seed_admit": 1} and st["added_steps"] == ["char_decide"]
    keys = [json.loads(x)["key"] for x in (o / "row_segment/_manifest.jsonl").read_text().splitlines()]
    assert keys == ["p0001", "p0002", "p0003"]
    assert (o / "_source.json").read_text() == "old"
    assert SP.verify(base, o, [1]) == {"seed_admit": 0} or SP.verify(base, o, [1]) == {}
