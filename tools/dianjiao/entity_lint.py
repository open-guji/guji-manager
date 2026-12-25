#!/usr/bin/env python3
"""entity_lint：专名线口径机检（由 2026-12-14 殿本总目第 40 章专名金标得出）。

规则：
  R1 书名号内不识别专名：位于《…》之内的非 work 专名（人名、地名、朝代、官名、年号）一律不该有。
  R2 机构名不是官名（12-16 起官署改 type=collective，本规则只剩残留 office 的旧数据）：type=office 而目标名以 部院監寺府閣司館局殿署臺省軍 结尾（且非官职）者，列出待口径处理。
  R3 type 与 book-index 分类不一致（GUJI-793，12-16）：type 须等于 target 所指条目的 subtype（官署／館局／民间机构＝collective，
     显示「集体」；官职＝office）。需给 --book-index <book-index 仓根>；多半是 target 挂错或该改 type，列出待看；
     office／place→collective 可用 type_align.py 自动改。publisher／seal 暂不在 type 白名单，也会列出。
用法：python3 entity_lint.py <书仓/default 目录> [--out 清单.tsv] [--vols 14,40] [--book-index <book-index 仓根>]
只读，不改文件；输出每规则条数与示例。清单列：册 id type text u_start u_end 规则。
"""
import argparse, glob, json, os, collections, sys

INST_END = '部院監寺府閣司館局殿署臺省軍'
OFFICIAL_END = ('大學士', '侍郎', '尚書', '知府', '少監', '太監', '參軍', '知州', '少卿', '少府')


def brackets(punct):
    """返回 《》 覆盖的 u 区间 [(a,b)]。《 pos=before 起于 u；》 pos=after 止于 u。"""
    ivs, st = [], None
    for x in punct:
        m = x.get('mark')
        if m == '《':
            st = x['u'] + 1 if x.get('pos') == 'after' else x['u']
        elif m == '》' and st is not None:
            ivs.append((st, x['u'] if x.get('pos') == 'after' else x['u'] - 1))
            st = None
    return ivs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('--vols')
    ap.add_argument('--out')
    ap.add_argument('--book-index')
    a = ap.parse_args()
    vols = set(a.vols.split(',')) if a.vols else None
    rows, cnt = [], collections.Counter()
    sub = None
    if a.book_index:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import type_align as TA
        sub = TA.load_subtypes(a.book_index)
    for f in sorted(glob.glob(os.path.join(a.dir, '*.entity.json'))):
        v = os.path.basename(f)[:-len('.entity.json')]
        if vols and v.lstrip('0') not in {x.lstrip('0') for x in vols}:
            continue
        pf = f.replace('.entity.json', '.punct.json')
        ivs = brackets(json.load(open(pf))['punctuations']) if os.path.exists(pf) else []
        for e in json.load(open(f))['entities']:
            t, n = e['type'], e.get('target', {}).get('canonical_name', e['text'])
            if t != 'work' and any(s <= e['u_start'] and e['u_end'] <= en for s, en in ivs):
                rows.append((v, e['id'], t, e['text'], e['u_start'], e['u_end'], 'R1'))
                cnt['R1:' + t] += 1
            if t == 'office' and n and n[-1] in INST_END and not n.endswith(OFFICIAL_END):
                rows.append((v, e['id'], t, e['text'], e['u_start'], e['u_end'], 'R2'))
                cnt['R2'] += 1
            if sub is not None and t != 'work':
                x = TA.expected_type(e, sub)
                if x and x != t:
                    rows.append((v, e['id'], t, e['text'], e['u_start'], e['u_end'], f'R3:{t}→{x}'))
                    cnt[f'R3:{t}→{x}'] += 1
    for k, c in sorted(cnt.items()):
        print(k, c)
    if a.out:
        with open(a.out, 'w') as o:
            o.write('册\tid\ttype\ttext\tu_start\tu_end\t规则\n')
            for r in rows:
                o.write('\t'.join(map(str, r)) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
