const $=id=>document.getElementById(id);
const TPL={type:D.page_type,version:D.tpl_version};
// 用时：只算有操作的时间，两次操作间隔超过 30 秒按 30 秒计（走开不算）
const T={secs:0,last:Date.now()};
function tick(){const n=Date.now();T.secs+=Math.min(n-T.last,30000)/1000;T.last=n}
addEventListener("pointerdown",tick);addEventListener("keydown",tick);
function takeSecs(){tick();const s=Math.round(T.secs*10)/10;T.secs=0;return s}
let DB=null;
// 存档状态放页面右下角浮签（position:fixed，不占版面）：放页顶会随字数变宽变窄、把整页排版挤得跳动（sheldon 12-09）。
// 「已存」类状态 2 秒后淡出；失败、未存、没联网的一直留着。页顶的 #sync 留空不再写。
let SAVE_TIP=null,SAVE_TIP_T=null,SAVE_MSG="",SAVE_PEND=0;
function saveTip(){
  if(!SAVE_TIP){SAVE_TIP=document.createElement("div");SAVE_TIP.id="savetip";SAVE_TIP.setAttribute("role","status");
    SAVE_TIP.style.cssText="position:fixed;right:10px;bottom:10px;z-index:9000;max-width:60vw;padding:4px 10px;border-radius:6px;background:var(--panel,#fff);border:1px solid var(--line,#ccc);font-size:12px;color:var(--muted,#666);pointer-events:none;transition:opacity .4s;opacity:0";
    (document.body||document.documentElement).appendChild(SAVE_TIP)}
  const bad=/失败|未联网|没开|未存/.test(SAVE_MSG)||SAVE_PEND>0;
  SAVE_TIP.textContent=SAVE_PEND>0?`正在存后台（${SAVE_PEND}）`:SAVE_MSG;
  SAVE_TIP.style.color=/失败|没开/.test(SAVE_MSG)?"var(--bad,#b3372c)":"var(--muted,#666)";
  SAVE_TIP.style.opacity=SAVE_TIP.textContent?"1":"0";clearTimeout(SAVE_TIP_T);
  if(!bad&&SAVE_TIP.textContent)SAVE_TIP_T=setTimeout(()=>{SAVE_TIP.style.opacity="0"},2000)}
function setSync(t){SAVE_MSG=String(t||"").replace(/ · .*$/,"");saveTip()}
// 页没开 db（发布时没带 capabilities {"db":{}}）时点了只存本机、收不回（史記印框页 12-01 读回为空）：页顶挂红条叫人先别标
function noDbBanner(why){
  if(document.getElementById("nodb"))return;
  const b=document.createElement("div");b.id="nodb";b.setAttribute("role","alert");
  b.style.cssText="position:sticky;top:0;z-index:9999;background:#b3372c;color:#fff;padding:10px 14px;font-weight:700;font-size:15px;line-height:1.5";
  b.textContent="本页没连上后台存档（db），点了只存在本浏览器、收不回。请先别标，告诉出页方重发（发布要带 db 能力）。"+(why?"（"+why+"）":"");
  (document.body||document.documentElement).prepend(b);setSync("没开后台存档：只存在本浏览器")}
// 出页机缺字体时页上大批字显码位（ZM 12-01）：build 给了 D.font_warn 就页顶挂红条
(function fontWarnBanner(){
  if(typeof D==="undefined"||!D||!D.font_warn)return;
  const put=()=>{if(document.getElementById("fontwarn"))return;
    const b=document.createElement("div");b.id="fontwarn";b.setAttribute("role","alert");
    b.style.cssText="background:#b3372c;color:#fff;padding:10px 14px;font-weight:700;font-size:15px;line-height:1.5";
    b.textContent=D.font_warn;(document.body||document.documentElement).prepend(b)};
  if(document.body)put();else addEventListener("DOMContentLoaded",put)})();
function openGujiDB(){
  const m=/^\/review\/([A-Za-z0-9][A-Za-z0-9_-]{1,79})\/?$/.exec(location.pathname);
  const sp=new URLSearchParams(location.search);
  const slug=sp.get("slug")||(m&&m[1])||"",coll=sp.get("coll")||"",exp=sp.get("exp")||"",sig=sp.get("sig")||"";
  if(!slug||!coll||!exp||!sig)return null;
  const qs=`?slug=${encodeURIComponent(slug)}&exp=${encodeURIComponent(exp)}&sig=${encodeURIComponent(sig)}`;
  const req=async(method,path,body)=>{
    const r=await fetch(path+qs,{method,headers:body!==undefined?{"content-type":"application/json"}:undefined,body:body!==undefined?JSON.stringify(body):undefined,credentials:"omit"});
    if(!r.ok)throw new Error("HTTP "+r.status);return r.json()};
  const wrap=(id,d)=>({id,exists:d!=null,data:()=>d});
  return {
    doc(p){const i=p.indexOf("/"),c=i>0?p.slice(0,i):coll,id=i>0?p.slice(i+1):p;
      const u=`/v1/review-docs/${encodeURIComponent(c)}/${encodeURIComponent(id)}`;
      return {set:doc=>req("PUT",u,doc),get:async()=>{const r=await req("GET",u);return wrap(id,r.exists?r.data:null)},delete:()=>req("DELETE",u)}},
    collection(c){const u=`/v1/review-docs/${encodeURIComponent(c||coll)}`;
      return {get:async()=>{const r=await req("GET",u);return {docs:(r.docs||[]).map(x=>wrap(x.id,x.data))}}}}
  };
}
async function initDB(onReady){
  DB=openGujiDB();
  if(!DB){try{DB=await claude.use("db")}catch(e){DB=null;noDbBanner(e&&(e.code||e.message)||"");return}}
  if(!DB){noDbBanner("");return}
  try{if(onReady)await onReady()}catch(e){}}
// 后台 db 的文档 id 只认 ASCII：字母、数字、下划线原样，其余（中文书名、- 等）按 UTF-8 字节写成 -xx，一一对应不撞号
function safeId(s){return Array.from(new TextEncoder().encode(String(s)),b=>/[A-Za-z0-9_]/.test(String.fromCharCode(b))?String.fromCharCode(b):"-"+b.toString(16).padStart(2,"0")).join("")}
// 整份文档写一次；失败按 2、5、10、20 秒重试，重试期间算「未存后台」（showPend 显示在翻页按钮旁）。
let PEND_DOCS=0;
function pendChanged(){if(typeof showPend==="function")showPend()}
async function saveDoc(id,doc){
  id=safeId(id);
  doc=Object.assign({page_type:TPL.type,tpl_version:TPL.version,book:D.book},doc);
  if(!DB){setSync("未联网存档（只存在本浏览器）");return false}
  PEND_DOCS++;pendChanged();
  try{
    for(const w of [0,2000,5000,10000,20000]){
      if(w)await new Promise(r=>setTimeout(r,w));
      try{await DB.doc((D.coll||"review")+"/"+id).set(doc);setSync("已存后台 · "+id);return true}
      catch(e){setSync("后台存档失败，重试中："+(e.code||e.message))}
    }
    setSync("后台存档失败（"+id+"），请别关页，点「导出」复制备份");return false;
  }finally{PEND_DOCS--;pendChanged()}
}
function lsGet(k,d){try{const s=localStorage.getItem(k);return s?Object.assign(d,JSON.parse(s)):d}catch(e){return d}}
function lsSet(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
function showOut(obj){$("out").value=JSON.stringify(obj);$("dlg").showModal()}
function wireDlg(){$("close").onclick=()=>$("dlg").close();$("copy").onclick=async()=>{const t=$("out");try{await navigator.clipboard.writeText(t.value)}catch(e){t.select()}$("copy").textContent="已复制"}}
// 字块放大框（共用组件，不管存档）。glyphBox(src,{size,label,alt,dims}) → 固定 size×size 框，图等比放大撑满，宽扁字也看得清；
// glyphPair([{src,label,alt}],{size,shared,dims}) → 并排；shared（默认 true）几张图用同一倍数（按最大那张定），看得出大小差。
function glyphBox(src,o){
  o=o||{};const c=document.createElement("div");c.className="gcell";
  const b=document.createElement("div");b.className="gbox";if(o.size)b.style.setProperty("--gbox",o.size+"px");
  const im=document.createElement("img");im.alt=o.alt||o.label||"字块";im.decoding="async";b.appendChild(im);c.appendChild(b);
  const cap=document.createElement("div");cap.className="gcap";
  if(o.label){const l=document.createElement("b");l.textContent=o.label;cap.appendChild(l)}
  const dm=document.createElement("span");cap.appendChild(dm);if(o.label||o.dims!==false)c.appendChild(cap);
  im.onload=()=>{if(o.dims!==false)dm.textContent=(o.label?" ":"")+im.naturalWidth+"×"+im.naturalHeight;if(o.onload)o.onload(im)};im.onerror=()=>{if(o.onload)o.onload(im)};
  im.src=src||"";c.img=im;c.box=b;return c;
}
function glyphPair(items,o){
  o=o||{};const shared=o.shared!==false&&items.length>1,row=document.createElement("div");row.className="gpair";
  const cells=[];let left=items.length;
  const fit=()=>{ // 同一倍数：框内可用边长 ÷ 几张图里最大的边
    const inner=(o.size||parseFloat(getComputedStyle(cells[0].box).getPropertyValue("--gbox"))||120)-10;
    const m=Math.max(1,...cells.map(c=>Math.max(c.img.naturalWidth,c.img.naturalHeight)));
    for(const c of cells){c.box.classList.add("shared");c.img.style.width=(c.img.naturalWidth*inner/m)+"px";c.img.style.height=(c.img.naturalHeight*inner/m)+"px"}
  };
  for(const it of items){const c=glyphBox(it.src,Object.assign({},o,{label:it.label,alt:it.alt,onload:()=>{if(shared&&--left===0)fit()}}));cells.push(c);row.appendChild(c)}
  row.cells=cells;return row;
}
// 字形库存图按墨迹放大显示（2026-12-01）：库图是 256×256 白底画布、墨迹居中、只缩不放，史記一个字只占画布 1/3–1/2，
// 页上看着又小又大小不一。D.ink_fit 开时，256×256 的图在显示时按墨迹外框裁出、等比放大撑满（仍出 256×256，版式不变），
// 角上小字「原 NN%」＝原墨迹高占画布的比例，好比字号。只改显示，存图与结果不动。别的尺寸（页面切图）不动；img 带 data-noink 的跳过。
function inkFit(img){
  if(!img||img.dataset.ink!==undefined||img.dataset.noink!==undefined)return;
  const W=img.naturalWidth,H=img.naturalHeight;
  if(W!==256||H!==256){img.dataset.ink="";return}
  let px;try{const c=document.createElement("canvas");c.width=W;c.height=H;const g=c.getContext("2d");g.fillStyle="#fff";g.fillRect(0,0,W,H);g.drawImage(img,0,0);px=g.getImageData(0,0,W,H).data}catch(e){img.dataset.ink="";return}
  const rows=new Uint16Array(H),cols=new Uint16Array(W);
  for(let y=0;y<H;y++)for(let x=0;x<W;x++){const i=(y*W+x)*4;if(px[i]*.299+px[i+1]*.587+px[i+2]*.114<160){rows[y]++;cols[x]++}}
  const span=a=>{let lo=-1,hi=-1;for(let i=0;i<a.length;i++)if(a[i]>=2){if(lo<0)lo=i;hi=i}return [lo,hi]};   // 少于 2 点的行列当噪点
  const [y0,y1]=span(rows),[x0,x1]=span(cols);
  if(y0<0||x0<0){img.dataset.ink="";return}
  const bw=x1-x0+1,bh=y1-y0+1,m=Math.max(bw,bh),pct=Math.round(bh/H*100);
  img.dataset.ink=String(pct);
  if(m<H*0.85){
    const c=document.createElement("canvas");c.width=W;c.height=H;const g=c.getContext("2d");
    g.fillStyle="#fff";g.fillRect(0,0,W,H);g.imageSmoothingEnabled=true;g.imageSmoothingQuality="high";
    const s=(W*0.92)/m;g.drawImage(img,x0,y0,bw,bh,(W-bw*s)/2,(H-bh*s)/2,bw*s,bh*s);
    img.src=c.toDataURL("image/png");
  }
  const p=img.parentNode;if(!p||p.querySelector(":scope>.inkr"))return;
  if(getComputedStyle(p).position==="static")p.style.position="relative";
  const t=document.createElement("span");t.className="inkr";t.textContent="原 "+pct+"%";
  t.title="库存图里墨迹高占 256 画布的 "+pct+"%（显示已放大撑满，比字号看这个数）";
  t.style.cssText="position:absolute;right:2px;bottom:1px;font:10px/1 system-ui,sans-serif;color:#6d716a;background:rgba(255,255,255,.8);padding:1px 2px;border-radius:2px;pointer-events:none";
  p.appendChild(t);
}
if(D.ink_fit){
  document.addEventListener("load",e=>{if(e.target&&e.target.tagName==="IMG")inkFit(e.target)},true);
  addEventListener("DOMContentLoaded",()=>{for(const im of document.images)if(im.complete&&im.naturalWidth)inkFit(im)});
}
