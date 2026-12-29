#!/usr/bin/env python3
"""专名匹配：entity.json（conv 产出）→ 对 book-index Entity 的 target 状态。
用法：match.py ENT.json... --index /path/to/book-index [--alias extra.tsv] [--annot extra.tsv] [--era han|朝代,…] -o OUT.json
规则：名称→异体归一(opencc t2s＋EXT)→别名表→按类型过滤→唯一=matched；同名多个时按注家表朝代选，选中记 by=annotator；其余 ambiguous；无=new_candidate。地／邦／官同名多条时，若恰有一条 concept 级则 matched(by=concept)。
书名（Work 层）不在 Entity 里，状态 no_work_layer，另接。人名唯一≠安全：单字名标 weak=True，须抽检。"""
import json,glob,sys,os,collections,argparse
import opencc
T=opencc.OpenCC('t2s')
EXT={'𤣥':'玄','隠':'隱','觧':'解','䝉':'蒙','𫝊':'傳','廵':'巡','髙':'高','夀':'壽','敎':'教','羙':'美','隂':'陰','歴':'歷','黒':'黑','懐':'懷','臯':'皋','㑹':'會','釡':'釜','𣏌':'杞','兠':'兜','蓻':'藝','蓺':'藝','冣':'最','䖍':'虔','穣':'穰'}
def K(n): return T.convert(''.join(EXT.get(c,c) for c in n))
#: 书的时代窗（--era）。人／時只自动挂窗内的；朝代字段空的条不算窗外。
ERAS={'han':('上古','黄帝','五帝','唐尧','虞舜','夏','商','殷','周','春秋','战国','先秦','秦','汉','西汉','前汉','新','新朝')}
#: 汉代郡国名（《汉书·地理志》郡国＋西汉旧王国）：单说这些名字按郡／国挂
HAN_JUN=frozenset(('京兆 左馮翊 右扶風 弘農 河東 太原 上黨 河內 河南 陳留 潁川 汝南 南陽 江夏 廬江 九江 山陽 濟陰 鉅鹿 常山 清河 勃海 平原 千乘 濟南 泰山 北海 '
 '東萊 琅邪 東海 臨淮 會稽 丹揚 豫章 桂陽 武陵 零陵 漢中 廣漢 犍爲 越嶲 益州 牂柯 武都 隴西 金城 天水 武威 張掖 酒泉 敦煌 安定 北地 西河 朔方 五原 雲中 '
 '定襄 雁門 上谷 漁陽 右北平 遼西 遼東 玄菟 樂浪 南海 鬱林 蒼梧 交趾 合浦 九真 日南 廣平 真定 中山 信都 河間 廣陽 菑川 膠東 膠西 高密 城陽 淮陽 東平 '
 '泗水 廣陵 六安 長沙 濟北 衡山 臨江').split())
def era_of(spec):
    if not spec: return None
    return {T.convert(x) for x in ERAS.get(spec,spec.split(',')) if x}
def in_era(d,era):
    """条目朝代（可能写成「西漢末」「秦漢」「春秋齊」）落在窗内＝True，窗外＝False，没写＝None。"""
    d=T.convert(d or '')
    if not d: return None
    if d.startswith(('东汉','后汉','南','北','后','蜀','曹','孙','西晋','东晋','西夏','西魏','西辽')): return False
    return any(d.startswith(x) for x in era)
SUB={'人':{'people'},'地':{'place'},'邦':{'place','dynasty','collective'},'官':{'office'},'時':{'reign','dynasty'}}
HERE=os.path.dirname(os.path.abspath(__file__))
def tsv(p):
    r={}
    for l in open(p,encoding='utf8'):
        if l.startswith('#') or not l.strip(): continue
        f=l.rstrip('\n').split('\t');r[f[0]]=f[1:]
    return r
class Idx(collections.defaultdict): pass
import re
def build_index(root):
    idx=Idx(list);pid={};hint={}
    for f in glob.glob(f'{root}/Entity/*/*/*/*.json'):
        try:d=json.load(open(f,encoding='utf8'))
        except Exception: continue
        names=[d.get('primary_name')]+[a if isinstance(a,str) else (a or {}).get('name') for a in d.get('alt_names') or []]
        pid[d['id']]=d.get('primary_name')
        ps=set()
        for h in d.get('history') or []:
            if isinstance(h,dict) and h.get('parent_id'): ps.add(h['parent_id'])
        hint[d['id']]=(ps,re.findall(r'見於：([^。；]+)',d.get('ai_note') or ''))
        rec=(d['id'],d.get('subtype'),d.get('dynasty') or '',d.get('primary_name'),d.get('place_level') or d.get('office_level') or '')
        for n in set(x for x in names if x): idx[K(n)].append(rec)
    # 上下文提示词：上级条名＋ai_note「見於：」列出的县／州府名，供同名消歧
    ctxn={i:set(pid[p] for p in ps if p in pid)|set(x for t in ts for x in re.split('[、，,]',t)) for i,(ps,ts) in hint.items()}
    idx.ctxnames=ctxn
    return idx
#: 諡字：「魏文侯」＝国名＋諡＋侯，仍是人名
SHI=frozenset('文武宣元成哀平惠景昭孝穆莊桓靈獻懿恭定敬肅簡烈襄威康頃共釐僖幽厲殤戴思節靖貞安懷閔愍德明章和順沖質聲夷悼')
def is_place_hou(name,idx):
    """「地名＋侯」（平阿侯、曲陽侯、淮陰侯）：指具体某人时也标官名（用户 12-28 定）。
    「国名＋諡＋侯」（魏文侯）不算，仍标人名。地名以库内 place／dynasty 条为准（含「名＋縣／國／侯國」）。"""
    if len(name)<2 or name[-1]!='侯': return False
    stem=name[:-1]
    if len(stem)==1 and stem in SHI: return False   # 文侯、武侯：单个諡字＋侯是谥称
    def place(s): return any(x[1] in ('place','dynasty') for n in (s,s+'縣',s+'国',s+'侯国',s+'郡') for x in idx.get(K(n),[]))
    return place(stem)
def match(e,idx,alias,annot,era=None):
    if e['tag']=='人' and is_place_hou(e['text'],idx):
        e['tag']='官'
        r=match(e,idx,alias,annot,era)
        r['retag']='人→官'
        return r
    t=e['tag'];name=e['text']
    if t in('书','書'): return dict(status='no_work_layer')
    key=name
    if name in alias and alias[name][1] in ('人',t): key=alias[name][0]
    c=[x for x in idx.get(K(key),[]) if x[1] in SUB.get(t,set())]
    by='alias' if key!=name else 'name'
    if t=='邦':   # 有朝代／政权条就不挂同名古国、地名条（秦→新秦、唐→新唐 这类）
        for sub in ('dynasty','collective'):
            c2=[x for x in c if x[1]==sub]
            if c2: c=c2;break
    if t=='地' and era and era<=era_of('han') and K(key) in {K(n) for n in HAN_JUN}:
        # 汉代书里单说「河東」「中山」指郡／国，不挂同名县、府；库里郡国条常只叫「河東郡」，按「名＋郡／國」查
        jun={x[0]:x for s in ('郡','國') for x in idx.get(K(key+s),[]) if x[1]=='place' and K(x[3])==K(key+s)}
        if jun: c=list(jun.values());by='jun'
    if not c: return dict(status='new_candidate')
    if era and t in ('人','時') and name not in annot:   # 注家／引称人物表里的不按时代卡
        inside=[x for x in c if in_era(x[2],era)]
        if inside:
            if len(c)>1: by='era'
            c=inside
        else:
            c2=[x for x in c if in_era(x[2],era) is None]
            if not c2: return dict(status='ambiguous',by='out_of_era',cands=[x[0] for x in c[:5]],n=len(c))
            c=c2
    if len(c)>1 and t=='人' and name in annot:
        d=annot[name][0];c2=[x for x in c if d in x[2]]
        if len(c2)==1: c=c2;by='annotator'
    if len(c)>1 and t in ('地','邦','官'):
        c2=[x for x in c if x[4]=='concept']
        if len(c2)==1: c=c2;by='concept'   # 跨朝代概念条，朝代留给后续按上下文挂具体条
    if len(c)>1 and t in ('地','邦') and e.get('ctx'):
        cn=getattr(idx,'ctxnames',{})
        c2=[x for x in c if any(n and n!=name and n in e['ctx'] for n in cn.get(x[0],()))]
        if len(c2)==1:   # 上下文里出现了该条的上级／所在县名：只作提示，不升 matched（册1–2 抽样约一半不稳，句里常列多个同名地）
            return dict(status='ambiguous',by='ctx_hint',prefer=c2[0][0],cands=[x[0] for x in c[:5]],n=len(c))
    st='matched' if len(c)==1 else 'ambiguous'
    r=dict(status=st,by=by,cands=[x[0] for x in c[:5]],n=len(c))
    if st=='matched' and t=='人' and len(name)==1 and by in ('name','era'): r['weak']=True
    return r
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('ents',nargs='+');ap.add_argument('--index',required=True)
    ap.add_argument('--alias');ap.add_argument('--annot');ap.add_argument('--era');ap.add_argument('-o',required=True)
    a=ap.parse_args()
    alias=tsv(f'{HERE}/alias.tsv');annot=tsv(f'{HERE}/annotators.tsv')
    if a.alias: alias.update(tsv(a.alias))
    if a.annot: annot.update(tsv(a.annot))
    idx=build_index(a.index);out=[];st=collections.Counter()
    for f in a.ents:
        for e in json.load(open(f,encoding='utf8'))['entities']:
            e['target']=match(e,idx,alias,annot,era_of(a.era));st[(e['tag'],e['target']['status'],e['target'].get('by',''))]+=1;out.append(e)
    for k,v in sorted(st.items()): print(k,v)
    json.dump(out,open(a.o,'w',encoding='utf8'),ensure_ascii=False)
