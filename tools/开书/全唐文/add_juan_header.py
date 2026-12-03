# 每卷第 01a 半叶的首列是「欽定全唐文卷N…」卷名栏，Kanripo 没录，逐列本整页少一行 → 该页所有列都错 1 位（2026-11-01 册05–15 共 43 页、约 435 个 S 格）。
# 做法：在每个 `#@ …NKFB_NNNN-01a` 头后插一行「欽定全唐文卷<中文数>」占位列。已有则不重复插。只改逐列本。
# 用法：python3 add_juan_header.py <逐列本> <输出> [最小卷号，缺省 1]（全唐文传 7；卷1–6 由 make_grid_corpus 用 also 补）
import re,sys
D='零一二三四五六七八九'
def cn(n):
    if n>=1000: return '一千'+(cn(n%1000) if n%1000 else '')
    if n<10: return D[n]
    if n<20: return '十'+(D[n%10] if n%10 else '')
    if n<100: return D[n//10]+'十'+(D[n%10] if n%10 else '')
    # 书影卷名栏的写法（2026-12-02 对 028p77 卷101、030p153 卷110、031p5 卷111、033p45 卷120、055p143 卷210、029p133 卷106）：
    # 不写「零」（卷一百一、一百六），十几不写「一」（卷一百十、一百十一），二十以上照常（一百二十）
    h=D[n//100]+'百'; r=n%100
    if r==0: return h
    if r<10: return h+D[r]
    if r<20: return h+'十'+(D[r%10] if r%10 else '')
    return h+D[r//10]+'十'+(D[r%10] if r%10 else '')

def add_headers(lines,min_juan=1,also=()):
    """also：小于 min_juan 也要补的卷号（册003 卷1–2，2026-11-08；册04 卷3–6 已定稿不动）。"""
    res=[];n=0
    for i,l in enumerate(lines):
        res.append(l)
        m=re.match(r'#@ KR4h0168_NKFB_(\d{4})-01a$',l.strip())
        if m and (int(m.group(1))>=min_juan or int(m.group(1)) in also):
            h='欽定全唐文卷'+cn(int(m.group(1)))
            if not (i+1<len(lines) and lines[i+1]==h): res.append(h);n+=1
    return res,n
if __name__=='__main__':
    src,out=sys.argv[1:3]
    min_juan=int(sys.argv[3]) if len(sys.argv)>3 else 1
    res,n=add_headers(open(src,encoding='utf-8').read().split('\n'),min_juan)
    open(out,'w',encoding='utf-8').write('\n'.join(res))
    print('插入',n,'行')
