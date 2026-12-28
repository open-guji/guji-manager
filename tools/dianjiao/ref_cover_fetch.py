import sys,json,os,shutil,subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ws=sys.argv[1]; name=sys.argv[2]
d=Path(f'/tmp/ws_{name}'); d.mkdir(exist_ok=True); (d/'workspace.yaml').write_text(f'id: {ws}\n')
os.environ['GUJI_WORKSPACE']=str(d)
sys.path.insert(0,'/home/user/guji-manager')
from guji_manager.datastore import packs as PK
vols=sorted({ln.split('/')[2] for ln in subprocess.run(['guji','products','pack','list'],capture_output=True,text=True).stdout.splitlines() if f'products/{ws}/' in ln}, key=lambda x:(len(x),x))
only=set(sys.argv[3].split(',')) if len(sys.argv)>3 else None
if only: vols=[v for v in vols if v.lstrip('0') in only or v in only]
out={}
def one(v):
    root=Path(f'/tmp/prod3/{name}')
    try: PK.fetch_products(v,root,label=None,force=True,steps=['align_ref','char_decide'])
    except Exception as e: return v,{'_err':str(e)[:80]}
    res={}
    tot={}
    for f in sorted((root/v/'char_decide').glob('p*.json')):
        try: cd=json.loads(f.read_text())['char_decide']
        except Exception: continue
        tot[int(cd.get('page') or f.stem[1:])]=sum(len(c.get('chars') or []) for c in cd.get('columns') or [])
    for f in sorted((root/v/'align_ref').glob('p*.json')):
        try: a=json.loads(f.read_text())['align_ref']
        except Exception: continue
        p=int(a.get('page') or f.stem[1:]); ch=a.get('chars') or []
        real=sum(1 for c in ch if (c.get('align_char') or '').strip())
        res[str(p)]=[tot.get(p),real,len(ch),len(a.get('coord') or []),bool(a.get('anchored')),(a.get('note') or '')[:20],a.get('corpus_fingerprint') or '']   # 第 7 项：该页参校底本指纹（0.8.206）
    shutil.rmtree(root/v,ignore_errors=True)
    return v,res
with ThreadPoolExecutor(3) as ex:
    for v,res in ex.map(one,vols): out[v]=res
json.dump(out,open(f'/tmp/cover2_{name}.json','w'),ensure_ascii=False)
print(name,'done',sum(len(x) for x in out.values()),file=sys.stderr)
