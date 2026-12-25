"""拼整册包：现行主包（旧版本出的）＋候选包里重认的几页 → 一份整册产物目录（GM2 12-25，史記 05 p1）。

用在「整册版本不同、只重认几页」：候选包只含重认的几页，不能直接标 main（其余页会没了）。
做法：以底包（缺省 main）整份为底；候选包里指定页的各步产物页文件覆盖进去，各步 ``_manifest.jsonl`` 按页键合并；
底包里这些页的、候选包没有的步（旧版本的步名，如 seed_admit／context_decide）删掉这几页的文件和 manifest 行，免得同页新旧并存。
顶层 ``_source.json`` 用底包的；``_raw_index.json`` 用底包的、页单页若候选的原图 sha 不同（换图页）改成候选的；候选的 ``_deps.json`` 等顶层文件底包没有的才带。
只拼目录，不存包、不标 main；存用 ``guji products pack push --root <out> --no-main --mixed-list …``。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path


def _key(p: int) -> str:
    return f"p{int(p):04d}"


def _read_manifest(f: Path) -> list[dict]:
    if not f.exists():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def _write_manifest(f: Path, rows: list[dict]) -> None:
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def splice(base: Path, cand: Path, pages: list[int], out: Path, meta: dict | None = None) -> dict:
    """base／cand／out 都是「<产物根>/<册>」目录（含各步子目录）。out 必须不存在。返回统计。"""
    if out.exists():
        raise ValueError(f"输出目录已存在：{out}")
    keys = [_key(p) for p in pages]
    shutil.copytree(base, out)
    stat = {"replaced": {}, "dropped": {}, "added_steps": [], "pages": keys}
    cand_steps = {d.name for d in cand.iterdir() if d.is_dir()}
    for d in sorted(x for x in out.iterdir() if x.is_dir()):
        if d.name in cand_steps:
            continue
        n = 0
        for k in keys:
            for f in d.glob(f"{k}.*"):
                f.unlink()
                n += 1
        mf = d / "_manifest.jsonl"
        if mf.exists():
            _write_manifest(mf, [r for r in _read_manifest(mf) if r.get("key") not in keys])
        if n:
            stat["dropped"][d.name] = n
    for name in sorted(cand_steps):
        cd, od = cand / name, out / name
        if not od.exists():
            od.mkdir()
            stat["added_steps"].append(name)
        n = 0
        for k in keys:
            for f in cd.glob(f"{k}.*"):
                shutil.copy2(f, od / f.name)
                n += 1
        if not n:
            continue
        rows = [r for r in _read_manifest(od / "_manifest.jsonl") if r.get("key") not in keys]
        rows += [r for r in _read_manifest(cd / "_manifest.jsonl") if r.get("key") in keys]
        rows.sort(key=lambda r: str(r.get("key")))
        _write_manifest(od / "_manifest.jsonl", rows)
        stat["replaced"][name] = n
    for f in cand.iterdir():
        if f.is_file() and not (out / f.name).exists():
            shutil.copy2(f, out / f.name)
    ri, rc = out / "_raw_index.json", cand / "_raw_index.json"
    if ri.is_file() and rc.is_file():       # 换图页：候选格框在新图上，原图索引里这几页要跟着换成候选的（12-25 868 后汉书29 128/139/140）
        a, c = json.loads(ri.read_text(encoding="utf-8")), json.loads(rc.read_text(encoding="utf-8"))
        ch = [f"{int(p)}.png" for p in pages if f"{int(p)}.png" in c and c[f"{int(p)}.png"] != a.get(f"{int(p)}.png")]
        for k in ch:
            a[k] = c[k]
        if ch:
            ri.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
        stat["raw_index_updated"] = ch
    if meta is not None:       # 12-25：拼接记录（标 main 时 ops/splice_gate 核；包存进 manifest.splice）
        rec = {"kind": "splice", **meta, "pages": sorted(int(p) for p in pages)}
        (out / "_splice.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        stat["record"] = rec
    return stat


def verify(base: Path, out: Path, pages: list[int]) -> dict:
    """除指定页外逐步逐页文件与底包逐字节相同；返回 {步: 不同的页文件数}。"""
    keys = {_key(p) for p in pages}
    bad: dict[str, int] = {}
    for d in (x for x in base.iterdir() if x.is_dir()):
        n = 0
        for f in d.glob("p*.*"):
            if f.stem in keys:
                continue
            g = out / d.name / f.name
            if not g.exists() or g.read_bytes() != f.read_bytes():
                n += 1
        if n:
            bad[d.name] = n
    return bad
