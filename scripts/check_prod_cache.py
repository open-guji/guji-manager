"""核 gm3_cache 里的产物包目录能不能删：逐文件和远端同一个包比内容（12-28，/tmp/gm3_cache 写满根盘）。

时间戳判不了（包里带来的文件时间是打包时的），只认内容：
- 本机每个文件都能在包里找到、sha256 一致 → 这册是缓存，可删（能原样重拉）；
- 有多出来的或内容不同的文件 → 整册不删，逐个列出（可能是本机重算结果）。

比哪个包：册目录里 `.pack.json` 记的标签；没有就用现行 main。默认只看不删。

    python scripts/check_prod_cache.py --ws 995ejelvk0 --vol 001          # 先试一册
    python scripts/check_prod_cache.py --ws 995ejelvk0                    # 整库
    python scripts/check_prod_cache.py --ws 995ejelvk0 --delete           # 只删全部一致的册
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guji_manager import gm3_cache
from guji_manager.datastore import packs

#: 取包时本机自己写的标记，不在包里
LOCAL_ONLY = {packs.MARK}


def pack_hashes(vol: str, label: str | None, src) -> tuple[str, dict[str, str]]:
    """远端包 → (包键, {册内相对路径: sha256})。各段 sha 对不上就报错。"""
    label = label or packs.main_label(vol, src)
    if not label:
        raise LookupError("没有 .pack.json，远端也没有 main 指针")
    name = f"{packs._prefix(packs._ws_name(), vol)}/{label}"
    man, bucket = packs._read_manifest(src, name)
    buf = io.BytesIO()
    chunks = packs._parts_in_order(src, name, man["parts"], bucket) if bucket else packs._parts_in_order(src, name, man["parts"])
    for p, chunk in zip(man["parts"], chunks):
        if hashlib.sha256(chunk).hexdigest() != p["sha256"]:
            raise ValueError(f"{p['name']} sha256 对不上")
        buf.write(chunk)
    buf.seek(0)
    out: dict[str, str] = {}
    with tarfile.open(fileobj=buf, mode="r:gz") as tf:
        for m in tf:
            if m.isfile() and m.name.startswith(f"{vol}/"):
                out[m.name[len(vol) + 1:]] = hashlib.sha256(tf.extractfile(m).read()).hexdigest()
    return name, out


def compare(vol_dir: Path, remote: dict[str, str]) -> tuple[int, list[str], list[str]]:
    """(一致的文件数, 内容不同, 包里没有)。软链接一律算「包里没有」。"""
    same, diff, extra = 0, [], []
    for r, dirs, files in os.walk(vol_dir):
        links = [d for d in dirs if os.path.islink(os.path.join(r, d))]
        for n in files + links:
            f = Path(r) / n
            rel = f.relative_to(vol_dir).as_posix()
            if rel in LOCAL_ONLY:
                continue
            if f.is_symlink() or rel not in remote:
                extra.append(rel)
                continue
            h = hashlib.sha256()
            with open(f, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
            if h.hexdigest() == remote[rel]:
                same += 1
            else:
                diff.append(rel)
    return same, sorted(diff), sorted(extra)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", required=True, help="库 id（prod/ 下的目录名）")
    ap.add_argument("--vol", action="append", help="只核这些册（可多次给）；缺省全部")
    ap.add_argument("--cache", help="缺省 GM3_CACHE 或 /tmp/gm3_cache")
    ap.add_argument("--delete", action="store_true", help="删掉全部文件一致的册；其余不动")
    a = ap.parse_args(argv)

    root = Path(a.cache) if a.cache else gm3_cache.cache_root()
    ws_dir = root / "prod" / a.ws
    if not ws_dir.is_dir():
        print(f"没有目录 {ws_dir}", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="chk-ws-"))
    (tmp / "workspace.yaml").write_text(f"id: {a.ws}\n", encoding="utf-8")
    os.environ["GUJI_WORKSPACE"] = str(tmp)
    from guji_manager import cli_source
    src = cli_source._src()

    ok_n = keep_n = ok_b = 0
    try:
        for d in sorted(ws_dir.iterdir()):
            if not d.is_dir() or (a.vol and d.name not in a.vol):
                continue
            if d.is_symlink():
                print(f"{d.name}\t留\t册目录是软链接")
                keep_n += 1
                continue
            try:
                label = json.loads((d / packs.MARK).read_text(encoding="utf-8")).get("label")
            except (OSError, ValueError):
                label = None
            try:
                name, remote = pack_hashes(d.name, label, src)
            except Exception as e:  # noqa: BLE001 —— 取不到包就不删
                print(f"{d.name}\t留\t取不到包：{type(e).__name__}: {e}")
                keep_n += 1
                continue
            same, diff, extra = compare(d, remote)
            if diff or extra:
                keep_n += 1
                print(f"{d.name}\t留\t一致 {same}，内容不同 {len(diff)}，包里没有 {len(extra)}\t对比包 {name}")
                for rel in diff:
                    print(f"  不同\t{d.name}/{rel}")
                for rel in extra:
                    print(f"  多出\t{d.name}/{rel}")
                continue
            size = gm3_cache._size(d)
            ok_n += 1
            ok_b += size
            if a.delete:
                shutil.rmtree(d)
            print(f"{d.name}\t{'已删' if a.delete else '可删'}\t{same} 个文件全部一致，{size / 1e6:.0f} MB\t对比包 {name}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"合计：{'已删' if a.delete else '可删'} {ok_n} 册 {ok_b / 1e9:.2f} GB；留 {keep_n} 册")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
