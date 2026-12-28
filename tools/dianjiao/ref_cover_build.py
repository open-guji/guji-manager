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


def has_ref_of(d: dict) -> list:
    out = []
    for v, pg in sorted(d.items(), key=lambda x: (len(x[0].lstrip('0')), x[0].lstrip('0'))):
        if '_err' in pg:
            raise SystemExit(f'✗ 册 {v} 取包失败：{pg["_err"]}')
        cl = RC.classify({int(p): x[2] for p, x in pg.items()})        # 旧判据（页对位字数相对本册中位数）：读不到本页总格数的老包（全唐文 cv0.7，只有 seed_admit 没有 char_decide）仍按它
        ok = [int(p) for p, (tot, real, nch, coord, anch, note) in pg.items() if not (RC.page_low(tot, real, anch) if tot is not None else cl[int(p)])]
        for a, b in ranges(ok):
            out.append({'vol': v.lstrip('0') or '0', 'pages': [a, b]})
    return out


if __name__ == '__main__':
    write = '--write' in sys.argv
    names = [a for a in sys.argv[1:] if not a.startswith('--')]
    P = Path(__file__).resolve().parents[2] / 'guji_manager/config/ref_coverage.json'
    reg = json.loads(P.read_text(encoding='utf-8')); books = reg.get('books', reg)
    for n in names:
        ent = books[BOOKS[n]]
        new = has_ref_of(json.load(open(f'/tmp/cover2_{n}.json')))
        cnt = lambda hr: sum(b - a + 1 for r in hr for a, b in [r['pages']])
        print(n, ent['name'], '有参校页 旧', cnt(ent['has_ref']), '新', cnt(new))
        if write:
            ent['has_ref'] = new
            ent['measured_at'] = '2026-12-28'
    if write:
        from guji_manager.ref_cover_selfcheck import run as _selfcheck
        bad = {w: p for w, p in _selfcheck(books=[BOOKS[n] for n in names], reg=books).items() if p}
        if bad:      # 写登记前自检（GM4/GM2 12-28）：标签不是现行、或登记页在包里没有对位字 → 不写
            sys.exit('登记自检不过，没写：' + json.dumps(bad, ensure_ascii=False)[:800])
        P.write_text(json.dumps(reg, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
