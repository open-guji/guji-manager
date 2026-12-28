"""由 ref_cover_fetch.py 的结果（/tmp/cover2_<名>.json）按新判据（ref_cover.page_low）重算各书 has_ref 范围，并合进 config/ref_coverage.json。
手填的 no_ref、packs、audit、expires 不动；只改 has_ref 和 measured_at。用法：python3 tools/dianjiao/ref_cover_build.py [--write] 名1 名2 …（名＝fetch 时的短名）。"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from guji_manager import ref_cover as RC

BOOKS = {'mj': '99k3i35yww', 'qtw': '995ejelvk0', 'sj': '988g3f0wsu', 'hs': '988g89tszv', 'sgz': '988g44mdch', 'dian': '96mid1ogzk', 'kx': '988mhdsvsz',
         'zfl': '98y6h42f41', 'qsg': '98y4ks162q', 'hhs': '988g25ri0x', 'xts': '988g2xjmdl', 'bx': 'beixing-guben', 'ss': '988g14m9dw'}


def ranges(pgs):
    res = []
    for p in sorted(pgs):
        if res and p == res[-1][1] + 1:
            res[-1][1] = p
        else:
            res.append([p, p])
    return res


def corp_of(d: dict, vols=None) -> dict:
    """每册有参校页上出现的参校底本指纹集合 {册: [指纹…]}（登记 packs[册].corp＝接受的底本集合，0.8.206）；没记底本指纹的老测量＝空。"""
    import re
    norm = lambda v: re.sub(r'^vol', '', v).lstrip('0') or '0'
    best = {}
    for v, pg in d.items():
        if '_err' in pg or (vols is not None and norm(v) not in vols):
            continue
        if norm(v) not in best or len(pg) > len(d[best[norm(v)]]):
            best[norm(v)] = v
    out = {}
    for k, v in best.items():
        pg = d[v]
        out[k] = sorted({x[6] for p, x in pg.items() if len(x) > 6 and x[6] and not (RC.page_low(x[0], x[1], x[4]) if x[0] is not None else False)})
    return out


def has_ref_of(d: dict, vols=None) -> list:
    """d：fetch 的 {原始包名: {页: [...]}}。同一册有多个包名（01／001、vol07、1）时取页数最多的那个；vols 给了就只留登记里的册。"""
    import re
    norm = lambda v: re.sub(r'^vol', '', v).lstrip('0') or '0'     # 殿本包名 vol07 → 7（登记键是规范数字册名）
    best = {}
    for v, pg in d.items():
        if '_err' in pg:
            if norm(v) in (vols or [norm(v)]) and not any(norm(k) == norm(v) and '_err' not in d[k] for k in d):
                raise SystemExit(f'✗ 册 {v} 取包失败：{pg["_err"]}')
            continue
        k = norm(v)
        if vols is not None and k not in vols:
            continue
        if k not in best or len(pg) > len(d[best[k]]):
            best[k] = v
    out = []
    for k in sorted(best, key=lambda x: (len(x), x)):
        pg = d[best[k]]
        cl = RC.classify({int(p): x[2] for p, x in pg.items()})        # 旧判据：读不到本页总格数的老包（全唐文 cv0.7，只有 seed_admit 没有 char_decide）仍按它
        ok = [int(p) for p, (tot, real, nch, coord, anch, note, *_c) in pg.items() if not (RC.page_low(tot, real, anch) if tot is not None else cl[int(p)])]
        for x, y in ranges(ok):
            out.append({'vol': k, 'pages': [x, y]})
    return out


if __name__ == '__main__':
    write = '--write' in sys.argv
    names = [a for a in sys.argv[1:] if not a.startswith('--')]
    P = Path(__file__).resolve().parents[2] / 'guji_manager/config/ref_coverage.json'
    reg = json.loads(P.read_text(encoding='utf-8')); books = reg.get('books', reg)
    for n in names:
        ent = books[BOOKS[n]]
        new = has_ref_of(json.load(open(f'/tmp/cover2_{n}.json')), set(ent['packs']))
        cnt = lambda hr: sum(b - a + 1 for r in hr for a, b in [r['pages']])
        print(n, ent['name'], '有参校页 旧', cnt(ent['has_ref']), '新', cnt(new))
        if write:
            ent['has_ref'] = new
            ent['measured_at'] = '2026-12-28'
            for k, cs in corp_of(json.load(open(f'/tmp/cover2_{n}.json')), set(ent['packs'])).items():
                if cs:
                    ent['packs'][k]['corp'] = cs        # 接受的底本集合（按页比对，0.8.206）
    if write:
        from guji_manager.ref_cover_selfcheck import run as _selfcheck
        bad = {w: p for w, p in _selfcheck(books=[BOOKS[n] for n in names], reg=books).items() if p}
        if bad:      # 写登记前自检（GM4/GM2 12-28）：标签不是现行、或登记页在包里没有对位字 → 不写
            sys.exit('登记自检不过，没写：' + json.dumps(bad, ensure_ascii=False)[:800])
        P.write_text(json.dumps(reg, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
