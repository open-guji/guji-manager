# 目录页配篇题（第二步，含补短题）：读 toc_match.json 生成目录页参照段（#@ QTW_TOC_04_pNNNN）与页钉位行；卷首「欽定全唐文卷N目錄」、帝号行（高祖/太宗＋卷次）按图补，长题按图上字数跨列拆，MANUAL 里放人看图定的列。
# 用法：python3 toc_build.py <toc_corpus.txt> <toc_pins.jsonl>，再把两份分别追加进语料与 page_pins.jsonl
#
"""由 toc_match.json 生成目录页参照：每列＝本卷正文 Kanripo 里配上的篇题（跨列的长题按图上字数拆），
卷首「欽定全唐文卷N目錄」按图补。输出语料追加段与页钉位行。"""
import json,re,sys,difflib
from volcfg import *
m=json.load(open(sys.argv[3] if len(sys.argv)>3 else f'/tmp/claude/toc_match_{VOL}.json'))
CN='〇一二三四五六七八九十'
def cn(n):
    '''卷次 → 中文數字（1–999）：十一、二十、一百五、一百十'''
    D='〇一二三四五六七八九'; h,t,u=n//100,n//10%10,n%10; o=''
    if h: o+=D[h]+'百'
    if t: o+=('' if t==1 else D[t])+'十'   # 书影卷名栏：一百十、一百十一（不写「一十」），也不写「〇」（一百五）；2026-12-02 核 028p77／030p153／053p85 等
    if u: o+=D[u]
    return o
#: 识别全错、自动配不上的列，人看图定（Kanripo 正文里有同名篇题）
sec=[];pins=[];stat={'title':0,'split':0,'head':0,'skip':0}
for pg,cols in sorted(m.items(),key=lambda x:int(x[0])):
    pg=int(pg); lines=[]; pend=None
    for col,s,best,r in cols:
        if not s: continue
        if (pg,col) in MANUAL: lines.append(MANUAL[(pg,col)]); stat['head']+=1; continue
        if pend:
            lines.append(pend[:len(s)]); pend=pend[len(s):] or None; stat['split']+=1; continue
        if '目錄' in s or s.startswith('欽定'):
            lines.append(f'欽定全唐文卷{cn(JUAN[pg])}目錄'); stat['head']+=1; continue
        if re.fullmatch(r'(高祖|太宗|高宗|中宗|睿宗|玄宗|肅宗|代宗|德宗|順宗|憲宗|穆宗|敬宗|文宗|武宗|宣宗|懿宗|僖宗|昭宗|哀帝|殤帝|則天皇后)[一二三四五六七八九十]*', s):
            lines.append(s); stat['head']+=1; continue
        t=(best or '').replace('<','').replace('>','')
        cov=sum(b.size for b in difflib.SequenceMatcher(None,s,t).get_matching_blocks())/max(1,len(t))
        if best is None or len(s)<=2 or (r<0.4 and cov<0.6 and not (len(t)==len(s) and r>=0.3)): lines.append(''); stat['skip']+=1; continue
        if len(t)>len(s)+2:
            # 句内片段留空（12-16，CV4 查 22 格目录页参校行错）：配到的是正文里含篇题的整句（如 072:37「兆遂為田獲三狐賦余因應云」），
            # 篇题不在句首（识别串开头两字出现在 t 的 ≥2 位）就不是长题跨列，写进去参校行必错：留空，不设 pend（该格按无参校走）。
            k=t.find(s[:2])
            if k<0 or k>1: lines.append(''); stat['frag']=stat.get('frag',0)+1; continue
            lines.append(t[k:k+len(s)]); pend=t[k+len(s):]; stat['split']+=1
        else: lines.append(t); stat['title']+=1
    head=f'QTW_TOC_{VOL}_p{pg:04d}'
    sec.append(f'#@ {head}\n'+''.join(l+'\n' for l in lines if l))
    pins.append({"book":VOL,"page":pg,"head":head})
open(sys.argv[1],'w',encoding='utf-8').write(''.join(sec))
open(sys.argv[2],'w').write(''.join(json.dumps(p)+'\n' for p in pins))
print(stat)
