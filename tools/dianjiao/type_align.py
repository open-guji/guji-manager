#!/usr/bin/env python3
"""type_align：专名 type 与 book-index 实体库分类对齐（GUJI-793，2026-12-16 用户定「官署改成集体」）。

口径：专名 type 照 target 所指条目的 book-index subtype。官署／館局／民间机构（collective）一律 type=collective
（显示「集体」，不再分 office／place）；官职仍 office；publisher／seal 暂不改（白名单外，只报）。
自动改：type 为 office／place 且 target 的 subtype=collective（matched 单链接；matched_multi 须全是 collective）。
其余不一致（place↔dynasty、people↔office 等）多半是 target 挂错，不自动改，由 entity_lint R3 列出待看。
只改实体线，改完需对该线升 patch（bump_original.py --line entity --level patch）。

用法：
  python3 type_align.py <book-index 仓根> <书仓/default 目录> [--apply] [--list 输出.tsv]
默认干跑，只统计。
"""
import argparse, glob, json, os, sys, collections

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
try:
    from guji_manager.formats.guji_format import dump_json  # noqa: E402
except Exception:  # 云端未装 open_guji_cv 时用同口径本地副本（guji-format 00 §4.2：每条一行）
    _LL = ('punctuations', 'entities')

    def dump_json(doc):
        one = lambda o: json.dumps(o, ensure_ascii=False, separators=(', ', ': '))
        items = []
        for k, v in doc.items():
            if k in _LL and isinstance(v, list) and v:
                rows = ',\n'.join('    ' + one(x) for x in v)
                items.append(f'  {json.dumps(k, ensure_ascii=False)}: [\n{rows}\n  ]')
            else:
                items.append(f'  {json.dumps(k, ensure_ascii=False)}: {one(v)}')
        return '{\n' + ',\n'.join(items) + '\n}\n'

AUTO_FROM = {'office', 'place'}


def load_subtypes(index_root):
    m = {}
    for f in glob.iglob(os.path.join(index_root, 'Entity', '*', '*', '*', '*.json')):
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        if d.get('id'):
            m[d['id']] = (d.get('subtype'), d.get('collective_kind'))
    return m


def targets_of(e):
    t = e.get('target') or {}
    if t.get('entity_id'):
        return [t['entity_id']]
    return [x.get('entity_id') for x in t.get('targets', [])]


def expected_type(e, m):
    """返回 target 条目对应的 type（单链接）；多链接须一致；查不到返回 None。"""
    subs = {m[i][0] for i in targets_of(e) if i in m}
    return subs.pop() if len(subs) == 1 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('index_root')
    ap.add_argument('dir')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--list')
    a = ap.parse_args()
    m = load_subtypes(a.index_root)
    cnt, rows, files = collections.Counter(), [], []
    for f in sorted(glob.glob(os.path.join(a.dir, '*.entity.json'))):
        d = json.load(open(f, encoding='utf-8'))
        ch = 0
        for e in d['entities']:
            if e['type'] in AUTO_FROM and expected_type(e, m) == 'collective':
                cnt[e['type'] + '→collective'] += 1
                rows.append((os.path.basename(f), e['id'], e['type'], e['text']))
                e['type'] = 'collective'
                ch += 1
        if ch:
            files.append(os.path.basename(f))
            if a.apply:
                with open(f, 'w', encoding='utf-8') as o:
                    o.write(dump_json(d))
    print(dict(cnt), '册数', len(files))
    if a.list:
        with open(a.list, 'w') as o:
            o.write('文件\tid\t原type\ttext\n')
            for r in rows:
                o.write('\t'.join(map(str, r)) + '\n')


if __name__ == '__main__':
    sys.exit(main())
