#!/usr/bin/env python3
"""A 路 text(含 【卷】【題】、标点、⟦类:专名⟧) → book-text 的 punct.json / entity.json 草稿。
字与格的对应：用 SEG/<段>.idx.json（全册格序、anchor、机器字；疑问格以 A 所判字为准，仅用于核对）。
用法：to_punct.py SEGDIR OUTDIR 前缀 BOOK_ID VOL [UMAP.json] [--partial] > 写 OUTDIR/<VOL>.punct.draft.json / .entity.draft.json
标记：卷首→ '#'(heading,before)，篇题→ '##'(heading,before)，段间→ '\\n\\n'(break,after 上一字)，标点→ point，《》→ point before/after；
专名 类型 人 people 地 place 官 office 朝 dynasty 号/號 reign，target 先全记 new_candidate（挂库另行匹配）。
不许静默漏段（12-24，三部书 26 册尾段漏标之后加）：有段没有输出、段内字没用完或多出、全册有格没出段（UMAP 对账），一律列出来、退出 1、不写草稿；
只想先出一部分时加 --partial（照写，仍列出缺哪些）。连续 120 字以上没有任何标点或标题符的地方也列出来（只提示，多半是子会话跳了一段）。"""
import json,sys,glob,os,re
PARTIAL='--partial' in sys.argv;argv=[x for x in sys.argv if x!='--partial']
seg,out,pre,book,vol=argv[1:6]
# 11-25 起以字格永久编号 u 为准（punct/entity v0.4）：UMAP.json = {格位key: u}（从该册 char.json 每格的 a、u 取，或 guji uid 身份账）。
# 没给 UMAP 就按旧格式（只有 anchor、char_offset、span）写，仅供旧册；新册必须给。
# 不给第 6 参数时自动用出段时存的 SEGDIR/umap.json。
umap_path=argv[6] if len(argv)>6 else f'{seg}/umap.json'
UMAP=json.load(open(umap_path)) if len(argv)>6 or os.path.exists(umap_path) else None
if UMAP is None: print('警告：没给 UMAP.json，按旧格式写（无 u）',file=sys.stderr)
OPEN=set('《「『');CLOSE=set('》」』');POINT=set('，。、；：？！')
TYPE={'人':'people','地':'place','官':'office','朝':'dynasty','号':'reign','號':'reign'}
TAG=re.compile(r'⟦(人|地|官|朝|号|號):([^⟦⟧\n]+)⟧')
puncts=[];ents=[];bad=[]
eid=0
def segno(f):  # 段号按数字排：100 段以上按字符串排会把 S100 排到 S11 前面，段间接缝就错位
    n=os.path.basename(f).split('.')[0][len(pre):]
    return (0,int(n),'') if n.isdigit() else (1,0,n)
order=[]   # order: 出了段的字，按读序 (anchor,字)
for f in sorted(glob.glob(f'{seg}/{pre}*.idx.json'),key=segno):
    name=os.path.basename(f).split('.')[0]
    try:A=json.load(open(f'{out}/{name}.A.fixed.json' if os.path.exists(f'{out}/{name}.A.fixed.json') else f'{out}/{name}.A.json'))
    except Exception as e: bad.append((name,f'没有输出（{type(e).__name__}）'));prev_line_end=None;continue
    idx=json.load(open(f))          # [(g,anchor,machine_char)]
    order+=[(x[1],x[2]) for x in idx]
    cells={c['n']:c['char'] for c in A['cells']}
    ptr=0;pending_head=None;prev_line_end=None
    lines=[l for l in re.sub(r'⟨p\d+⟩','',A['text']).split('\n') if l.strip()]
    chars=[]    # (g,anchor,ch) per output char in order
    for li,line in enumerate(lines):
        head=None
        m=re.match(r'【(卷|題|作者|注)】',line)
        if m: head=m.group(1);line=line[m.end():]
        i=0;first=True;spans=[];pre_marks=[];
        # 先剥标签得到纯文字与标点序列
        buf=[];pos=0
        for tm in TAG.finditer(line): pass
        toks=[]   # (kind,val) kind: c char / p mark
        j=0
        while j<len(line):
            t=TAG.match(line,j)
            if t:
                start=len([x for x in toks if x[0]=='c']);
                for ch in t.group(2):
                    toks.append(('c',ch))
                spans.append((TYPE[t.group(1)],start,start+len(t.group(2)),t.group(2)))
                j=t.end();continue
            ch=line[j]
            toks.append(('p' if ch in POINT or ch in OPEN or ch in CLOSE else 'c',ch));j+=1
        # 映射到格
        ci=0;cell_of=[]
        for k,ch in toks:
            if k=='c':
                if ptr>=len(idx): bad.append((name,'输出比原文多字'));break
                g,anc,mch=idx[ptr];ptr+=1;cell_of.append((g,anc,mch))  # 第3项＝现行文本字（机器字）；所判字改进文本要走裁定库重放，不在此线
        c_i=0
        if head in('卷','題') and cell_of:
            g,anc,_=cell_of[0]
            puncts.append(dict(mark='#' if head=='卷' else '##',kind='heading',pos='before',char_offset=g,anchor=anc,source='claude:A31-dianjiao'))
        if prev_line_end and head is None and cell_of:
            pg,panc,pch=prev_line_end
            puncts.append(dict(mark='\n\n',kind='break',pos='after',char_offset=pg,pre_char=pch,anchor=panc,source='claude:A31-dianjiao'))
        elif prev_line_end and head is not None:
            pg,panc,pch=prev_line_end
            puncts.append(dict(mark='\n\n',kind='break',pos='after',char_offset=pg,pre_char=pch,anchor=panc,source='claude:A31-dianjiao'))
        ci=0
        for k,ch in toks:
            if k=='c': ci+=1;continue
            if ch in OPEN:
                if ci<len(cell_of):
                    g,anc,c0=cell_of[ci]
                    puncts.append(dict(mark=ch,kind='point',pos='before',char_offset=g,pre_char=c0,anchor=anc,source='claude:A31-dianjiao'))
            elif ci>0:
                g,anc,c0=cell_of[ci-1]
                puncts.append(dict(mark=ch,kind='point',pos='after',char_offset=g,pre_char=c0,anchor=anc,source='claude:A31-dianjiao'))
        for ty,s,e,txt in spans:
            if e<=len(cell_of):
                eid+=1;g0,a0,_=cell_of[s];g1,a1,_=cell_of[e-1];txt=''.join(x[2] for x in cell_of[s:e])
                ents.append(dict(id=f'e{eid:05d}',type=ty,text=txt,anchor=dict(start=a0,end=a1),span=dict(start_offset=g0,end_offset=g1+1),target=dict(status='new_candidate'),source='claude:A31-dianjiao'))
        if cell_of: prev_line_end=cell_of[-1]
    if ptr<len(idx): bad.append((name,f'输出比原文少 {len(idx)-ptr} 字'))
puncts.sort(key=lambda p:(p['char_offset'],0 if p['pos']=='before' else 1))
if UMAP is not None:
    miss=[]
    for p in puncts:
        u=UMAP.get(p['anchor'])
        if u is None: miss.append(p['anchor']);continue
        p['u']=int(u);p.pop('char_offset',None)
    for e in ents:
        us,ue=UMAP.get(e['anchor']['start']),UMAP.get(e['anchor']['end'])
        if us is None or ue is None: miss.append(e['anchor']['start']);continue
        e['u_start']=int(us);e['u_end']=int(ue);e.pop('span',None)
    if miss: print('UMAP 里找不到的格位',len(miss),miss[:5],file=sys.stderr);sys.exit(1)
# 对账：段有没有缺、全册有没有格没出段
got={a for a,_ in order}
if UMAP is not None:
    lost=[k for k in UMAP if k not in got]
    if lost:
        pp=sorted({int(re.match(r'\d+',k).group()) for k in lost})
        bad.append(('全册',f'{len(lost)} 格没有标点结果，在第 {pp[0]}–{pp[-1]} 页之间（{len(pp)} 页）'))
if not order: bad.append(('全册','一个段都没找到'))
mk={p['anchor'] for p in puncts};run=n=0
for i,(an,ch) in enumerate(order+[(None,'')]):
    if an is None or an in mk:
        if n>=120: print(f'⚠ 连续 {n} 字没有标点：{order[run][0]} 起「{"".join(c for _,c in order[run:run+12])}…」',file=sys.stderr)
        run=i+1;n=0
    elif ch!='□': n+=1
if bad:
    for nm,why in bad: print(f'✗ {nm}：{why}',file=sys.stderr)
    if not PARTIAL: print('没写草稿。补齐后重跑；确实只要一部分就加 --partial',file=sys.stderr);sys.exit(1)
SCH='v0.4' if UMAP is not None else 'v0.2'
base=dict(book_id=book,volume=int(vol))
json.dump(dict(**{'$schema':f'https://open-guji.org/schema/punct/{SCH}.json','version':'0.1.0'},**base,punctuations=puncts),open(f'{out}/{vol}.{pre}.punct.draft.json','w'),ensure_ascii=False)
json.dump(dict(**{'$schema':f'https://open-guji.org/schema/entity/{SCH}.json','version':'0.1.0'},**base,entities=ents),open(f'{out}/{vol}.{pre}.entity.draft.json','w'),ensure_ascii=False)
print('puncts',len(puncts),'ents',len(ents),'bad',bad)
