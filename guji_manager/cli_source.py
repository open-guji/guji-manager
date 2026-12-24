"""guji source：原图（源件 → 页图 → 页表）存取，设计见 doc/design/古籍图片全流程-源件页图管线与IIIF.md。

    guji source pull <册> -w <工作区> [--rev N] [--to 目录]      # 云会话取原图：页表 → CDN → data_full/<册>/（读令牌）
    guji source show <书id> <册> [--rev N]                       # 看页表摘要
    guji source list <书id>                                      # 各册页表版本
    guji source check <书id> <册>                                # 疑似合扫页（宽高比异常），跑管线前看
    guji source ia <书id> <册> --ia <IA 标识> --ws <工作区 id> --book <册名> [--splits 表] --why …
                                                                 # 从 IA 下源件、存档、生成页图、发布页表（正式令牌）
    guji source commons <书id> <册> --file <Commons 文件名> --ws … --book … [--splits 表] --why …
                                                                 # 从 Commons（根）取 DjVu／PDF、存档、解页、发布页表（正式令牌；DjVu 要 ddjvu，PDF 要 pdfimages）
                                                                 # 会话连不上 Commons 时：别处下好 DjVu 与 imageinfo，--djvu 文件 --commons-json 信息
                                                                 # 修好的新版传上 Commons 以后加 --reroot：页序、页图字节不变，只换根
    guji source spreads <源件 PDF/DjVu/zip，或 r2:<R2 源件键>> --vol <册号> --out <拆页表.json> [--sheet <核对图.png>]
                                                                 # 加 --publish --book-id … --why …：拆完直接存档、并行编码、发布页表（折痕不明显的叶要人看，会停；
                                                                 # 空白叶自动按中线拆不算）。--workers 定进程数
                                                                 # 对开页（一开一张图）找书脊，出拆页表，给 ia/commons 的 --splits
                                                                 # commons 也可直接 --splits auto（现找现用，核对图写在缓存目录）
    guji source commons-pack <书id> <册> --out <目录>           # 修过的页合进根，出回传 Commons 的新版 DjVu 与摘要（只出文件，不上传）
    guji source register <书id> <册> --dir <原图目录> --map <页号→页序表> [--ia <IA 标识> | --src-file <路径>=<网址> …] --ws … --book … --why …
                                                                 # 已有原图目录原样登记（老册，不重编码）（正式令牌）
    guji source replace <书id> <册> <页序> <png> --why …          # 换一页（人工处理后的图），页表出新版（正式令牌）
    guji source cos-tier <书id> <册> [--width N] [--out 目录] [--upload | --adopt]
                                                                 # 国内书影：每张源图 1-bit 无损 WebP（宽＝书配置 src_w，文淵閣缺省 1600、其他 3840），
                                                                 # 过闸；--upload 传 COS srcbw 并记账 r<NNN>.cos.v<K>.json（COS_* 令牌＋正式令牌）
    guji source cos-check <书id> <册> [--online 5] [--iou 3]      # 国内书影出口核（关口 A、v0.1；close-check 第 15 项同）

令牌：`GUJI_DATA_TOKEN`（读：pull/show/list/check；写正式桶：ia/register/replace 要正式令牌）。
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
from pathlib import Path


def _src():
    from ._cv import WorkerSource
    return WorkerSource()


def _ws_id() -> str:
    from ._cv import ws_name as _ws_name
    return _ws_name()


def _actor(args) -> str:
    return args.by or os.environ.get("GUJI_ACTOR") or "unknown"


def _load_splits(path, vol: str) -> dict[int, list[dict]]:
    """拆页表：`[{vol: "vol03"|"03", ia_leaf: 105, canvas_seq: "0105a", xywh: [...]}, …]`（与 web 仓
    `ops/iiif/siku-zongmu-splits.json` 同形），取本册，按页序排。"""
    if not path:
        return {}
    from ._cv import norm_vol
    out: dict[int, list[dict]] = {}
    rows = path if isinstance(path, list) else json.loads(Path(path).read_text(encoding="utf-8"))
    for r in rows:
        if norm_vol(r["vol"]) != vol:
            continue
        out.setdefault(int(r["ia_leaf"]), []).append({"part": r["canvas_seq"][-1], "crop": r["xywh"],
                                                      "seq": r["canvas_seq"]})
    for v in out.values():
        v.sort(key=lambda p: p["seq"])
    return out


def _expect(table_pages: list[dict], path: str | None, skip: str | None = None) -> None:
    """`--expect`：产物包里的 `_raw_index.json`（{"<页>.png": {sha256}}）。逐页比，对不上就停，不发布。
    `skip`（`--expect-skip 17,22`）：册配置 `preclean:` 登记过的页，产物记的是修好那张（`precleaned/`）的 sha，
    与原图本来就不同，不比。"""
    if not path:
        return
    idx = json.loads(Path(path).read_text(encoding="utf-8"))
    skipped = {int(x) for x in (skip or "").split(",") if x.strip()}
    bad = [p["page"] for p in table_pages if p["page"] not in skipped
           and (idx.get(f"{p['page']}.png") or {}).get("sha256") != p["sha256"]]
    extra = len(idx) - len(table_pages)
    if bad or extra:
        raise SystemExit(f"✗ 与 {path} 不符：{len(bad)} 页 sha 不同（{bad[:10]}），页数差 {extra}；没发布")
    note = f"（预清理页 {sorted(skipped)} 不比）" if skipped else ""
    print(f"  ✓ {len(table_pages) - len(skipped)} 页与 {Path(path).name} 逐字节相同{note}")


def _aliases(book: str) -> list[str]:
    """册 yaml 的 ``aliases``（册号位数统一改名留下的旧名）；读不到就空。"""
    try:
        from ._cv import book_yaml_path
        import yaml
        d = yaml.safe_load(book_yaml_path(book).read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return []
    al = d.get("aliases") or []
    return [str(a) for a in (al if isinstance(al, list) else [al])]


def digit_variants(book: str) -> list[str]:
    """册名的同册序不同位数写法（R2 指针只增不改，册号改过位数后指针还在旧名下）：
    `2` → `02`、`002`；`02` → `2`、`002`；殿本 `01` → 另加 `vol01`、`vol1`；`vol01` → `01`、`1`…。不含自己。"""
    import re
    m = re.fullmatch(r"(vol)?0*(\d+)", str(book))
    if not m:
        return []
    n = int(m.group(2))
    out = []
    for x in (str(n), f"{n:02d}", f"{n:03d}", f"vol{n:02d}", f"vol{n}"):
        if x != book and x not in out:
            out.append(x)
    return out


def _resolve_alias(src, S, ws: str, book: str) -> tuple[str, str]:
    """R2 指针按现名找；没有就按册 yaml 的 aliases 找旧名的指针（11-28 北行 bxgb→1 改名后 #18346 取原图 404），
    再没有按册序数值换位数找（12-01 脉经 `2` 只有 `02` 的指针，CV2 cut-2d 取不到原图）。"""
    try:
        return S.resolve(src, ws, book)
    except FileNotFoundError as e:
        for old in [*_aliases(book), *(x for x in digit_variants(book) if x not in _aliases(book))]:
            try:
                got = S.resolve(src, ws, old)
            except FileNotFoundError:
                continue
            print(f"⚠ R2 没有 {ws}/{book} 的原图登记，按旧名 {old} 的登记取（补登记：rename_volume --apply 会写新名指针）",
                  file=sys.stderr)
            return got
        raise e


def _locate(src, S, book: str) -> tuple[str, str]:
    """册 → (书 id, R2 册号)。R2 指针（`by-ws/<ws>/<册>.json`）只增不改，所以册号改了位数（全唐文 01→001，
    2026-11-03）指针还指旧号：册配置有 `book_id` 与册序、且与指针是同一书同一册序时，按配置的位数取
    （`core/volume_id`）；对不上（换图源等特例）以指针为准。"""
    from ._cv import volume_of
    book_id, vol = _resolve_alias(src, S, _ws_id(), book)
    try:
        v = volume_of(book)
    except Exception:  # noqa: BLE001 —— 读不到配置就照指针
        return book_id, vol
    if v.book_id == book_id and v.volume is not None and v.volume == int(vol) and v.label != vol \
            and _has_tables(src, S, book_id, v.label) is not False:
        return book_id, v.label
    return book_id, vol


def _has_tables(src, S, book_id: str, vol: str) -> bool | None:
    """R2 里有没有这册号的页表（`pages/<书id>/<册>/`）。读不到（旧桩、没权限）返回 None＝不知道，照旧按配置位数。
    脉经册名 11-27 改成 `2`，R2 页表仍在 `02` 下：按配置位数取会扑空（12-01 CV2），这时以指针的册号为准。"""
    try:
        pre = S.table_prefix(book_id, vol)
    except ValueError:                                    # R2 不收这种册号（如一位数 `2`），必然没有
        return False
    except Exception:  # noqa: BLE001
        return None
    try:
        rows = src._call("GET", "/v1/packs", query={"bucket": "main", "prefix": pre})["packs"]
    except Exception:  # noqa: BLE001
        return None
    return bool(rows)


def cmd_pull(args) -> None:
    from ._cv import load_book
    from ._cv import sources as S
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).expanduser().resolve())
    src = _src()
    book_id, vol = (args.book_id, S.norm_vol(args.vol)) if args.book_id else _locate(src, S, args.book)
    rev = args.rev
    if rev is None and args.book:
        rev = load_book(args.book).source_rev          # 册 yaml 钉了页表版就按钉取
    table = S.read_table(src, book_id, vol, rev)
    if args.to:
        to = Path(args.to)
        dest = lambda page: to / f"{page}.png"   # noqa: E731
    else:
        dest = load_book(args.book).raw_path
    res = S.pull(src, table, dest)
    where = args.to or str(dest(table["pages"][0]["page"]).parent)
    print(f"✓ {book_id}/{vol} 页表 r{res['rev']:03d}：{res['pages']} 页，新写 {res['written']}，原有 {res['kept']} → {where}")
    if not args.to and rev is not None and load_book(args.book).source_rev is not None:
        # 钉了页表版的册（换图源后）原图目录归页表管：页表外的尾页是旧图源残留，删掉（GUJI-748 vol04 多跑了 3 页旧图）
        gone = S.prune_extra_pages(where, table)
        if gone:
            print(f"  删掉页表外的残留页 {len(gone)} 张：{gone[:10]}")


def cmd_restore(args) -> None:
    """页图从源件现做并对 sha；缺省只核对（`--out` 落清单），`--upload` 把做出来的传回 R2（已有的跳过）。"""
    from ._cv import sources as S
    src = _src()
    table = S.read_table(src, args.book_id, S.norm_vol(args.vol), args.rev)
    pages = table["pages"]
    can = [p for p in pages if S.rebuildable(p)]
    got = S.rebuild_pages(src, table, {p["sha256"] for p in can})
    bad = [p["seq"] for p in can if p["sha256"] not in got]
    print(f"{args.book_id}/{table['vol']} r{table['rev']:03d}：{len(pages)} 页，可从源件做 {len(can)}，"
          f"逐字节一致 {len(can) - len(bad)}，对不上 {len(bad)}{'：' + '、'.join(bad[:8]) if bad else ''}，"
          f"人工处理过（不能做）{len(pages) - len(can)}")
    if args.out:
        Path(args.out).write_text(json.dumps(
            {"book_id": args.book_id, "vol": table["vol"], "rev": table["rev"], "pages": len(pages),
             "rebuilt": sorted(got), "failed": bad}, ensure_ascii=False), encoding="utf-8")
    if args.upload and got:
        S._upload_main(got)
        print(f"  已传回 R2：{len(got)} 张（原有的跳过）")
    if bad:
        raise SystemExit(1)


def cmd_show(args) -> None:
    from ._cv import sources as S
    t = S.read_table(_src(), args.book_id, S.norm_vol(args.vol), args.rev)
    if args.json:
        print(json.dumps(t, ensure_ascii=False, indent=1))
        return
    ops = sum(1 for p in t["pages"] if p.get("ops"))
    print(f"{t['book_id']}/{t['vol']} r{t['rev']:03d}（{t.get('status')}）{t.get('ws')}/{t.get('book')}："
          f"{len(t['pages'])} 页，有处理 {ops} 页；{t.get('by')} {t.get('created')}：{t.get('why')}")
    for s in t.get("sources", []):
        print(f"  源件 {s.get('kind')}:{s['id'] + '/' if s.get('id') else ''}{s.get('name') or s.get('file')} sha256 {s.get('sha256', '')[:12]}… → {s.get('r2')}")
    if t.get("changed"):
        print(f"  本版改动：{', '.join(t['changed'][:20])}{' …' if len(t['changed']) > 20 else ''}")


def cmd_list(args) -> None:
    from ._cv import sources as S
    src = _src()
    keys = S._list(src, f"{S.ROOT}/pages/{args.book_id}/")
    vols: dict[str, list[str]] = {}
    for k in keys:
        _, _, _, vol, name = k.split("/")
        vols.setdefault(vol, []).append(name[:-5])
    for v in sorted(vols):
        print(f"{args.book_id}/{v}: {', '.join(vols[v])}")


def cmd_check(args) -> None:
    from ._cv import sources as S
    t = S.read_table(_src(), args.book_id, S.norm_vol(args.vol), args.rev)
    sus = S.check_pages(t["pages"])
    if not sus:
        print(f"✓ {args.book_id}/{t['vol']} r{t['rev']:03d}：没有疑似合扫页")
        return
    print(f"！{len(sus)} 页宽高比偏大（本册中位 {sus[0]['median']}），疑似合扫，跑管线前人看：")
    for p in sus:
        print(f"  {p['seq']}（cv 第 {p['page']} 页）{p['w']}×{p['h']} 比 {p['ratio']}  "
              f"https://blob.open-guji.com/sha256/{p['sha256'][:2]}/{p['sha256']}.png")


def _finish(src, args, table, blobs, why, *, pagemeta: bool = True) -> None:
    from ._cv import sources as S
    if args.dry_run:
        print(f"（dry-run）不发布：{len(table['pages'])} 页，{len(blobs)} 张页图")
        return
    from .datastore import pagemeta as PM
    pages = None
    if pagemeta and table.get("status", "final") == "final" and not getattr(args, "no_pagemeta", False):
        # 标 final 要同时有页面范围（旁车 pagemeta，规范：没有 page 对象不让标 final）；先算好，算不出来就不发页表
        pages = PM.build_pages(table, src_size=_src_size_of(args), gray_of=_gray_of_blobs(blobs, args, src, table))
    out = S.publish(src, table, blobs, by=_actor(args), why=why)
    if table.get("ws") and table.get("book"):
        S.write_pointer(src, table["ws"], table["book"], table["book_id"], table["vol"])
    print(f"✓ 发布 {out['book_id']}/{out['vol']} r{out['rev']:03d}：{out['n_pages']} 页，改动 {len(out['changed'])} 页")
    if pages is not None:
        meta = PM.publish_pagemeta(src, out, pages, by=_actor(args), why=why or "登记页表时同步产出")
        print(f"  ✓ 页面范围 r{out['rev']:03d}.page.v{meta['v']}：{len(pages)} 页")


def _png_level(args, src, S, vol: str) -> tuple[int | None, str]:
    """新页图的 PNG 编码口径 → (compress_level, 页表 encoding)。统一规矩（GM1 12-07，sheldon 要统一）：
    ① 显式 `--png-level` 优先（0＝/1）；② 这册已有页表就沿用它的 encoding（重登记同一册不能让全册 sha 换掉、产物过期）；
    ③ 带 `--expect`（要逐页对老产物 sha，只有 /1 对得上）用 /1；④ 否则新册一律 /2（compress_level=1）。"""
    lv = getattr(args, "png_level", None)
    if lv is None:
        prev = None
        try:
            prev = S.read_table(src, args.book_id, vol)
        except Exception:  # noqa: BLE001
            prev = None
        if prev:
            lv = 1 if prev.get("encoding") == S.ENCODING_FAST else 0
        elif getattr(args, "expect", None):
            lv = 0
        else:
            lv = S.FAST_LEVEL
    level = None if lv == 0 else lv
    return level, (S.ENCODING if level is None else S.ENCODING_FAST if level == S.FAST_LEVEL else f"pillow-rgb-png/c{level}")


def cmd_ia(args) -> None:
    from ._cv import sources as S
    vol = S.norm_vol(args.vol)
    src = _src()
    cache = Path(args.cache or Path.home() / ".cache" / "guji-source")
    rec = S.ia_download(args.ia, cache / args.ia)
    print(f"  源件 {rec['file']} {rec['bytes'] / 1e6:.1f} MB md5 ✓")
    if not args.dry_run:
        rec["r2"] = S.store_original(src, args.book_id, vol, rec)
        print(f"  已存 R2 {rec['r2']}")
    level, enc = _png_level(args, src, S, vol)
    pages, blobs = S.build_from_zip(Path(rec["path"]), splits=_load_splits(args.splits, vol), level=level)
    print(f"  生成 {len(pages)} 页（{sum(len(b) for b in blobs.values()) / 1e6:.1f} MB，{enc}）")
    _expect(pages, args.expect, args.expect_skip)
    table = S.new_table(args.book_id, vol, ws=args.ws, book=args.book, sources=[{"key": "s1", **rec}], pages=pages, encoding=enc)
    _finish(src, args, table, blobs, args.why)


def cmd_commons(args) -> None:
    import tempfile
    from ._cv import sources as S
    vol = S.norm_vol(args.vol)
    src = _src()
    if args.commons_json:
        info = json.loads(Path(args.commons_json).read_text(encoding="utf-8"))
    else:
        info = S.commons_info(args.file)
    path = Path(args.djvu) if args.djvu else None
    if path is None:
        cache = Path(args.cache or Path.home() / ".cache" / "guji-source") / "commons"
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / info["url"].rsplit("/", 1)[1]
        if not path.exists():
            path.write_bytes(S._http(info["url"], timeout=1800))
    rec = S.commons_source(path, info)
    if args.reroot:                                                  # 同一 Commons 文件的新版本：R2 只增不改，存名带版本时间
        stamp = re.sub(r"[^0-9TZ]", "", info["timestamp"])
        rec["file"] = f"{Path(rec['file']).stem}.{stamp}{Path(rec['file']).suffix}"
    print(f"  源件 {info['title']}（{info['timestamp']}）{rec['bytes'] / 1e6:.1f} MB sha1 ✓")
    if not args.dry_run:
        rec["r2"] = S.store_original(src, args.book_id, vol, rec)
        print(f"  已存 R2 {rec['r2']}")
    with tempfile.TemporaryDirectory() as td:
        z = Path(td) / "leaves.zip"
        n, decoder = S.source_to_zip(path, z)
        if info.get("pagecount") and n != info["pagecount"]:
            raise SystemExit(f"✗ 解出 {n} 页，Commons 记 {info['pagecount']} 页")
        key = "s1"
        if args.reroot:
            prev = S.read_table(src, args.book_id, vol)
            key = f"s{len(prev['sources']) + 1}"
        splits = args.splits
        if splits == "auto":
            splits = _auto_splits(z, vol, Path(path).with_suffix(".splits.json"))
        level, enc = _png_level(args, src, S, vol)
        pages, blobs = S.build_from_zip(z, source_key=key, splits=_load_splits(splits, vol), level=level)
    print(f"  生成 {len(pages)} 页（{sum(len(b) for b in blobs.values()) / 1e6:.1f} MB，{enc}）")
    sources = [{"key": "s1", **rec}]
    if args.reroot:
        from PIL import Image
        from ._cv import BlobCache
        cache = BlobCache()
        need = [p["sha256"] for p in prev["pages"] if not cache.has(p["sha256"])]
        if need and cache.ensure(src, need, bucket="main")["missing"]:
            raise SystemExit("✗ R2 上缺旧页表的页图")

        def same(o, n) -> bool:
            if o["sha256"] == n["sha256"]:
                return True
            a, b = (Image.open(io.BytesIO(x)) for x in (cache.path(o["sha256"]).read_bytes(), blobs[n["sha256"]]))
            return S._same(a, b)
        pages, kept = S.reroot_pages(prev, pages, same)
        blobs = {}
        sources = [*prev["sources"], {"key": key, **rec}]
        print(f"  沿用旧页表 r{prev['rev']:03d} 的页序；图不同、保留旧图的页：{', '.join(kept) or '无'}")
    _expect(pages, args.expect, args.expect_skip)
    table = S.new_table(args.book_id, vol, ws=args.ws or (prev.get("ws") if args.reroot else None),
                        book=args.book or (prev.get("book") if args.reroot else None), sources=sources, pages=pages,
                        encoding=prev.get("encoding", S.ENCODING) if args.reroot else enc, decoder=decoder)
    _finish(src, args, table, blobs, args.why)


def _auto_splits(z: Path, vol: str, out: Path) -> list[dict]:
    """叶 zip 里的对开页现找书脊；拆页表与核对图存在源件旁，便于事后核。"""
    from ._cv import spreads as SP
    rows, diag = SP.detect(z, vol)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    SP.sheet(z, diag, out.with_suffix(".png"))
    weak = [d["leaf"] for d in diag if d["weak"]]
    print(f"  对开 {len(diag)} 张按书脊拆成 {len(rows)} 页；拆页表 {out}，核对图 {out.with_suffix('.png')}"
          + (f"；折痕不明显、要人看：{weak}" if weak else ""))
    return rows


def _sizes_from_zip(z: Path, out: Path) -> bool:
    """zip 里带 sizes.json（{叶文件名: [宽, 高]}）→ 拆页登记要的 `--src-sizes`（键 `s1:<叶路径>`）。没有返回 False。"""
    import zipfile
    with zipfile.ZipFile(z) as zf:
        sj = next((n for n in zf.namelist() if n.endswith("sizes.json")), None)
        if not sj:
            return False
        prefix = sj[: -len("sizes.json")]
        sizes = json.loads(zf.read(sj))
    out.write_text(json.dumps({f"s1:{prefix}{k}": v for k, v in sizes.items()}), encoding="utf-8")
    return True


def cmd_spreads(args) -> None:
    import tempfile

    from ._cv import sources as S
    from ._cv import spreads as SP
    publish = getattr(args, "publish", False)
    src_arg = args.src_path
    r2_key = None
    if src_arg.startswith("r2:"):                      # 源件已在 R2 源件区：先取回
        r2_key = src_arg[3:]
        src_arg = str(Path(args.cache or Path.home() / ".cache" / "guji-source") / "spreads" / Path(r2_key).name)
        if not Path(src_arg).exists():
            from .datastore import packs as PK
            n = PK.fetch_file(r2_key, Path(src_arg), src=S._MainBucket(_src()))
            print(f"  取回 {r2_key}：{n} 字节")
    src = Path(src_arg)
    vol = S.norm_vol(args.vol)
    with tempfile.TemporaryDirectory() as td:
        if src.suffix.lower() == ".zip":
            z = src
        else:
            z = Path(td) / "leaves.zip"
            S.source_to_zip(src, z)
        rows, diag = SP.detect(z, vol, workers=args.workers)
        out = Path(args.out) if args.out else Path(td) / "splits.json"
        sheet = Path(args.sheet) if args.sheet else None
        if publish and not sheet and args.out:
            sheet = out.with_suffix(".png")           # 登记前的核对图总是留一份
        if sheet:
            SP.sheet(z, diag, sheet)
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        weak = [d["leaf"] for d in diag if d["weak"]]
        blank = [d["leaf"] for d in diag if d.get("blank")]
        print(f"✓ 对开 {len(diag)} 张 → 拆页表 {len(rows)} 行" + (f" → {out}" if args.out else "")
              + (f"；空白叶按中线拆 {len(blank)} 张" if blank else "")
              + (f"；折痕不明显、要人看：{weak}" if weak else "")
              + (f"；核对图 {sheet}" if sheet else "（加 --sheet 出核对图，登记前逐张看）"))
        if not publish:
            return
        if weak and not args.accept_weak:
            print(f"✗ 有 {len(weak)} 张折痕不明显，不自动发布：看核对图、改拆页表后用 `guji source ia/commons --splits` 登记，"
                  "或确认都对了加 --accept-weak 再跑", file=sys.stderr)
            sys.exit(3)
        for need in ("book_id", "why"):
            if not getattr(args, need):
                print(f"✗ --publish 要 --{need.replace('_', '-')}", file=sys.stderr)
                sys.exit(2)
        _publish_spreads(args, z, src, vol, rows, r2_key, td)


def _publish_spreads(args, z: Path, src_file: Path, vol: str, rows: list[dict], r2_key: str | None, td: str) -> None:
    """拆页表已有：存档源件（R2 取来的不重存）→ 并行编码页图 → 发布页表（等价 ia/commons 带 --splits，一条命令走完）。"""
    from ._cv import sources as S
    src = _src()
    rec = S.local_source(src_file, args.url or "")
    if r2_key:
        rec["r2"] = r2_key
    elif not args.dry_run:
        rec["r2"] = S.store_original(src, args.book_id, vol, rec)
        print(f"  已存 R2 {rec['r2']}")
    level, enc = _png_level(args, src, S, vol)
    pages, blobs = S.build_from_zip(z, splits=_load_splits(rows, vol), workers=args.workers, level=level)
    print(f"  生成 {len(pages)} 页（{sum(len(b) for b in blobs.values()) / 1e6:.1f} MB）")
    if not getattr(args, "src_sizes", None):
        sz = Path(td) / "src-sizes.json"
        if _sizes_from_zip(z, sz):
            args.src_sizes = str(sz)
    ws = args.ws or args.book_id
    book = args.book_name or f"vol{vol}"
    table = S.new_table(args.book_id, vol, ws=ws, book=book, sources=[{"key": "s1", **rec}], pages=pages, encoding=enc)
    _finish(src, args, table, blobs, args.why)


def cmd_commons_pack(args) -> None:
    """页表里修过的页合进根 DjVu，出回传 Commons 的新版本（设计稿 §十三）。只在本地出文件，不上传。"""
    from ._cv import sources as S
    from ._cv import BlobCache
    src = _src()
    t = S.read_table(src, args.book_id, S.norm_vol(args.vol), args.rev)
    root = S.root_source(t)
    n_fix = sum(1 for p in t["pages"] if S.is_fix(p))
    if not n_fix:
        print(f"✓ {t['book_id']}/{t['vol']} r{t['rev']:03d}：没有修过的页，不用回传")
        return
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rp = Path(args.djvu) if args.djvu else out_dir / f"root-{root['file']}"
    if not rp.exists():
        from ._cv import packs as PK
        PK.fetch_file(root["r2"], rp, src=S._MainBucket(src))
    if S.sha256(rp.read_bytes()) != root["sha256"]:
        raise SystemExit(f"✗ 根 {rp} 的 sha256 与页表记的不符")
    cache = BlobCache()
    need = [p["sha256"] for p in t["pages"] if S.is_fix(p) and not cache.has(p["sha256"])]
    if need:
        res = cache.ensure(src, need, bucket="main")
        if res["missing"]:
            raise SystemExit(f"✗ R2 上缺 {len(res['missing'])} 张页图")
    out = out_dir / root["file"]
    res = S.pack_for_commons(t, rp, lambda sha: cache.path(sha).read_bytes(), out)
    comment = S.commons_comment(t, res)
    info = {"commons_title": root.get("commons_title"), "replaces_sha1": root.get("commons_sha1"),
            "replaces_timestamp": root.get("commons_timestamp"), "file": str(out), "table_rev": t["rev"],
            "comment": comment, **res}
    (out_dir / f"{Path(root['file']).stem}.upload.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"✓ {out}（{res['bytes'] / 1e6:.1f} MB，{res['pages_before']}→{res['pages_after']} 页，逐页解码核过）")
    print(f"  传到：{root.get('commons_title')}（上传新版本）")
    print(f"  摘要：{comment}")


def cmd_register(args) -> None:
    from ._cv import sources as S
    vol = S.norm_vol(args.vol)
    src = _src()
    m = json.loads(Path(args.map).read_text(encoding="utf-8"))      # {"<cv 页号>": {"seq": …, "src": …, "ops": […]}}
    seq = {int(k): v["seq"] for k, v in m.items()}
    sources = []
    if args.ia:
        cache = Path(args.cache or Path.home() / ".cache" / "guji-source")
        rec = S.ia_download(args.ia, cache / args.ia)
        if not args.dry_run:
            rec["r2"] = S.store_original(src, args.book_id, vol, rec)
        sources.append({"key": "s1", **rec})
    for spec in args.src_file or []:                                 # 非 IA 源件：<路径>[=<网址>]
        path, _, url = spec.partition("=")
        rec = S.local_source(Path(path), url)
        if not args.dry_run:
            rec["r2"] = S.store_original(src, args.book_id, vol, rec)
            print(f"  源件 {rec['file']} 已存 R2 {rec['r2']}")
        sources.append({"key": f"s{len(sources) + 1}", **rec})
    pages, blobs = S.register_local(Path(args.dir), seq, pattern=args.pattern,
                                    src_of_page={int(k): v.get("src", "") for k, v in m.items()},
                                    ops_of_page={int(k): v.get("ops", []) for k, v in m.items()})
    _expect(pages, args.expect, args.expect_skip)
    table = S.new_table(args.book_id, vol, ws=args.ws, book=args.book, sources=sources, pages=pages,
                        encoding="as-is", page_numbering="keep" if args.keep_numbering else None,
                        status="staged" if args.staged else "final")
    if table["page_numbering"] is None:
        del table["page_numbering"]
    _finish(src, args, table, blobs, args.why)


def cmd_replace(args) -> None:
    from ._cv import sources as S
    src = _src()
    t = S.read_table(src, args.book_id, S.norm_vol(args.vol))
    new, blobs = S.with_page(t, args.seq, Path(args.png).read_bytes(), args.why, _actor(args))
    for k in ("rev", "prev", "prev_sha256", "created", "by", "why", "changed", "n_pages"):
        new.pop(k, None)
    _finish(src, args, new, blobs, args.why, pagemeta=False)     # 换一页不重算整册；补页面范围走 `pagemeta` 动作


def _src_size_of(args):
    """`--src-sizes` 指的 json：{"<源图 id>": [宽, 高]}（文淵閣用 "<Commons 标题>#<DjVu 页>" 也行，见 `pagemeta.build_page`）。"""
    path = getattr(args, "src_sizes", None)
    if not path:
        return None
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return lambda sid: d.get(sid)


def _gray_of_blobs(blobs, args, src=None, table=None):
    """单页扫描检测 content 要读页图灰度：先看手边的 blobs，没有就从公开的 blob.open-guji.com 取（删过的从源件现做）。"""
    if getattr(args, "no_detect", False):
        return None
    from PIL import Image
    import numpy as np

    def gray(row):
        data = blobs.get(row["sha256"]) if blobs else None
        if data is None:
            from ._cv import sources as S
            data = (S.page_bytes(src, table, row["sha256"]) if table is not None else
                    S._http(f"https://blob.open-guji.com/sha256/{row['sha256'][:2]}/{row['sha256']}.png"))
        return np.asarray(Image.open(io.BytesIO(data)).convert("L"))
    return gray


def cmd_pagemeta(args) -> None:
    """给一版已发布的页表补页面范围旁车（只增不改；已有就出下一版 v）。"""
    from ._cv import sources as S
    from .datastore import pagemeta as PM
    vol = S.norm_vol(args.vol)
    src = _src()
    table = S.read_table(src, args.book_id, vol, args.rev)
    sizes = _src_size_of(args)
    if sizes is not None:
        # 文淵閣：json 里按 Commons 标题给，页表按源件 file 取 id，这里转一下
        by_title = {s["file"]: s.get("commons_title") for s in table.get("sources", []) if s.get("commons_title")}
        raw = sizes

        def sizes(sid, raw=raw, by_title=by_title):          # noqa: E306
            r = raw(sid)
            if r:
                return r
            f, _, pg = sid.partition("#")
            return raw(f"{by_title.get(f)}#{pg}") if by_title.get(f) else None
    pages = PM.build_pages(table, src_size=sizes, gray_of=_gray_of_blobs({}, args), fit=not getattr(args, "no_fit", False))
    errs = PM.validate_pagemeta(table, PM.make_pagemeta(table, pages, by="", why=""))
    hows: dict[str, int] = {}
    for m in pages.values():
        k = m["how"] + (f"/{m['fit']}" if m.get("fit") else "")
        hows[k] = hows.get(k, 0) + 1
    if getattr(args, "save", None):
        Path(args.save).write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
        print(f"  已存 {args.save}")
    print(f"{args.book_id}/{vol} r{table['rev']:03d}（{table.get('status')}）：{len(pages)} 页，来源 {hows}，校验问题 {len(errs)}")
    for e in errs[:20]:
        print("  ✗", e)
    if errs:
        sys.exit(1)
    if args.dry_run:
        print("（dry-run）不发布")
        return
    meta = PM.publish_pagemeta(src, table, pages, by=_actor(args), why=args.why)
    print(f"✓ 页面范围 r{table['rev']:03d}.page.v{meta['v']}")


def cmd_pagemeta_check(args) -> None:
    """核已发布的页面范围旁车：和页表对得上、四角在源图内、content 在页图内。"""
    from ._cv import sources as S
    from .datastore import pagemeta as PM
    vol = S.norm_vol(args.vol)
    src = _src()
    table = S.read_table(src, args.book_id, vol, args.rev)
    meta = PM.read_pagemeta(src, args.book_id, vol, int(table["rev"]))
    if meta is None:
        print(f"✗ {args.book_id}/{vol} r{table['rev']:03d} 还没有页面范围旁车")
        sys.exit(1)
    errs = PM.validate_pagemeta(table, meta)
    print(f"{args.book_id}/{vol} r{table['rev']:03d}.page.v{meta['v']}：{len(meta['pages'])} 页，问题 {len(errs)}")
    for e in errs[:20]:
        print("  ✗", e)
    if errs:
        sys.exit(1)


def _book_cfg(table: dict) -> dict:
    """书配置里的 `src_w` 等：页表记的工作区与册名能对上本机中心库副本时取生效配置（合基础配置），取不到返回 {}。"""
    try:
        from ._cv import books_dir, workspace_root, book_config_effective
        ws = workspace_root()
        if not ws or not table.get("book"):
            print("  ⚠ 找不到工作区或页表没有 book，书级 cos_iou_min／src_w 按缺省；可用 --iou-min 显式给", file=sys.stderr)
            return {}
        p = Path(books_dir(ws)) / f"{table['book']}.yaml"
        return book_config_effective(p) if p.exists() else {}
    except Exception as e:  # noqa: BLE001 —— 读不到书配置就按缺省宽度，但要说一声（cos_iou_min 等会因此回落缺省）
        print(f"  ⚠ 读不到书配置（{type(e).__name__}: {e}），书级 cos_iou_min／src_w 按缺省；可用 --iou-min 显式给", file=sys.stderr)
        return {}


def _page_png_fn(src):
    from ._cv import BlobCache
    cache = BlobCache()

    def get(sha: str) -> bytes:
        if not cache.has(sha):
            res = cache.ensure(src, [sha], bucket="main")
            if res["missing"]:
                raise FileNotFoundError(f"R2 上缺页图 {sha}")
        return cache.path(sha).read_bytes()
    return get


def cmd_cos_tier(args) -> None:
    """国内书影：每张源图出 1-bit 无损 WebP（宽 src_w），过闸，`--upload` 传 COS srcbw 并记账；`--adopt` 给已传的册补账。"""
    from ._cv import sources as S
    from .datastore import cos_tier as C
    from .datastore import pagemeta as PM
    vol = S.norm_vol(args.vol)
    src = _src()
    table = S.read_table(src, args.book_id, vol, args.rev)
    if table.get("status", "final") != "final":
        raise SystemExit(f"✗ {args.book_id}/{vol} r{table['rev']:03d} 不是 final（{table.get('status')}），不出国内书影")
    meta = PM.read_pagemeta(src, args.book_id, vol, int(table["rev"]))
    if meta is None:
        raise SystemExit(f"✗ {args.book_id}/{vol} r{table['rev']:03d} 还没有页面范围旁车，先 guji start source pagemeta")
    width, how = C.resolve_width(table, args.width, _book_cfg(table))
    objects, pages = C.plan(table, meta, width)
    tag = f"{args.book_id}/{vol} r{table['rev']:03d}"
    print(f"{tag}：{len(pages)} 页 → {len(objects)} 张源图，宽 {width}（{how}）")
    if args.dry_run:
        print("（dry-run）不出图")
        return
    if args.adopt:
        objects, bad = C.adopt(table, meta, width)
        for b in bad[:20]:
            print("  ✗", b)
        if bad:
            raise SystemExit(f"✗ {len(bad)} 个对象线上没有或不合规格，不记账；重出：去掉 --adopt 加 --upload")
        how_built = "adopt"
    else:
        cache = Path(args.cache or Path.home() / ".cache" / "guji-source")
        out = Path(args.out) if args.out else None
        up = C.Cos() if args.upload else None
        objects = C.build(src, table, meta, width, cache=cache, page_png=_page_png_fn(src), out=out, upload=up,
                          force=args.force, jobs=max(1, getattr(args, "jobs", None) or 1))
        how_built = "upload" if up else "local"
    total = sum(o["bytes"] for o in objects.values())
    print(f"  ✓ {len(objects)} 张全过闸，共 {total / 1e6:.1f} MB，均 {total / max(1, len(objects)) / 1e3:.0f} KB")
    if how_built == "local":
        print(f"  （没传：加 --upload 传 COS 并记账）" + (f"，图在 {args.out}" if args.out else ""))
        return
    led = C.publish_ledger(src, C.make_ledger(table, meta, width, how, objects, pages, by=_actor(args),
                                              why=args.why or ("补账（网站仓脚本已传）" if args.adopt else "国内书影上传"),
                                              how=how_built))
    print(f"  ✓ 账 r{table['rev']:03d}.cos.v{led['v']}（网站出 manifest 抄这份的 bim:cos）")


def cmd_cos_check(args) -> None:
    """国内书影出口核（关口 A、v0.1）：账在、对象数＝源图数、每页有 bim:cos；抽查线上对象与墨迹 IoU。"""
    from ._cv import sources as S
    from .datastore import cos_tier as C
    from .datastore import pagemeta as PM
    vol = S.norm_vol(args.vol)
    src = _src()
    table = S.read_table(src, args.book_id, vol, args.rev)
    meta = PM.read_pagemeta(src, args.book_id, vol, int(table["rev"]))
    led = C.read_ledger(src, args.book_id, vol, int(table["rev"]))
    errs = C.check(table, meta, led, online=args.online, iou=args.iou, page_png=_page_png_fn(src),
                   iou_min=args.iou_min or _book_cfg(table).get("cos_iou_min"))
    tag = f"{args.book_id}/{vol} r{table['rev']:03d}"
    if errs:
        for e in errs[:20]:
            print("  ✗", e)
        sys.exit(1)
    print(f"✓ {tag} 国内书影：{len(led['objects'])} 张，宽 {led['width']}，账 v{led.get('v')}"
          f"（线上抽 {args.online}、IoU 抽 {args.iou} 都过）")


ACTIONS = {"pull": cmd_pull, "restore": cmd_restore, "show": cmd_show, "list": cmd_list, "check": cmd_check,
            "ia": cmd_ia, "commons": cmd_commons, "commons-pack": cmd_commons_pack, "spreads": cmd_spreads, "register": cmd_register, "replace": cmd_replace,
            "pagemeta": cmd_pagemeta, "pagemeta-check": cmd_pagemeta_check,
            "cos-tier": cmd_cos_tier, "cos-check": cmd_cos_check}


def add_parser(sub) -> None:
    p = sub.add_parser("source", help="[v2] 原图：源件存档、页图、页表（R2），云会话取原图")
    p.add_argument("action", choices=sorted(ACTIONS))
    p.add_argument("pos", nargs="*", help="pull：<册>；spreads：<源件>；show/check/restore/pagemeta/pagemeta-check/ia/commons/commons-pack/register：<书id> <册>；list：<书id>；replace：<书id> <册> <页序> <png>")
    p.add_argument("-w", "--workspace", default=None, help="pull：工作区（定册配置里的原图目录）")
    p.add_argument("--rev", type=int, default=None, help="页表版本，缺省最新")
    p.add_argument("--to", default=None, help="pull：落到这个目录（<页>.png），不按册配置")
    p.add_argument("--book-id", default=None, help="pull：不查登记，直接给书 id（配 --vol）")
    p.add_argument("--vol", default=None, help="pull：配 --book-id；spreads：册号")
    p.add_argument("--ia", default=None, help="ia/register：IA 标识，如 06061310.cn")
    p.add_argument("--file", default=None, help="commons：Commons 文件名（不带 File: 也行）")
    p.add_argument("--djvu", default=None, help="commons：本地已下好的源件 DjVu 或 PDF（会话连不上 Commons 时）")
    p.add_argument("--commons-json", default=None, help="commons：配 --djvu，Commons imageinfo（title/url/sha1/timestamp/pagecount）")
    p.add_argument("--ws", default=None, help="ia/register：cv 工作区 id（写 by-ws 指针）")
    p.add_argument("--book", dest="book_name", default=None, help="ia/register：cv 册名，如 vol11")
    p.add_argument("--splits", default=None, help="ia/commons：拆页表（同 web 仓 siku-zongmu-splits.json）；commons 写 auto＝对开页现找书脊")
    p.add_argument("--sheet", default=None, help="spreads：核对图输出路径")
    p.add_argument("--publish", action="store_true",
                   help="spreads：拆完直接存档源件、并行编码、发布页表（要 --book-id --why；--ws 缺省＝书 id，--book 缺省 vol<册>）；有折痕不明显的叶就停（退出码 3）")
    p.add_argument("--accept-weak", action="store_true", help="spreads --publish：折痕不明显的叶已人看过，照发")
    p.add_argument("--url", default=None, help="spreads --publish：源件来源网址（记进页表）")
    p.add_argument("--png-level", type=int, default=None,
                   help="ia／commons／spreads --publish：PNG compress_level。缺省：该册已有页表沿用其 encoding；带 --expect 用 0；否则新册 1（encoding pillow-rgb-png/2，快 3–4 倍、体积 +0.6–4%%）。0＝Pillow 缺省（pillow-rgb-png/1）")
    p.add_argument("--workers", type=int, default=None, help="spreads／编码页图的进程数（缺省按 CPU，最多 8；1＝串行）")
    p.add_argument("--expect", default=None, help="ia/register：产物包里的 _raw_index.json，逐页核 sha，不符不发布")
    p.add_argument("--expect-skip", default=None, help="ia/register：不比的 cv 页号（册配置 preclean 登记的页），逗号分隔")
    p.add_argument("--src-file", action="append", default=None,
                   help="register：非 IA 源件 <路径>[=<网址>]，可多次（按次序记作 s1、s2…，--map 的 src 引这些键）")
    p.add_argument("--dir", default=None, help="register：已有原图目录")
    p.add_argument("--map", default=None, help="register：{cv 页号: {seq, src, ops}} 的 json")
    p.add_argument("--pattern", default="{page}.png", help="register：原图文件名")
    p.add_argument("--keep-numbering", action="store_true", help="register：cv 页号不连续时照留")
    p.add_argument("--staged", action="store_true",
                   help="register：发预发版（status=staged），不钉 rev 的 pull 不取它；换图源先发预发、册 yaml 钉 source_rev 再切")
    p.add_argument("--cache", default=None, help="源件下载缓存目录，缺省 ~/.cache/guji-source")
    p.add_argument("--why", default="", help="写：为什么（进页表）")
    p.add_argument("--by", default=None, help="写：谁（缺省 GUJI_ACTOR）")
    p.add_argument("--dry-run", action="store_true", help="写：只算不传")
    p.add_argument("--json", action="store_true", help="show：整份页表")
    p.add_argument("--out", default=None, help="commons-pack：输出目录（新版 DjVu 与 .upload.json）；spreads：拆页表路径")
    p.add_argument("--src-sizes", default=None,
                   help="pagemeta／final 登记：源图宽高 json {\"<源图 id>\": [宽,高]}，拆页与文淵閣必给（页表里没有）；文淵閣 id 可写 \"<Commons 标题>#<DjVu 页>\"")
    p.add_argument("--no-detect", action="store_true", help="pagemeta／final 登记：单页扫描不检测版框，content 取整幅（how: whole）")
    p.add_argument("--no-fit", action="store_true", help="pagemeta：单页扫描逐页各自检测（旧法 detect_content），不按册统一框尺寸")
    p.add_argument("--save", help="pagemeta：把算出的逐页记录存成 json（出审查图用）")
    p.add_argument("--no-pagemeta", action="store_true", help="register／ia／commons：标 final 也不产页面范围（只给过渡期用，会被验收脚本点名）")
    p.add_argument("--width", type=int, default=None, help="cos-tier：国内书影宽，盖过书配置 src_w（缺省文淵閣 1600、其他 3840）")
    p.add_argument("--upload", action="store_true", help="cos-tier：传 COS srcbw（要 COS_* 令牌）并记账；restore：把现做出来的页图传回 R2")
    p.add_argument("--adopt", action="store_true", help="cos-tier：已由网站仓脚本传过的册，线上取回过闸后补账，不重出")
    p.add_argument("--force", action="store_true", help="cos-tier：桶里内容相同也重传")
    p.add_argument("--jobs", type=int, default=None, help="cos-tier：册内并发数（取图、压图、上传并行；缺省 1）")
    p.add_argument("--online", type=int, default=5, help="cos-check：线上抽查几个对象（缺省 5）")
    p.add_argument("--iou", type=int, default=3, help="cos-check：抽几页核墨迹 IoU（≥0.9，书配置 cos_iou_min 可放宽）与摆位分（≥0.95）（缺省 3）")
    p.add_argument("--iou-min", type=float, default=None, help="cos-check：墨迹 IoU 线，盖过书配置 cos_iou_min（缺省 0.9）")
    p.add_argument("--reroot", action="store_true",
                   help="commons：修好的版本已传上 Commons，按旧页表逐页对上，沿用页序（页 id 不变）")


def cmd_source(args) -> None:
    pos = list(args.pos or [])
    a = args.action
    need = {"pull": 1, "list": 1, "spreads": 1, "show": 2, "check": 2, "ia": 2, "commons": 2, "commons-pack": 2, "register": 2, "replace": 4, "pagemeta": 2, "pagemeta-check": 2, "cos-tier": 2, "cos-check": 2, "restore": 2}[a]
    if a == "pull" and args.book_id:
        need = 0
    if len(pos) < need:
        print(f"✗ 用法见 guji source --help（{a} 要 {need} 个位置参数）", file=sys.stderr)
        sys.exit(2)
    if a == "pull":
        args.book = pos[0] if pos else None
    elif a == "list":
        args.book_id = pos[0]
    elif a == "spreads":
        args.src_path = pos[0]
        if not (args.vol and (args.out or args.publish)):
            print("✗ spreads 要 --vol <册号> 与 --out <拆页表.json>（--publish 时 --out 可省）", file=sys.stderr)
            sys.exit(2)
    else:
        args.book_id, args.vol = pos[0], pos[1]
        if a == "replace":
            args.seq, args.png = pos[2], pos[3]
    if a in ("ia", "commons", "register"):
        args.book = args.book_name
        if not args.why:
            print("✗ 写页表要 --why", file=sys.stderr)
            sys.exit(2)
        if a == "register" and not (args.dir and args.map):
            print("✗ register 要 --dir 与 --map", file=sys.stderr)
            sys.exit(2)
        if a == "commons" and not (args.file or args.commons_json):
            print("✗ commons 要 --file <Commons 文件名>（或 --djvu 配 --commons-json）", file=sys.stderr)
            sys.exit(2)
        if a == "ia" and not args.ia:
            print("✗ ia 要 --ia <IA 标识>", file=sys.stderr)
            sys.exit(2)
    if a == "commons-pack" and not args.out:
        print("✗ commons-pack 要 --out <目录>", file=sys.stderr)
        sys.exit(2)
    if a == "pagemeta" and not args.why:
        print("✗ pagemeta 要 --why", file=sys.stderr)
        sys.exit(2)
    if a == "replace" and not args.why:
        print("✗ replace 要 --why", file=sys.stderr)
        sys.exit(2)
    ACTIONS[a](args)


#: 并进 `guji` 的子命令（同插件接口 `guji.commands`；cv 侧由 `cli_v2.MANAGER_CLI_MODULES` 登记，拆分 P1）
COMMANDS = {"source": (add_parser, cmd_source)}
