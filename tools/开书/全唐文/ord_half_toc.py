# 目录页尾的作者行单字卷次也写成半格小注：「崔融一」→「崔融<一>」（与 make_grid_corpus.py 第 5 参数 1 配套，2026-12-01 候选）。
# 只改 `#@ QTW_TOC_` 段里「名＋单字卷次」且该串在正文里已作为 <一> 作者行出现过的行（避免误伤篇题）。
# 用法：python3 ord_half_toc.py <make_grid_corpus 输出(第5参数1)> <带目录尾的旧语料> <输出>
import re,sys
body,old,out=sys.argv[1:4]
O='[一二三四五六七八九]'
A=re.compile(r'^　?([^\s<>　#]{1,8})<('+O+')>$')
S={m.group(1)+m.group(2) for l in open(body,encoding='utf-8').read().split('\n') if (m:=A.match(l))}
T=re.compile(r'^([^\s<>　#]{1,8})('+O+')$')
res=[];n=0;m2=0;intoc=False
for l in open(old,encoding='utf-8').read().split('\n'):
    if l.startswith('#@ '): intoc=l.startswith('#@ QTW_TOC_')
    elif intoc and l.startswith('欽定全唐文卷') and l.endswith('目錄'):
        l2=re.sub(r'百[〇零]','百',l).replace('百一十','百十')   # 目录页卷名栏数字照书影写法（一百五、一百十），旧 toc_build 写成一百〇五、一百一十
        if l2!=l: m2+=1; l=l2
    elif intoc and (m:=T.match(l)) and m.group(1)+m.group(2) in S:
        l=m.group(1)+'<'+m.group(2)+'>'; n+=1
    res.append(l)
# 正文换成新的：旧语料里第一个 QTW_TOC 头之前的部分丢弃，接新正文
i=next(i for i,l in enumerate(res) if l.startswith('#@ QTW_TOC_'))
nb=open(body,encoding='utf-8').read().rstrip('\n').split('\n')
open(out,'w',encoding='utf-8').write('\n'.join(nb+res[i:]))
print('目录页卷名栏改',m2,'行；目录尾卷次改',n,'行；正文',len(nb),'行')
