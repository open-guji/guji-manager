#!/usr/bin/env python3
"""PUA 候选单（只读）：扫 book-text Book/ 的认不出格，按描述分组，标出缺描述、c 非□矛盾、无标记□。
用法：python3 -I candidates.py <book-text 仓根> [输出tsv]   不写库、不改 book-text。可挂在定时收单（collect-all）之后跑。"""
import sys, os, json, glob, collections
root = sys.argv[1]; out = sys.argv[2] if len(sys.argv) > 2 else '候选单.tsv'
rows = []
for p in glob.glob(os.path.join(root, 'Book/*/*/*/*/*/*.char.json')):
    try: d = json.load(open(p, encoding='utf8'))
    except Exception: continue
    book = p.split('/')[-4]; ch = os.path.basename(p)
    def w(x):
        if isinstance(x, dict):
            c = x.get('c')
            if 'unk' in x:
                desc = x['unk']
                kind = ('矛盾:c非□带unk' if c != '□' else ('缺描述' if desc in ('', '无法识别') else '可候选'))
                rows.append((kind, book, ch, x.get('a'), x.get('u', ''), desc))
            elif c == '□' and not any(k in x for k in ('fig', 'lacuna', 'damaged', 'guess', 'guess_c', 'zi')):
                rows.append(('无标记□', book, ch, x.get('a'), x.get('u', ''), ''))
            for v in x.values(): w(v)
        elif isinstance(x, list):
            for v in x: w(v)
    w(d)
rows.sort()
open(out, 'w', encoding='utf8').write('类\t书\t章文件\t格号\tu\t描述\n' + '\n'.join('\t'.join(map(str, r)) for r in rows) + '\n')
print(collections.Counter(r[0] for r in rows))
