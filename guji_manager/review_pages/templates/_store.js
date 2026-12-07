// 逐项存档：点一下就写一份文档 i_<安全id>（db 通不通都先存本机），重开从后台读回。
// 文档 = docOf(id,raw) 的结果字段 ＋ {id,page,how,t,_v:raw}；how：click＝人点过，page_ok＝翻页时按预选认下。
// 没有文档的项＝未确认；下游（expand/cp-apply/ledger）只认带 how 的文档。
// 翻页（「本页没问题」）用 S.savePage：把本页各项的完整文档（page_items）和 page_ok 的 id 列表一次写进 s_ 文档，
// 逐项文档照常后台补写；下游 results.expand 用 s_ 文档补齐没写成的逐项文档（全唐文 11-30：75 格只写成 50 份）。
// 还没写进后台的项数显示在翻页按钮旁（showPend），有未存的关页会先提示。
const STORES=[];
const FLUSH_PAR=16;  // 逐项文档并发写的批大小
function pendCount(){return STORES.reduce((n,f)=>n+f(),0)+(typeof PEND_DOCS==="number"?PEND_DOCS:0)}
// 翻页按钮旁的「还有 N 格未存后台」：每个 #next/#next2 后面挂一个 span.pend
function showPend(){
  const n=pendCount();
  for(const bid of ["next","next2"]){const b=document.getElementById(bid);if(!b)continue;
    let e=b.parentNode.querySelector(".pend[data-for='"+bid+"']");
    if(!e){e=document.createElement("span");e.className="pend";e.dataset.for=bid;e.setAttribute("role","status");
      e.style.cssText="font-size:12px;color:var(--bad,#b3372c);font-weight:600";b.after(e)}
    e.textContent=n?`还有 ${n} 格未存后台，请稍等`:""}
}
addEventListener("beforeunload",e=>{if(typeof DB!=="undefined"&&DB&&pendCount()>0){e.preventDefault();e.returnValue=""}});
function lsRaw(k){try{const x=localStorage.getItem(k);return x?JSON.parse(x):null}catch(e){return null}}
function makeStore(o){
  let st=lsRaw(o.key);
  if(!st){for(const [k,cv] of (o.legacy||[])){const old=lsRaw(k);if(old){try{st=cv(old)}catch(e){st=null}if(st)break}}}
  st=Object.assign({v:{},seen:0,page:0,f:""},st||{});
  // 换模板版本号后本机键变了：把旧版本键里本页认得的项并进来（t 新的为准），没存后台的随后补写，不丢旧页的尾巴
  if(o.carry&&o.has){try{for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);
    if(!k||k===o.key||!k.startsWith(o.carry))continue;const old=lsRaw(k);
    for(const id in (old&&old.v)||{}){const x=old.v[id];if(o.has(id)&&x&&x.t&&(!st.v[id]||st.v[id].t<x.t))st.v[id]=x}}}catch(e){}}
  const saved={}, S={st};
  let timer=null,inflight=false,again=false;
  const persist=()=>lsSet(o.key,st);
  const ref=id=>DB.doc(D.coll+"/i_"+safeId(id));
  const docFor=id=>{const x=st.v[id];return Object.assign({page_type:TPL.type,tpl_version:TPL.version,book:D.book},o.docOf(id,x.raw),{id,page:o.pageOf?o.pageOf(id):null,how:x.how,t:x.t,_v:x.raw})};
  const pending=()=>Object.keys(st.v).filter(id=>st.v[id].t!==saved[id]).length+Object.keys(saved).filter(id=>!st.v[id]).length;
  STORES.push(pending);
  function queue(){if(!DB){setSync("未联网存档（只存在本浏览器）");return}pendChanged();clearTimeout(timer);timer=setTimeout(flush,1000)}
  async function flush(){
    if(!DB)return;
    if(inflight){again=true;return}   // 正在写：记下，写完再补一轮（快速翻页时最后几页的标注曾丢，2026-11-23）
    inflight=true;
    try{
      // 并发写：每批 FLUSH_PAR 份同时发出（原先逐份 await，每份约 0.2 秒，40 格一页要 8 秒；2026-12-07 全上古文 1f 用户反映很慢）
      const dirty=Object.keys(st.v).filter(id=>st.v[id].t!==saved[id]);
      for(let i=0;i<dirty.length;i+=FLUSH_PAR){
        await Promise.all(dirty.slice(i,i+FLUSH_PAR).map(async id=>{const x=st.v[id];if(!x)return;
          await ref(id).set(docFor(id));saved[id]=x.t;pendChanged()}))}
      const gone=Object.keys(saved).filter(id=>!st.v[id]);
      for(let i=0;i<gone.length;i+=FLUSH_PAR){
        await Promise.all(gone.slice(i,i+FLUSH_PAR).map(async id=>{await ref(id).delete();delete saved[id];pendChanged()}))}
      setSync("已存后台");
    }catch(e){setSync("后台存档失败，重试中："+(e.code||e.message));timer=setTimeout(flush,8000)}
    finally{inflight=false;if(again){again=false;flush()}}
  }
  S.set=(id,raw,how)=>{st.v[id]={raw,how:how||"click",t:Date.now()};persist();queue()};
  S.clear=id=>{delete st.v[id];persist();queue()};
  S.raw=id=>st.v[id]?st.v[id].raw:null;
  S.how=id=>st.v[id]?st.v[id].how:null;
  S.save=persist;S.flush=flush;S.pending=pending;
  // 翻页存档：用时＋本页 id＋本页各项完整文档＋page_ok 列表，一份文档一次写完（不靠逐项后台补写）
  S.savePage=(docId,page,ids,extra)=>{
    const its=ids.filter(id=>st.v[id]).map(docFor);
    saveDoc(docId,Object.assign({kind:"secs",page,secs:takeSecs(),ids,page_ok:its.filter(d=>d.how==="page_ok").map(d=>d.id),page_items:its},extra||{}));
    clearTimeout(timer);flush()};
  S.restore=async()=>{
    const snap=await DB.collection(D.coll).get();let ch=false;
    for(const d of snap.docs){const x=d.data();
      if(!x||!d.id.startsWith("i_")||x.book!==D.book||x.id==null)continue;
      saved[x.id]=x.t||0;const cur=st.v[x.id];if(cur&&cur.t>=(x.t||0))continue;
      st.v[x.id]={raw:x._v||{},how:x.how||"click",t:x.t||0};ch=true}
    if(ch)persist();
    if(Object.keys(st.v).some(id=>st.v[id].t!==saved[id]))queue();
    setSync("已连后台");return ch};
  addEventListener("visibilitychange",()=>{if(document.hidden)flush()});addEventListener("pagehide",flush);
  return S;
}
