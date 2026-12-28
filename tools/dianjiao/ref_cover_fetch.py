import sys,json,os,shutil,subprocess,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ws=sys.argv[1]; name=sys.argv[2]
d=Path(f'/tmp/ws_{name}'); d.mkdir(exist_ok=True); (d/'workspace.yaml').write_text(f'id: {ws}\n')
os.environ['GUJI_WORKSPACE']=str(d)
sys.path.insert(0,'/home/user/guji-manager')
from guji_manager.datastore import packs as PK
src=PK._client()
vols=sorted({ln.split('/')[2] for ln in subprocess.run(['guji','products','pack','list'],capture_output=True,text=True).stdout.splitlines() if f'products/{ws}/' in ln}, key=lambda x:(len(x),x))
print(name,'vols',len(vols),file=sys.stderr)
out={}
def one(v):
    root=Path(f'/tmp/prod2/{name}'); 
    try:
        PK.fetch_products(v,root,label=None,force=True,steps=['align_ref'])
    except Exception as e:
        return v,{'_err':str(e)[:80]}
    res={}
    for f in sorted((root/v/'align_ref').glob('p*.json')):
        try: a=json.loads(f.read_text())['align_ref']
        except Exception: continue
        ch=a.get('chars') or []
        n=len(ch); r=sum(1 for c in ch if (c.get('align_char') or '').strip())
        res[str(a.get('page') or int(f.stem[1:]))]=[n,r,(a.get('note') or '')[:30],a.get('ref_kind')]
    shutil.rmtree(root/v,ignore_errors=True)
    return v,res
with ThreadPoolExecutor(4) as ex:
    for v,res in ex.map(one,vols): out[v]=res
json.dump(out,open(f'/tmp/cover_{name}.json','w'),ensure_ascii=False)
print(name,'done',sum(len(x) for x in out.values()),'pages',file=sys.stderr)
