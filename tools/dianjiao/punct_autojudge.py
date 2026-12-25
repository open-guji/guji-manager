#!/usr/bin/env python3
"""殿本标点 ↔ 维基文库 分歧：按口径自动判（GM3，2026-12-07）。

口径全文：wiki/文意与知识/殿本标点分歧自动判口径.md（规则编号 B-/E-/P-/Q-/D- 与之对应）。

输入：参校审阅的记录 TSV（列：类 册 格位 维 子类 我方 维基 我方上下文 维基上下文 状态 依据 …；
      或历史记录 殿本第N册/NNN.tsv，无「类」列也行）。
输出：在原列后加 规则、判定、动作 三列，写到 stdout 或 --out。
判定：Y 照维基改 / N 我方是（不改）/ HOLD_查证（需查原书或定字后再判）/ HOLD_人（留用户）
用法：
  python3 punct_autojudge.py 清单.tsv [--out 结果.tsv] [--summary]
  python3 punct_autojudge.py --backtest 殿本第11-20册/*.tsv      # 回测：对历史已判记录比对
实际改 book-text 由 ZM 落；本脚本只判，不改数据。
"""
import argparse, csv, collections, re, sys

csv.field_size_limit(10**8)

# 正史类篇名切错：我方从「史／志／書」起标，前面的朝代字被丢在号外
DYN1 = set('宋明元魏新舊隋唐漢晉周齊梁陳遼金清')
# 子书同名人物：指书时（老子、孟子…）wiki 标书名而我方挂人物
ZISHU = {'老子', '莊子', '孟子', '荀子', '列子', '墨子', '管子', '韓非子', '孫子', '商子', '晏子', '尹文子', '鬼谷子'}
DEFER_TXT = re.compile(r'文字疑|疑當作|疑当作|疑作|需查原書|查原書|查原书|需查|待查|拿不準|拿不准|不知哪|費解|无法定界|無法定界')
ENT_TYPES = ('people', 'place', 'office', 'collective', 'dynasty')


def n_sib(ctx, span, r=14):
    """维基上下文里，span 周围 ±r 字内《》对的个数（含自身）"""
    i = ctx.find('《' + span + '》')
    if i < 0:
        return 0
    seg = ctx[max(0, i - r): i + len(span) + 2 + r]
    return seg.count('《')


def classify(x):
    """返回 (规则, 判定, 动作)"""
    kind, sub = x.get('维', ''), x.get('子类', '')
    o, w = x.get('我方', ''), x.get('维基', '')
    basis = x.get('依据', '')
    octx, wctx = x.get('我方上下文', ''), x.get('维基上下文', '')
    # ---------- 书名号 · 边界不同 ----------
    if kind == '书名号' and sub == '边界不同':
        oj = o.replace('｜', '')
        if '｜' in o and oj == w:
            return 'B-1', 'N', '我方分标相邻两段、维基合标：两可，我方是（历史 331/339 记我方是）'
        if oj and oj != w and oj in w:
            i = w.index(oj)
            pre, suf = w[:i], w[i + len(oj):]
            if len(pre) == 1 and pre in DYN1 and oj[0] in '史志書' and not suf:
                return 'B-2', 'Y', f'正史篇名切错：扩到「{w}」，实体重挂（核 book-index）'
            if (len(pre) >= 2 and not suf) or (suf and not pre):
                return 'B-3', 'N', '两可（朝代/地名/作者前缀、泛称后缀）；须核我方实体链接指向全名的书，不对则转重挂'
            return 'B-5', 'HOLD_人', '单字前缀、前后都多字：多是我方切掉了书名头一个字（考古圖、燕射、山海經类），要看是否切错'
        return 'B-4', 'HOLD_人', '我方跨度不是维基跨度的子串（对齐错位或多字），人看'
    # ---------- 书名号 · 维有我无（含我方标作实体） ----------
    if kind == '书名号' and sub.startswith('维有我无'):
        ent = ''
        m = re.search(r'标作(\w+)', sub)
        if m:
            ent = m.group(1)
        if DEFER_TXT.search(basis):
            return 'P-9', 'HOLD_查证', '文字或切分不明：先定字（3a/4d 文字待判）或查原书再判'
        if ent == 'people' and w in ZISHU and re.search(r'指書|指书|書名|书名|應作《', basis) \
                and not re.search(w + r'[曰云]', octx):
            return 'E-1', 'Y', f'指书：标《{w}》，实体改挂 work（人物链接撤）'
        if re.search(r'標題行|标题行|條目標題|条目标题', basis):
            return 'P-2', 'Y', '提要标题行补《》（他条标题多有《》，用 setrange 带《》写目标）'
        if ent == 'people' and re.search(r'集[序跋]$', w) and re.search(r'實體|实体', basis):
            return 'P-4', 'N', '人名＋集＋序/跋 n（补充五）'
        if w in ('禮', '樂'):
            if re.search(r'《詩》[、，]?《書》', wctx):
                return 'P-3', 'Y', '与已标《詩》《書》并列的六艺，跟着标'
            return 'P-3', 'N', '单字禮／樂 n'
        if w == '孟' and '論孟' in basis:
            return 'P-5', 'Y', '論孟 两字都标《論》《孟》（点号 158 已判 y）'
        ev = re.search(r'篇名|門目|门目|目名|詩題|诗题|卷目|篇目|子目|圖目|綱目|表名|書名|书名|指《', basis)
        if ent in ENT_TYPES and ev:
            return 'E-2', 'Y', f'我方标作{ent}实体，实为门目/篇名/书名：补《》，撤原实体链接（实体线 patch）'
        if not ent and re.search(r'手改|整體標|整体标|應作《|应作《', basis):
            return 'P-6', 'Y', '方向定（照依据里写的完整书名/篇名手补，x 目标带《》）'
        return ('E-9' if ent else 'P-8'), 'HOLD_人', '单点，上下文看不出门目/书名，人看'
    # ---------- 引号 ----------
    if kind == '引号':
        if re.search(r'內層改|内层改|內層.*『』|qapply.*跳過', basis):
            return 'Q-1', 'Y', '整段加外层「」，内层「」改『』（qapply 需带 --nest）'
        if re.search(r'夾案|夹案|夾館臣|夹馆臣|夾「案', basis):
            return 'Q-2', 'HOLD_人', '引文中夹按语：按口径 Q-2 在按语处断开成两对引号，起止需人定'
        if re.search(r'收引號|收引号|引號位置|引号位置|引語止處|引语止处|起訖|起讫|偏晚|偏早|引號起止|引语应', basis):
            return 'Q-3', 'HOLD_查证', '引文终点要查被引书原文（孟子、經義考等可联网核）'
        return 'Q-4', 'HOLD_人', '引号起止不清，人看'
    # ---------- 点号／其他 ----------
    if kind in ('点号', '其他'):
        if re.search(r'work 實體|work 实体|是 work|實體跨度|实体跨度|需改實體|需改实体|需拆實體|需拆实体|需動實體|需动实体|需擴實體|需扩实体|擴到', basis):
            if re.search(r'新《舊唐書》|新《舊|應作新、舊|应作新、旧', basis):
                return 'D-4b', 'Y', '新舊合称写成 新、舊《唐書》；实体用 matched_multi（新唐書＋舊唐書）'
            if re.search(r'兩書|两书|拆|兩種|两种|分作|應作《', basis):
                return 'D-4a', 'HOLD_查证', '维基分标两书：查 book-index，整串不是书名就按维基拆实体，是书名则保留我方'
            if re.search(r'新唐書藝文|宋史藝文|擴到「志」|需擴到', basis):
                return 'D-4c', 'Y', '正史志名整标《宋史藝文志》式，不加间隔号；实体扩到「志」'
            return 'D-4d', 'HOLD_人', '实体跨度切错，方向不明'
        if DEFER_TXT.search(basis) and not re.search(r'夾注|夹注|按語|按语', basis):
            return 'D-5', 'HOLD_查证', '文字疑误或原书断句不明：先定字、查原书再断'
        jia = re.search(r'夾注|夹注|按語|按语|館臣按|馆臣按', basis) or re.search(r'[案按]', octx[-30:] + (o or ''))
        if sub == '异' and o in ('。、', '。，') and re.search(r'夾注|夹注|按語|按语|館臣按|案', basis):
            return 'D-2', 'N', '夹注末自带句号，外层顿号/逗号照排，我方是（维基用括号，我方用夹注格）'
        if sub == '我缺：' and jia:
            return 'D-1', 'Y', '案/按后补「：」（夹注末同时补句号；不用括号）'
        if jia and sub.startswith('我缺'):
            return 'D-3', 'HOLD_人', '夹注起止未标：按 D-3 先定起止（夹注格 a/b 连续段），再补冒号与句号'
        return 'D-9', 'HOLD_人', '其他，人看'
    return '?', 'HOLD_人', ''


def load(paths):
    rows = []
    for p in paths:
        with open(p, encoding='utf-8') as f:
            for x in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
                if x.get('维') is None:
                    continue
                if x.get('类', '标点') != '标点':
                    continue
                rows.append(x)
    return rows


def backtest(paths):
    """对历史已判记录回测：状态 已改→Y；我方是／规矩放过／底本是→N；待用户判跳过。"""
    rows = load(paths)
    conf = collections.defaultdict(collections.Counter)
    for x in rows:
        st = x.get('状态', '')
        if st == '已改':
            truth = 'Y'
        elif st in ('我方是', '规矩放过', '底本是'):
            truth = 'N'
        else:
            continue
        rule, dec, _ = classify(x)
        if dec in ('Y', 'N'):
            conf[rule][(dec, truth)] += 1
    for rule in sorted(conf):
        c = conf[rule]
        tot = sum(c.values())
        ok = c[('Y', 'Y')] + c[('N', 'N')]
        print(f'{rule}\t判对{ok}/{tot}\t' + '  '.join(f'判{a}实{b}:{n}' for (a, b), n in sorted(c.items())))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='+')
    ap.add_argument('--out')
    ap.add_argument('--summary', action='store_true')
    ap.add_argument('--backtest', action='store_true')
    a = ap.parse_args()
    if a.backtest:
        return backtest(a.files)
    rows = load(a.files)
    res = []
    for x in rows:
        rule, dec, act = classify(x)
        res.append((x, rule, dec, act))
    if a.summary:
        c = collections.Counter((x['维'], x['子类'].split('·')[0], r, d) for x, r, d, _ in res)
        for k, v in sorted(c.items()):
            print(v, *k, sep='\t')
        print('--合计--')
        for d, v in collections.Counter(d for *_, d, _ in res).most_common():
            print(v, d)
        return
    out = open(a.out, 'w', encoding='utf-8') if a.out else sys.stdout
    cols = list(rows[0].keys()) if rows else []
    w = csv.writer(out, delimiter='\t', quoting=csv.QUOTE_NONE, escapechar='\\', lineterminator='\n')
    w.writerow(cols + ['规则', '判定', '动作'])
    for x, r, d, act in res:
        w.writerow([x.get(c, '') for c in cols] + [r, d, act])


if __name__ == '__main__':
    main()
