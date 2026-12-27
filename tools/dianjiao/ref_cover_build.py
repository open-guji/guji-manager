import json,csv,statistics,collections,sys
BOOKS={'mj':('99k3i35yww','脉经'),'qtw':('995ejelvk0','全唐文'),'sj':('988g3f0wsu','史記'),'hs':('988g89tszv','汉书'),'sgz':('988g44mdch','三国志'),'dian':('96mid1ogzk','殿本'),'kx':('988mhdsvsz','康熙字典'),'zfl':('98y6h42f41','朱楓林集'),'qsg':('98y4ks162q','全上古文')}
def pages_of(n):
    d=json.load(open(f'/tmp/cover_{n}.json'))
    out={}  # vol(stripped)->{page:int -> (n,low)}
    for v,pg in d.items():
        if '_err' in pg: continue
        vk=v.lstrip('0') or '0'
        ns=[x[0] for x in pg.values() if x[0]]
        med=statistics.median(ns) if ns else 0
        o=out.setdefault(vk,{})
        for p,(c,r,note,k) in pg.items():
            o[int(p)]=(c, c==0 or c<0.5*med)
    return out
def ranges(pgs):
    pgs=sorted(pgs); res=[]
    for p in pgs:
        if res and p==res[-1][1]+1: res[-1][1]=p
        else: res.append([p,p])
    return res
if __name__=='__main__':
    reg={}
    for n,(ws,name) in BOOKS.items():
        try: P=pages_of(n)
        except FileNotFoundError: print('缺',n); continue
        has=[];no=[]
        for vk,o in P.items():
            ok=[p for p,(c,low) in o.items() if not low]
            lw=[p for p,(c,low) in o.items() if low]
            for a,b in ranges(ok): has.append({"vol":vk,"pages":[a,b]})
            for a,b in ranges(lw): no.append({"vol":vk,"pages":[a,b]})
        reg[ws]={"name":name,"has_ref":has,"no_ref_measured":no}
        print(name,'册',len(P),'页',sum(len(o) for o in P.values()),'有参校页',sum(b-a+1 for r in has for a,b in [r['pages']]),'无/低参校页',sum(b-a+1 for r in no for a,b in [r['pages']]))
    json.dump(reg,open('/tmp/reg_new.json','w'),ensure_ascii=False)
