// Views share a verified ledger. Selection, pan and filter never mutate evidence.
const desk=(()=>{
const E=esc, n=x=>Number(x).toFixed(pro161?6:digits161), btn=(label,click,cls='')=>`<button class="${cls}" onclick="desk.${click}">${E(label)}</button>`
const optsV=(arr,current)=>arr.map(([v,l])=>`<option value="${E(v)}" ${v===current?'selected':''}>${E(l)}</option>`).join('')
const style=document.createElement('style')
style.textContent=`
.wide nav{display:none}.wide main{width:100%;margin:0;max-width:none}
#desk{height:100vh;display:grid;grid-template-rows:auto 1fr auto;grid-template-columns:214px minmax(0,1fr) 334px;font:14px/1.45 "Microsoft YaHei",sans-serif;--paper:#fff}
#desk button,#desk input,#desk select{font:inherit;padding:5px 8px;border-radius:5px}
#desk .on{background:#d9f3ed;border-color:#218575;color:#075f57;font-weight:600}
#desk header,#desk footer{grid-column:1/-1;background:#102e40;color:#f8fafc;display:flex;align-items:center;flex-wrap:wrap;padding:9px 14px;gap:6px}
#desk footer{background:#e2ebee;color:#234456;border-top:1px solid #bfcfd7;font-size:13px}
#desk aside{overflow:auto;padding:12px;background:var(--paper);overflow-wrap:anywhere;scrollbar-width:thin}
#desk h3{margin:14px 0 8px;font-size:15px}#desk h2{font-size:18px}
#desk .pick{display:block;width:100%;text-align:left;margin:5px 0}
#desk .sub{font-size:12px;color:#567185}
#desk .pair{padding:8px 0;border-bottom:1px solid #d7e1e5}
#desk details{padding:8px 0}#desk summary{cursor:pointer;font-weight:600}
#desk .mark{display:inline-block;padding:2px 5px;border-radius:4px;background:#fff1d3;color:#7d5010}
#desk .amount{font:600 19px/1.6 Consolas;color:#006959}
#desk .chip{background:#1d465a;color:white;border:1px solid #4a6778}
#desk .tools{display:flex;gap:5px;align-items:center;flex-wrap:wrap;background:#e6eef2;padding:6px}
#desk .tools select{max-width:190px}
#desk svg{width:100%;height:100%;user-select:none;touch-action:none;display:block;cursor:grab}
#desk svg [data-pick]{cursor:pointer}
#desk .plot{display:grid;min-height:0;grid-template-rows:auto 1fr auto;position:relative;background:#0b2030}
#desk .legend{display:flex;gap:12px;padding:6px 10px;color:white;background:#153348;flex-wrap:wrap;font-size:12px}
#desk.left{grid-template-columns:0 1fr 334px}#desk.right{grid-template-columns:214px 1fr 0}
#desk.left.right{grid-template-columns:0 1fr 0}#desk.left #side,#desk.right #info{visibility:hidden}
#desk dialog{border:none;border-radius:12px;color:#203f4d;padding:22px;width:475px;max-width:93vw;max-height:87vh;box-shadow:0 20px 60px #031b2b40}
#desk dialog::backdrop{background:#0d2d42aa}
#desk dialog label{display:grid;grid-template-columns:128px 1fr;align-items:center}
#desk .err{color:#a3301e;background:#fff4ee;padding:7px}
@media(max-width:1200px){#desk{font-size:13px;grid-template-columns:175px minmax(0,1fr) 276px}#desk button,#desk select{padding:4px 6px}#desk.left{grid-template-columns:0 1fr 276px}#desk.right{grid-template-columns:175px 1fr 0}}
`
document.head.append(style)
let homes=[],raw,view,who,route,code,tabV,mode,pose,prev,space=false,only=false,select='',ink=.65,light=false,draw=null,box=false,filter='',hide=new Set(),saved,deviceId,activeSim,axis,edition
const cur=()=>homes.find(h=>h.uid===who), list=()=>who?[cur()]:homes.filter(h=>!h.mirror)
const form=h=>({key:h.key,mirror:h.mirror,revision:h.revision_id})
const isM=h=>h.mirror&&view.mirror
const point=(p,h)=>[isM(h)?view.mirror.offset-p[0]:p[0],-p[1]]
const orig=(x,y,h)=>[isM(h)?view.mirror.offset-x:x,-y]
const pstr=(ps,h)=>ps.map(p=>point(p,h).join(',')).join(' ')
function sum(rows){
 const m=new Map()
 for(const x of rows){const k=x.spec+' · '+x.unit;m.set(k,(m.get(k)||0)+Number(x.m))}
 return [...m].map(([k,v])=>`<div>${E(k)}　<b>${mat161(v)}</b></div>`).join('')||'尚无已核材料'
}
async function recover(k){
 let x=recent.find(x=>x.key===k),d={key:k,source:x.source??x.ready}
 show(`<h1>资料与恢复</h1><article>${E(x.problem||x.name)}<p>原有项目和历史保留。只读、缺件或格式过旧时，请先备份原目录。重新选择同版资料可另建调查副本，不继承原审核。</p><button onclick="manageV()">备份与恢复</button> ${btn('打开目录',"openDir()")} ${btn('预览副本',"copy(false)")} ${btn('重新关联原始资料',"copy(true)")} <button onclick="create()">重新初始化</button><div id="copyInfo"></div></article>`)
 edition=d
}
async function copy(relink){
 let p=await api('inspect_copy',edition)
 $('copyInfo').innerHTML=`<p>${E(p.name)} · v${E(p.version)}　${E(p.inputs.join('、'))}</p>${E(p.note)}`+(relink?'<input id="relink" type="file" multiple>':'')+btn('从副本恢复为新调查','copyNow()')
}
async function copyNow(){
 let d={...edition,confirm:true}
 if($('relink')){
  let draft=await api('create',{name:'重关联',building:'待选',floor:'待选',layout:'待选'})
  d.draft=draft.key;key=draft.key;for(const f of $('relink').files)await send({key:d.draft},f)
 }
 await openP((await api('copy_project',d)).key)
}
let retained16
async function start(k,single=false){
 await readPrefs161();cameras.clear();space=false;box=false;prev=null;pageV=0;queryV='';orderV=-1
 multi.clear();placing14=pinned=choice=change=linkFrom=splitHere=reshaping=null;dragSelect=false
 let cards=(await api('list')).rows
 if(cards.some(x=>x.problem&&x.source))alert('有住户无法读取。本次仅显示可核对的住户，不代表整层。可从首页另建样例副本。')
 let pool=cards.filter(x=>x.ready&&(!single||k===x.key))
 if(!pool.length)throw Error('请先导入或恢复审核项目')
 let plan
 try{plan=await api('open_floor',{keys:pool.map(x=>x.key),retain:raw?retained16:null})}
 catch(e){
  waiting('')
  if(single||pool.length<2||/取消|停止/.test(e.message))throw e
  show('<article><h2>整层核对未完成</h2><p>'+E(e.message)+'</p><p>可单独打开其他住户，暂不发布整层合计。</p>'+
   pool.map(x=>'<button onclick="desk.start(\''+E(x.key)+'\',true)">单独打开 '+E(x.name)+'</button>').join(' ')+
   '<button onclick="location.reload()">返回项目</button></article>');return
 }
 homes=plan.homes;raw=plan.drawing||raw;retained16=plan.graphic
 homes.sort((a,b)=>Number(a.mirror)-Number(b.mirror)||String(b.scope.layout).localeCompare(String(a.scope.layout),undefined,{numeric:true}));who=k?homes.find(h=>h.key===k&&!h.mirror)?.uid||'':''
 view=raw.views.find(v=>v.sheet===homes[0].scope.sheet)
 route=code=filter=select=deviceId='';pose=saved=draw=null;mode=1;only=false;tabV='概览';hide.clear()
 show(`<div id="desk"><header id="top"></header><div class=vbar id=vbar></div><aside id="side"></aside><div class="plot"><div class="tools" id="tools"></div><div style="min-height:0"><svg id="cad"></svg><div id=hover14></div></div><div id="legend" class="legend"></div></div><aside id="info"></aside><div class=summarybar id=totals13></div><div id=ledger></div><footer id="foot"></footer><dialog id="edit"></dialog></div>`)
 document.body.classList.add('wide');$('desk').classList.toggle('right',!k);bind();start161();paint(true);if(pool.length===1)tip('仅此住户可用，整层合计未生成')
 await resumePreview()
}
function homepick(i){
 if(!guarded())return
 queue161=[];select161=null;focus161=null
 multi.clear();linkFrom=splitHere=reshaping=null
 $('desk').classList.toggle('right',i<0)
 if(draw?.length&&!confirm('放弃未保存的补画并切换住户？'))return
 if(!who)saved=pose
 select=queryV='';who=homes[i]?.uid||'';route=code=deviceId=filter='';tabV='概览';only=false;draw=null
 pose=who?null:saved;paint(!pose)
}
const cameras=new Map()
function sheet(i){
 if(draw&&pinned)return tip("补画中请先保存草稿再切图")
 splitHere=null;multi.clear();linkFrom=null
 cameras.set(who+view.sheet,pose)
 if(draw?.length&&!confirm('放弃未保存的补画并切换图纸？'))return
 reshaping=pendingPoint=null
 view=raw.views[i];hide.clear();draw=null;pose=cameras.get(who+view.sheet);paint(!pose)
}
function setcode(i,k){
 if(!guarded())return
 queue161=[];select161=null;focus161=null
 multi.clear();linkFrom=splitHere=reshaping=null
 $('desk').classList.remove('right')
 const h=homes[i],c=h.circuits[k];only=true;if(!who)saved=pose
 if(draw?.length&&!confirm('放弃未保存的补画并切换回路？'))return
 who=h.uid;code=c.code;route=deviceId=filter='';tabV='回路';only=true;draw=null;queryV=''
 view=raw.views.find(v=>v.sheet===h.scope.sheet);paint(true);$('side').scrollTop=0
}
function pick(i,j,focus=false){
 const h=homes[i],r=h.routes[j]
 if(linkFrom)return join(linkFrom[0],linkFrom[1],r,linkFrom[2])
 if(draw&&(h!==cur()||view.sheet!==r.sheet))return tip('请先保存或取消补线')
 $('desk').classList.remove('right')
 if(!multi.has(r.id))multi.clear()
 if((who&&h.uid!==who)||h.mirror)who=h.uid
 if(!r.circuit)only=false
 if(queryV&&!r.name.includes(queryV)&&!r.id.includes(queryV))queryV=''
 mem161('last',r.id);route=r.id;code=r.circuit;deviceId='';tabV='线路'
 if(view.sheet!==r.sheet){view=raw.views.find(v=>v.sheet===r.sheet);focus=true}
 if(focus)fit(r.segments.flatMap(x=>x.local.map(p=>point(p,h))),520)
 paint()
}
const owner=()=>homes.find(h=>h.routes.some(r=>r.id===route))||cur()
const selected=()=>owner()?.routes.find(r=>r.id===route)
function top(){
 $('totals13').innerHTML=currentAmount()+summaryBar()
 const s=homes[0].scope
 $('top').innerHTML=`<button class="chip" onclick="if(desk.leave()) home()">‹ 项目</button><b>云颂　住宅强电核量台</b> ${E(s.building)} · ${E(s.floor)}层
 <span class=push>✓ 本机记录　V1.6A.1</span>${btn(pro161?'专业 ▸ 新手':'新手 ▸ 专业','toggle161()','chip')}${btn('经验','learn()','chip')+btn('独立对量','compare16()','chip')+btn('回路追踪','trace15()','chip')+btn('设置','precision161()','chip')+btn('新手指引','floorHelp()','chip')+btn('历史',`tab('版本')`,'chip')+btn('分户对量','page(5)','chip')+btn('一键查漏','issue161()','chip')+btn('导出计算书','scope161()','pri')}`
 $('vbar').innerHTML=btn('整层','homepick(-1)',!who?'on':'')+[...homes.keys()].sort((i,j)=>homes[i].mirror-homes[j].mirror).map(i=>btn((homes[i].mirror?'M ':'')+homes[i].scope.layout,'homepick('+i+')',who===homes[i].uid?'on':'')).join('')+
 `<select id="plans" onchange="desk.sheet(+this.value)">${optsV(raw.views.map((v,i)=>[i,v.sheet+' '+v.title]),raw.views.indexOf(view))}</select>`+
 ['CAD原图','叠加核量','仅看算量'].map((x,i)=>btn(x,'mode('+i+')',mode===i?'on':'')).join('')+'<span class=push></span>'+
 (owner()?btn('↶ 撤销','revert('+homes.indexOf(owner())+',false)')+btn('↷ 重做','revert('+homes.indexOf(owner())+',true)'):'')+btn('补画线路','sketch()',draw?'on':'pri')
 $('tools').innerHTML=btn('◧',"fold('left')")+btn('上一视图','prev()')+btn('深 / 浅','invert()')+`<input aria-label="底图浓度" type=range min=0 max=1 step=.05 value="${ink}" oninput="desk.ink(this.value)">`+btn('图层','layers()')+'<span class=push></span>'+btn('适应 F','fit()')+btn('框放','box()',box?'on':'')+btn('房间 / 框选','zone161()')+btn('◨',"fold('right')")+btn('专注看图','focus()')
 $('legend').innerHTML=draw?btn('吸附','snapV()',snapV?'on':'')+btn('正交','orthoV()',orthoV?'on':'')+btn('保存草稿','draftV()')+btn('退一点','pop()')+btn('取消绘制','cancelDraw()')+btn('完成 · 预览','finish()','pri')+' 单击放点 · 捕捉端点，折线 '+draw.length+' 点':
 '<b style="color:#ff8580">! 漏收</b><span style="color:#ffb458">┄ 待核</span><span style="color:#f5dd52">━ 部分计量</span><span style="color:#5de4ad">━ 已计水平</span>灰 排除/参照　青色 选中　空格 原图'
 if(reshaping)$('legend').innerHTML+=`<select id=ptIndex>${optsV(draw.map((_,i)=>[i,'折点 '+(i+1)]),0)}</select>`+['移动','后插','删除'].map((t,i)=>btn(t,"adjustPoint('"+['move','add','delete'][i]+"')")).join('')
 if(multi.size||linkFrom||dragSelect)$('legend').innerHTML=(linkFrom?'点选下一条线路':dragSelect?'拖框选择':'已选 '+multi.size+' 条 '+btn('合并','mergePick()')+btn('改选中水平材料',"amount('marked')"))+btn('取消选择','cancelPick()')
 $('foot').innerHTML=btn('计算书','page(0)')+btn('上处','cycle161(-1)')+btn('下处','cycle161(1)')+btn('上次位置','history161()')+(selected()?btn('暂缓并下一条','hold161()'):'')+btn('选区','room161()')+btn('比较草稿',"tab('推演')")+btn('核对意见',"tab('问题')")+'<span class=push>仅条件分量 · 供电关系及预留另核</span>'
}
function side(){
 $('side').innerHTML=`<b>楼层与回路</b><p class=sub>只汇原画 · 均为分量，完整回路待核</p>`+list().map(h=>`<h3>${E(h.instance)}　${E(h.scope.panel)}</h3>`+h.circuits.map((c,k)=>circuitButton(h,c,k)).join('')).join('')+
 btn(only?'显示全部回路':'只看本回路','isolate()','pick')+btn('整路改水平材料',"amount('batch')",'pick')+btn('查看系统图','system()','pick')+btn('返回动力平面','power()','pick')+
 '<h3>沿回路核量</h3>'+btn('上一条','step(-1)')+btn('下一条','step(1)')+btn('下一分支','branch(false)')+btn('分支点','branch(true)')+btn('返回配电箱','locateBox()','pick')+btn('只看待核','pending()','pick')+'<p class=sub>已证线路逐一停靠。方向缺证按索引浏览，不推断电气连接。</p>'+btn('全部原图范围','all()','pick')+btn('楼栋对比','board14()','pick')+(cur()?btn('镜像差异','mirrorCompare()','pick'):'')+(cur()?meter(cur()):'')
}
function fit(pts,border=680){
 if(!pts.length)return
 let xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);prev=pose
 pose=[Math.min(...xs)-border,Math.min(...ys)-border,Math.max(...xs)-Math.min(...xs)+2*border,Math.max(...ys)-Math.min(...ys)+2*border]
}
function adapt(){
 if(view.kind==='平面'){
 let hs=who?[cur()]:homes
 fit(hs.flatMap(h=>raw.plans[h.scope.layout].map(p=>point(p,h))),900)
 }else all()
}
function all(){
 const [x,y,w,h]=view.bounds,[a,b]=view.origin
 fit([[x-a,b-y],[w-a,b-h]]);apply()
}
function apply(){if(pose)$('cad').setAttribute('viewBox',pose.join(' '))}
function paint(reset=false){
 if(reset||!pose)adapt()
 if($('hover14'))$('hover14').textContent=''
 top();side();info();render();ledgerV()
}
function render(){
 const svg=$('cad'),origView=space||mode===0
 svg.style.background=light?'#eff5f5':'#0d1722'
 let out=mode!==2||space?layerBase():''
 let halo='',lines='',labels='',hits=''
 for(const h of who?[cur()]:homes){
 if(h.mirror&&!view.mirror)continue
 const i=homes.indexOf(h)
 if(!who&&view.kind==='平面'){
 const pts=raw.plans[h.scope.layout],x=point(pts[0],h)[0]
 out+=`<polygon points="${pstr(pts,h)}" fill="transparent" data-pick="homepick:${i}"/>`
 if(!origView)labels+=`<text fill="${light?'#0b6060':'#b2eeef'}" x="${x}" y="${-Math.max(...pts.map(p=>p[1]))-170}" font-size="320" text-anchor="${h.mirror?'end':'start'}" data-pick="homepick:${i}">${h.mirror?'M · ':''}${E(h.instance)}</text>`
 }
 const ids=new Set()
 for(const [j,r] of h.routes.entries()){
 if(r.sheet!==view.sheet)continue
 const active=r.id===route||lit15(h,r)||multi.has(r.id)||r===pinned?.[1],match=code&&h===owner()&&code===r.circuit
 if(!active&&!origView&&(!showPending&&r.state==='待核'||only&&!match||filter==='漏收'&&tabV!=='问题'&&!r.missing||filter==='待核'&&!needsCheck(h,r)))continue
 let color=({'人工计入':'#41dfdb','漏收':'#ff544e','待核':'#ff953a','人工排除':'#8c98a7','部分计量':'#f8d347','已计水平':light?'#007854':'#28dfa1'})[r.state]
 for(const seg of r.segments){
 const l=view.lines.find(l=>l.id===seg.id)
 if(!l&&!r.drawn||l&&(l.pen?.off||hide.has(l.layer))||origView&&r.drawn)continue
 if(l)ids.add(l.id)
 const pts=pstr(seg.local,h),w=(active?4:match?3:2)*lineFactor
 const stroke=(c,k,more='')=>`<polyline vector-effect="non-scaling-stroke" fill="none" points="${pts}" stroke="${c}" stroke-width="${k}" stroke-linecap="butt" ${more}/>`
 if(!origView){
 if(active||match)halo+=stroke(active?'#50e3d044':'#3bb6bc35',active?11:7)
 lines+=stroke(active?'#50e3d0':color,w,r.state==='待核'?'stroke-dasharray="6 3"':'')
 }
 hits+=stroke('transparent',10,`data-pick="pick:${i}:${j}"`)
 }
 if(!origView&&r.missing&&r.state!=='人工排除'&&r.segments.some(s=>view.lines.some(l=>l.id===s.id&&!hide.has(l.layer)&&!l.pen?.off))){
 const [x,y]=point(r.segments[0].local[0],h)
 labels+=`<g transform="translate(${x} ${y})" data-pick="pick:${i}:${j}"><circle r="150" fill="#de3434"/><text y="94" text-anchor="middle" fill="white" font-weight="bold" font-size="270">!</text></g>`
 }
 }
 if(!origView){
 for(const sim of h.simulation)if(sim.points&&sim.sheet===view.sheet)lines+=`<polyline points="${pstr(sim.points,h)}" fill="none" stroke="#d378ff" stroke-width="40"/>`
 for(const [j,d] of h.equipment.entries()){
 for(const [s,id,p] of parts(d)){
 if(s!==view.sheet||!p||view.devices.some(t=>t.id===id&&hide.has(t.layer)))continue
 const [x,y]=point(p,h)
 const q=d.budget_placement
 if(q?.sheet===s){
 const [u,v]=point(q.to_local_mm,h)
 labels+=`<path d="M${x} ${y}L${u} ${v}" stroke="#d495ff" stroke-dasharray="40 20" stroke-width="12"/><path d="M${u} ${v-70}l70 70 -70 70 -70 -70Z" fill="#de95ff" data-pick="device:${i}:${j}"/>`
 }
 labels+=`<circle data-pick="device:${i}:${j}" cx="${x}" cy="${y}" r="${(d.uid===deviceId?135:65)*deviceFactor}" fill="${d.conditional?'#25d59d':d.excluded?'#81919d':'#ef9b3c'}" stroke="${d.uid===deviceId?'#248aff':'#061a23'}" stroke-width="20"/>`
 }}
 }
 }
 if(!origView&&draw)labels+=`<polyline fill="none" stroke="#e49dff" stroke-width="32" points="${pstr(draw,cur())}"/>`+draw.map(p=>{let[x,y]=point(p,cur());return `<circle cx="${x}" cy="${y}" r="60" fill="#e49dff"/>`}).join('')
 if(!cur()?.mirror){
 for(const [k,l] of view.lines.entries()){
  if(l.pen?.off||hide.has(l.layer)||homes.some(h=>h.routes.some(r=>r.segments.some(s=>s.id===l.id))))continue
  const pts=l.local.map(q=>q[0]+','+(-q[1])).join(' ')
  hits+='<polyline data-pick="reference:'+k+'" fill="none" stroke="transparent" points="'+pts+'" vector-effect="non-scaling-stroke" stroke-width="9"/>'
  if(!origView&&!only)lines+='<polyline fill="none" stroke="#9caabb" points="'+pts+'" vector-effect="non-scaling-stroke" stroke-width="2"/>'
 }}
 const prior=svg.firstChild
 if(prior?.baseLayer&&out&&prior.source===out){
  while(svg.lastChild!==prior)svg.lastChild.remove()
 }else{
  svg.innerHTML='<g>'+out+'</g>'
  svg.firstChild.baseLayer=true;svg.firstChild.source=out
 }
 svg.firstChild.style.filter=origView||lum===1?'':'brightness('+lum+')'
 svg.insertAdjacentHTML('beforeend',halo+lines+labels+hits+(origView?'':planRows(owner())+markers141()))
 apply()
}
function bind(){
 const svg=$('cad')
 bindMove141(svg)
 let drag
 function at(e){let q=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());return [q.x,q.y]}
 svg.onwheel=e=>{e.preventDefault();const [x,y]=at(e),k=e.deltaY<0?.81:1/.81
 if(pose[2]*k<50||pose[2]*k>200000)return
 prev=pose;pose=[x-(x-pose[0])*k,y-(y-pose[1])*k,pose[2]*k,pose[3]*k];apply()}
 svg.oncontextmenu=e=>e.preventDefault()
 svg.onpointerdown=e=>{svg.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,pose,e.target.closest('[data-pick]')?.dataset.pick,at(e)]}
 svg.onpointerleave=()=>{$("hover14").textContent=""}
 svg.onpointermove=e=>{if(drag&&dragSelect&&select161)return boxMove161(drag[4],at(e),false);if(!drag)inspectHover(e);if(!drag||box||dragSelect)return;const [x,y,p]=drag,a=svg.getScreenCTM().a;pose=[p[0]-(e.clientX-x)/a,p[1]-(e.clientY-y)/a,...p.slice(2)];apply()}
 svg.onpointerup=e=>{
 if(!drag)return
 const [x,y,p,k,a]=drag;drag=null
 if(Math.hypot(e.clientX-x,e.clientY-y)>4){
 if(dragSelect&&select161)return boxMove161(a,at(e),true)
 if(dragSelect){
 const b=at(e),inside=([x,y])=>(x-a[0])*(x-b[0])<=0&&(y-a[1])*(y-b[1])<=0
 const found=[]
 for(const h of list())for(const r of h.routes)if(r.sheet===view.sheet&&(!only||code===r.circuit)&&r.segments.some(s=>{
 const l=view.lines.find(x=>x.id===s.id)
 return (!l||!l.pen?.off&&!hide.has(l.layer))&&s.local.some(p=>inside(point(p,h)))
 }))found.push([h,r])
 dragSelect=false
 if(!found.length||new Set(found.map(x=>x[0])).size>1)return tip('仅框选一个住户的线路')
 multi=new Set(found.map(x=>x[1].id));desk.findId(found[0][1].id);return
 }
 if(box){fit([a,at(e)],5);box=false;top();apply()}else prev=p
 return}
 if(placing14){
 const {h,d,p,sheet}=placing14;placing14=null
 if(!homes.includes(h)||view.sheet!==sheet||d.uid!==deviceId||e.button!==0)return tip('试摆已取消')
 const q=orig(...at(e),h)
 return promptEdit('试摆设备 · 原图不动',E(d.name)+'<p>紫色菱形仅供比较，不会延长接线或改变计件。户内坐标 mm</p>'+E(p.map(Math.round).join(', ')+' → '+q.map(Math.round).join(', ')),
 ()=>stage(h,{op:'device',id:d.uid,name:d.name,reason:val('why'),placement:{sheet,from_local_mm:p,to_local_mm:q}}))
 }
 if(splitHere)return cutAt(at(e))
 if(draw){let [X,Y]=snapPoint(e,at(e))
 if(pendingPoint){
 let q=pendingPoint;pendingPoint=null
 draw.splice(q.k+(q.action==='add'?1:0),q.action==='add'?0:1,orig(X,Y,cur()))
 paint();return}
 if(orthoV&&draw.length){const [u,v]=point(draw.at(-1),cur());if(Math.abs(X-u)<Math.abs(Y-v))X=u;else Y=v}
 draw.push(snapV&&!e.altKey&&!orthoV?snapDevice141(cur(),orig(X,Y,cur())):orig(X,Y,cur()));render();top();return}
 if(e.ctrlKey&&k?.startsWith('pick:')){
 const [,i,j]=k.split(':'),r=homes[i].routes[j]
 if(selected()&&owner()!==homes[i])return tip('不能跨户选择')
 if(selected())multi.add(route)
 if(multi.has(r.id)&&route!==r.id)multi.delete(r.id);else multi.add(r.id)
 paint();return}
 hitV(e,k)
 }
 svg.onpointercancel=()=>drag=null
}
function restoreOverlay(){
 if(space){space=false;if($('desk'))render()}
}
window.addEventListener('blur',restoreOverlay)
for(const kind of ['keydown','keyup'])document.addEventListener(kind,e=>{
 if(kind==='keyup'&&e.code==='Space'){restoreOverlay();return}
 if(!$('desk')||!$('busy').hidden||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))return
 if(kind==='keydown'&&draw&&!$('edit').open&&e.code==='Enter'){e.preventDefault();desk.finish()}
 if(e.code==='Space'){e.preventDefault();if(!e.repeat){space=kind==='keydown';render()}}
 if(kind==='keydown'&&e.code==='KeyF')desk.fit()
 if(kind==='keydown'&&e.code==='Escape'&&!$('edit').open){placing14=linkFrom=splitHere=null;multi.clear();dragSelect=false;select161=null;$('brush161')?.remove();if(draw)desk.cancelDraw();else{route=code=filter='';only=false;box=false;paint()}}
})
window.addEventListener('blur',()=>{if(space&&$('desk')){space=false;render()}})
function lineBtn(r){
 if(!r)return "历史对象已调整"
 const h=homes.find(h=>h.routes.includes(r))
 return btn(alias161(h,r)+' · '+r.state,'pick('+homes.indexOf(h)+','+h.routes.indexOf(r)+',true)','pick '+(r.id===route?'on':''))
}
function queue(){
 return list().flatMap(h=>h.routes.filter(r=>filter==='漏收'?r.missing&&r.state!=='人工排除':filter==='待核'?needsCheck(h,r):filter==='本路待核'?h===owner()&&r.circuit===code&&needsCheck(h,r):filter==='未计'?needsCheck(h,r)&&!h.materials.some(m=>m.route===r.id):code?h===owner()&&r.circuit===code:r.sheet===view.sheet))
}
function step(offset){
 $('side').scrollTop=0
 if(draw)return tip("请先结束绘制")
 let arr=queue();if(!arr.length)return alert('当前没有对应的核量线路')
 let i=arr.indexOf(selected()),r=arr[(i<0?(offset<0?arr.length-1:0):(i+arr.length+offset)%arr.length)]
 const h=homes.find(h=>h.routes.includes(r));pick(homes.indexOf(h),h.routes.indexOf(r),true)
}
function detail(h,r){
 const a=h.materials.filter(x=>x.route===r.id)
 let lines=r.segments.map(x=>`<div class=pair>图线 ${E(x.edge)}　${n(x.m)} m　${E(edgeLabel(h,r,x.edge))}</div>`).join('')
 let gaps=r.gaps.map(x=>{
 let pair=r.segments.filter(y=>[x.a,x.b].includes(y.edge))
 return `<div class=pair>避让 ${E(x.a)} / ${E(x.b)}　+${n(x.m)} m<br>两段含留白 ${n(pair.reduce((v,y)=>v+Number(y.m),Number(x.m)))} m · 横穿 ${E(x.cross)} 独立</div>`}).join('')
 return `<span class=mark>${E(r.state)} · ${E(h.instance)}</span><h3>${E(alias161(h,r))}</h3><details><summary>精确长度及原名</summary>${E(r.m??"待核")} m · ${E(r.name)}</details>${guidance161(h,r)?btn("预览推荐 "+r.offer.circuit+" · 材料差额","quick161(true)","pri"):""}
 <div class=metric><small>连续图示水平 · 含确认避让</small><div class=amount>${r.m==null?'待核':n(r.m)} <i>m</i></div><small>${r.segments.length} 个实画段　·　${r.gaps.length} 处留白</small></div>
 <h3>材料明细　<small>本线已计</small></h3><div class=amounts>${sum(a)}</div>${E(r.sheet)}　${E(r.method)} · ${E(r.circuit||'归属待核')}
 <div>${deferred14(r)?'<b>暂缓核对 · 已有量保留，请在核对意见中重新打开</b><br>':''}${E(r.remark)}</div>${r.missing&&r.offer?`<div class=vnote>原分户漏收 · ${r.edges.length} 段。审核依据 ${E(r.offer.authority)}。建议核对 ${E(r.offer.circuit)}，水平 ${n(r.m)} m。端部及预留另核。</div>`:''}${r.missing&&r.offer?btn('指定回路 · 确认计入','approve()','pri'):''}
 ${equipmentOn(h,[r])}${riseView(h,r)}${lineActions(r)}${topoButtons(r)}${btn('备注改名','editRoute()')}${btn('定位原图','zoomLine()')+btn('复制编号','copyId()')}
 ${suggestions14(h,r)}
 ${gaps}${lines}
 <details open><summary>计算式 · 逐芯及端部</summary>${[...new Set(a.map(x=>x.event))].map(id=>{
 let part=a.filter(x=>x.event===id),e=h.events.find(x=>x.id===id),m=part[0],w=part.filter(x=>x.core)
 return `<div class=pair>${E([m.kind,m.edge,m.device,m.rule].filter(Boolean).join(' · '))}<br>${part.length>w.length?E(m.spec)+' '+n(m.m)+' × '+(part.length-w.length)+' = '+n(Number(m.m)*(part.length-w.length))+' 管米':''}${w.length?'　'+E(w[0].spec)+' '+n(w[0].m)+' × '+w.length+' = '+n(w.reduce((t,x)=>t+Number(x.m),0)):''}${e.design?.start_m!=null?' 起止 '+E(e.design.start_m)+' / '+E(e.design.stop_m):''}</div>`}).join('')}
 未列竖向、高差和预留均须另核。</details>
 <details><summary>来源编号及设备</summary>${E(r.id)}<br>${E(r.contacts.join('、'))}<br>${E(r.original)}</details>

 ${code?'<h3>空开已计分量 · 非全路</h3>'+sum(h.materials.filter(x=>x.circuit===code))+h.routes.filter(x=>x.circuit===code).map(lineBtn).join(''):''}`
}
function info(){
 let h=owner(),r=selected(),pool=list(),rs=queue()
 let result=`<h2>${E(tabV==='推演'?'比较草稿':tabV)} · ${E(who?cur().instance:'原画 '+pool.length+' 户 · 非全层')}</h2>`
 const applicable=t=>t.materials.filter(x=>!only||t===owner()&&x.circuit===code)
 const materials=pool.flatMap(applicable)
 if(only)result+='<p class=mark>材料只显示 '+E(owner()?.instance)+' · '+E(code)+'，设备和导出仍为整户</p>'
 if(tabV==='概览')result+=`<p class=sub>仅原画隔离分量。镜像按图纸变换显示，不代表独立安装。未出量不等于零。</p><div class=amounts>`+sum(materials)+'</div><h3>开始核量</h3>'+pool.flatMap(h=>h.routes.filter(r=>r.offer||r.gaps.length&&r.circuit).map(r=>btn((r.offer?'洗衣机 · ':'避让 · ')+r.name,"findId('"+r.id+"')",'pick'))).join('')+pool.map(h=>`<div class=pair><b>${E(h.instance)} · ${h.count} 件</b><br>完整回路 ${h.power?.circuits.filter(x=>x.complete).length||0} / ${h.circuits.length} · 设备观察 ${h.equipment.length}<br>${sum(applicable(h))}${btn('核对设备暂缓及历史版本',"legacy("+homes.indexOf(h)+")",'pick')}</div>`).join('')+btn('查找未计分量','pending()','pick')
 if(tabV==='线路')result+=r?detail(h,r):`<input placeholder="名称 / 图元 / 稳定编号" oninput="desk.search(this.value)"><div id="results">${rs.map(lineBtn).join('')}</div>`
 if(tabV==='回路')result+=(h&&code?[h]:pool).map(t=>t.circuits.filter(c=>!code||c.code===code).map(c=>`<h3>${E(t.instance+' '+c.code+' '+c.purpose)}</h3>
 ${E([c.breaker,c.pipe,c.wire,c.method,c.sheet].join(' · '))}<br>${sum(t.materials.filter(x=>x.circuit===c.code))}<p class=sub>${E(c.status)} · 全部端口及服务范围待核</p>${circuitReview(t,c)}`).join('')).join('')
 if(tabV==='问题'){
 let lost=pool.flatMap(h=>h.routes.filter(r=>r.missing&&r.state!=='人工排除'))
 result+=btn('重新扫描','audit()')+btn('只看漏算','lost()')+btn('只看待核','pending()')+btn('尚无已计材料',"issueScope('未计')")+(code?btn('本回路待核',"issueScope('本路待核')"):'')+btn('上处','step(-1)')+btn('下处','step(1)')+
 `<p>动力支路 · 漏收 ${lost.length} 组 / ${lost.flatMap(r=>r.edges).length} 段（原分户缺 ${lost.flatMap(r=>r.unmapped).length} 段）　${n(lost.reduce((x,r)=>x+Number(r.m),0))} m</p>`+
 (filter&&filter!=='漏收'?rs:lost).map(lineBtn).join('')+
 `<details><summary>全图反查 · ${view.lines.length} 条原线</summary>`+view.lines.map(l=>{
 let t=homes.filter(h=>!h.mirror).flatMap(h=>h.routes).find(r=>r.segments.some(s=>s.id===l.id))
 return t?btn(l.edge+' · '+t.state,"findId('"+t.id+"')",'pick'):`<p>${E(l.edge)} · 户界 / 待分拣</p>`}).join('')+
 '</details><details><summary>采集限制 · '+raw.issues.length+'</summary>'+raw.issues.map(x=>E(x)+'<br>').join('')+'</details>'+pool.flatMap(t=>t.issues.map(x=>`<div class=pair>${E([t.instance,x.location,x.code,x.object,x.status,x.reason||x.detail||x.issue].filter(Boolean).join(' · '))}</div>`)).join('')
 }
 if(tabV==='问题')result+=moreChecks(pool,filter?new Set(rs):null)
 if(tabV==='材料'){
 const rows=materials.filter(x=>(!select||x.spec===select)&&(!only||x.circuit===code))
 result+=`<select onchange="desk.spec(this.value)">${optsV(['',...new Set(materials.map(x=>x.spec))].map(v=>[v,v||'全部规格']),select)}</select>`+sum(rows)+rows.map(x=>x.route?btn([x.circuit,x.edge,x.kind,x.core,x.spec,n(x.m)].filter(Boolean).join(' '),"findId('"+x.route+"')",'pick'):`<p>${E(x.rule+' '+x.edge)} ${n(x.m)}</p>`).join('')
 }
 if(tabV==='设备'){
 result+=deviceTools141(pool)+mountPage141(pool)
 result+=pool.map(t=>t.equipment.map((d,j)=>{
 let label=d.name+' · '+(d.conditional?'已计件':d.excluded?'排除':'待核')
 return (deviceId&&deviceId!==d.uid)?'':btn(label,'device('+homes.indexOf(t)+','+j+')','pick')+(!deviceId?'':E([d.raw,d.legend,...d.mount,d.decision,d.note,d.trial_height].join(' '))+mountTools141(t,d)+btn('修改设备对照','changeDevice()')+btn(d.budget_placement?'重新试摆 · 不改量':'试摆位置 · 不改量','place14()')+btn('全部设备','tab("设备")'.replaceAll('"',"'"))+t.routes.filter(r=>r.contacts.some(id=>parts(d).some(([s,a])=>s===r.sheet&&a===id))).map(lineBtn).join(''))
 }).join('')).join('')
 }
 if(tabV==='推演')result+='<p>草稿和规格比较不汇入已核分量</p>'+pool.map(t=>t.simulation.map((p,i)=>p.op==='draft'?`<div class=pair>${E(t.instance)} · 待填材料和回路 · ${p.points.length}点 ${btn('继续绘制','resumeV('+homes.indexOf(t)+','+i+')')}${btn('删除','del('+homes.indexOf(t)+','+i+')')}</div>`:`<div class=pair>${E(t.instance+' '+p.code+' '+p.method+' '+p.reason)}<br>${E(p.pipe)} ${n(p.m)} 管米<br>${E(p.wire)} × ${p.cores}　${n(p.wire_m)} 单线米<br>${btn('重新编辑','changeSim('+homes.indexOf(t)+','+i+')')}${btn('删除','del('+homes.indexOf(t)+','+i+')')}</div>`).join('')).join('')
 if(tabV==='版本')result+=pool.map(t=>btn('返回本户初版','jump('+homes.indexOf(t)+',0)')+`<h3>${E(t.instance)}</h3>`+btn('撤销','revert('+homes.indexOf(t)+",false)")+btn('恢复','revert('+homes.indexOf(t)+",true)")+
 t.log.slice().reverse().map(x=>`<div class=pair>${tm(x.time)}　${E(x.edit.reason||label14(x.edit))}</div>`).join('')).join('')
 $('info').innerHTML=result
 $('info').scrollTop=0
}
function modal(html){if(!guarded())return;panel(html,'核量工具')}
function field(title,id,value){return `<label>${title}<input id="${id}" value="${E(value)}"></label>`}
function val(id){return $(id).value.trim()}
function pickCode(h,c){return `<label>${E(h.scope.panel)} 空开<select id="breaker">${optsV([['','请选择'],...h.circuits.map(c=>[c.code,c.code+' '+c.purpose])],c)}</select></label>`}
let choice,change
function promptEdit(title,html,fn){
 if(!guarded())return
 pinned=[owner(),selected()]
 choice=fn;change=null;goNext=false
 panel(html,title,field('操作理由','why','本户核量'),btn('预览影响','preview()','pri'))
}
async function stage(h,edit,compare=false){
 if(!$('edit').open&&!guarded())return
 let req={...form(h),edit},d=await api('preview_change',req)
 change=[h,{...req,proof:d.proof}]
 let sim=a=>a.map(p=>p.op==='draft'?'草稿 · 未计量':E(p.pipe+' '+n(p.m)+' m / '+p.wire+' '+n(p.wire_m)+' 单线米')).join('<br>')||'无'
 pinned=[h,h.routes.find(t=>t.id===edit.id)]
 choice=null
 panel(`<h2>${E(h.instance)} · 确认变更</h2>
 ${edit.op==='batch_mount'?'<p>本户设备 '+h.equipment.filter(x=>edit.ids.includes(x.uid)).map(x=>E(x.id+' '+x.category)).join('、')+' → '+E(edit.height)+' m</p>':''}
 ${edit.op==='device_move'?moveSummary141(h,edit):''}
 ${edit.op==='note'&&edit.status==='暂缓'?'暂停调整，保留已计量。拆回后各成员继承。':edit.status==='重新打开'?'解除本线及合并成员的暂缓。已有工程量不变。':''}
 ${verticalImpact141(h,edit)}
 ${edit.clear_height!=null?'清除对照高度 · 不修改端高':''} ${edit.op==='device'&&edit.placement?'试摆 · 不改量 '+E(edit.placement.to_local_mm.join(','))+' mm':''}
 ${edit.op==='split'?'<p>拆分段 '+E(edit.edge)+' · 从原段起点量取 '+n(edit.at*100)+'%</p>':''}
 <p>${E(edit.reason||label14(edit))} · ${E(edit.code||'')} ${E(edit.name||'')}</p>
 ${Object.keys(d.delta).map(k=>`<div class=pair>${E(k)}　${n(d.before[k]||0)} → ${n(d.after[k]||0)} <b>Δ ${n(d.delta[k])}</b></div>`).join('')}
 <p>图示件 ${d.count} → ${d.count}。其他支路不变，下游另核，未取得整回路资格。</p>
 <p>整层变化 · ${h.mirror?'镜像不并入整层，变化为零':Object.entries(d.delta).map(([k,x])=>E(k)+' '+n(x)).join(' / ')||'不改变'}</p><p>独立比较　${sim(d.previous)} → ${sim(d.simulation)}</p>`,compare?'仅比较，已保存数量不变':'待确认，未保存','',compare?'':btn('保存修改','commitEdit()','pri')+(pinned[1]?btn('保存并下一条','nextSave()'):''))
 if(compare)change=null
 else draft14(change[1])
}
let savingEdit=false
async function commitEdit(){
 if(!change||savingEdit)return
 const pending=change,[h,d]=pending,advance=goNext
 let next
 savingEdit=true
 try{
   next=await api('apply_change',{...d,known:raw.dxf})
 }catch(err){
   waiting('')
   alert('保存未确认，预览已保留。若提示已有新版，请重新打开核对。否则请再次点「保存修改」，不会重复入账。'+err.message)
   return
 }finally{savingEdit=false;goNext=false}
 draft14(null)
 if(change!==pending)return
 change=null
 dismiss();multi.clear();linkFrom=splitHere=pendingPoint=reshaping=null
 who=h.uid
 focus161=null
 delete next.drawing;homes[homes.indexOf(h)]=next
 if(['mount_rule','device_move','device'].includes(d.edit.op)&&!next.mirror)window.suggest16?.(next,d.edit.id,()=>learn())
 draw=null;filter='';only=false;tabV=d.edit.op==='apply'?'线路':['sketch','draft','delete','simulate'].includes(d.edit.op)?'推演':'版本'
 if(d.edit.id&&next.routes.some(r=>r.id===d.edit.id))route=d.edit.id
 if(!selected())route=next.routes.find(r=>r.parent_route===d.edit.id||r.members?.includes(d.edit.id))?.id||''
 if(route&&['apply','manual','restore_line','remove_quantity','height','batch_height','terminal','end_cancel','end_restore','independent_rise','resolve_rise','power_group','connect','disconnect','merge','unmerge','split','circuit','reshape'].includes(d.edit.op))tabV='线路'
 if(['device_move','mount_rule'].includes(d.edit.op)){tabV='设备';deviceId=d.edit.new_id||d.edit.id;route=''}
 code=selected()?.circuit||'';paint();tip(['sketch','draft','simulate'].includes(d.edit.op)?'已保存方案，未计入':'已保存到'+h.instance+' · 材料账和问题已更新');if(advance)cycle161(1)
}
function approve(){
 const h=owner(),r=selected(),p=r.offer
 promptEdit('指定空开 · 水平分量',`<p>${E(h.instance+' · '+p.authority)}</p>${pickCode(h,guidance161(h,r)?.circuit||'')}<p>${E(p.ports.join(' → '))} · ${E(p.edges.join(' → '))}</p><p>${E([p.pipe,p.wire,p.method,p.sheet].join(' · '))}</p>`,()=>stage(h,{op:'apply',id:r.id,code:val('breaker'),reason:val('why')}))
}
function editRoute(){
 let r=selected(),h=owner()
 promptEdit('局部核对 · 只改变核对状态',field('显示名称','nick',r.name)+pickCode(h,r.proposed||'')+
 `<label>核对意见<select id="statusV">${optsV(['备注','暂缓','确认避让','拆分核对','改接待核','确认排除','重新打开'].map(x=>[x,x]),'')}</select></label><p>人工意见不覆盖已核线路、拓扑或材料。</p>`+btn('比较区间与材料','simulation()'),()=>stage(h,{op:'note',name:val('nick'),status:val('statusV'),id:r.id,code:val('breaker'),reason:val('why')}))
}
function device(i,j){
 if(draw)return tip('请先完成或取消补画')
 $('desk').classList.remove('right')
 let h=homes[i],d=h.equipment[j]
 if(who&&who!==h.uid)who=h.uid
 if(h.mirror&&!who)who=h.uid
 deviceId=d.uid;route=code='';only=false;tabV='设备'
 let [s,_,p]=parts(d).find(x=>x[0]===view.sheet&&x[2])||parts(d)[0]
 if(h.device_edits?.[d.uid]){s=h.device_edits[d.uid].sheet;p=h.device_edits[d.uid].to_local_mm||p}
 const v=raw.views.find(v=>v.sheet===s);if(v&&p){view=v;fit([point(p,h)],850)}paint()
}
function changeDevice(){
 let h=homes.find(h=>h.equipment.some(x=>x.uid===deviceId)),d=h.equipment.find(x=>x.uid===deviceId)
 promptEdit('设备对照 · 不改原审核',field('显示名','devName',d.name)+field('对照高度 m（留空清除对照，不修改线路端高）','devHeight',d.trial_height??''),()=>stage(h,{op:'device',name:val('devName'),id:d.uid,height:val('devHeight')||null,...(!val('devHeight')&&d.trial_height!=null?{clear_height:d.trial_height}:{}),reason:val('why')}))
}
function scenario(h,r,p={}){
 const points=p.points||(!r&&draw)
 promptEdit(points?'手工支线 · 不进账':'比较材料替代 · 不进账',pickCode(h,p.code||r?.circuit)+
 (points?'按当前图坐标计算 '+points.length+' 点':`<label>计量段<select id="seg">${optsV(['',...r.edges].map(k=>[k,k||'连续线路']),p.edge)}</select></label>`+field('起点比例 0–1','startV',p.from??0)+field('终点比例 0–1','endV',p.to??1))+
 field('导管','pipeV',p.pipe||'')+field('导线 如 BV 4mm²','wireV',p.wire||'')+field('根数','coreV',p.cores||'')+field('敷设方式','methodV',p.method||'')+field('附加竖向 m','riseV',p.rise||0),()=>stage(h,{
 op:points?'sketch':'simulate',sheet:p.sheet||view.sheet,code:val('breaker'),id:p.id||r?.id||crypto.randomUUID(),...(points?{points}:{from:val('startV'),to:val('endV'),edge:val('seg')}),
 reason:val('why'),method:val('methodV'),pipe:val('pipeV'),wire:val('wireV'),cores:Number(val('coreV')),rise:val('riseV')}))
}
async function download(){
 if(!guarded()||draw)return tip('请先完成当前编辑')
 const a=await api('review_export',{homes:list().map(form),decimals:precision})
 edition=a
 modal(`<h2>计算书已生成</h2><p style="overflow-wrap:anywhere">${E(a.path)}</p>${btn('打开本次目录','exportDir()','pri')}`)
}
async function audit(){
 if(!guarded()||draw)return tip('请先完成当前编辑')
 $('desk').classList.remove('right')
 const sheet=homes[0].scope.sheet
 const refs=list().map(h=>({...form(h),sheet,visible:h.routes.filter(r=>r.sheet===sheet&&!r.drawn).flatMap(r=>r.segments.map(s=>s.id))}))
 const scan=await api('rescan',{homes:refs})
 const lost=scan.records.flatMap(t=>t.missed.flat())
 if(lost.length){alert('当前核量映射遗漏 '+lost.length+' 段。将重载原图与当前版本');return start()}
 route=code=deviceId='';filter='漏收';only=false;tabV='问题';pageV=3;orderV=-1;queryV='';hide.clear();view=raw.views.find(v=>v.sheet===sheet);paint(true)
 $('info').insertAdjacentHTML('afterbegin','<p class=sub>本次复核动力原图 '+view.lines.length+' 段 · 所选原型映射 '+scan.records.reduce((v,x)=>x.source+v,0)+' 段，户界参照单列。原图存在未解析对象。</p>')
}
function layers(){
 modal(`<h3>显示图层</h3><label>底图浓度<input type=range min=0 max=1 step=.05 value="${ink}" oninput="desk.ink(this.value)"></label>`+
 btn('深浅切换','invert()')+allLayers().map((l,i)=>`<label>${E(l)}<input type=checkbox ${hide.has(l)?'':'checked'} onchange="desk.layer(${i})"></label>`).join(''))
}
function gotoPlan(id){let i=raw.views.findIndex(v=>v.sheet===id);if(i>=0)sheet(i);else alert('该图未登记，请在左侧选择一个空开')}
function reference(k){
 const l=view.lines[k];fit(l.local.map(p=>[p[0],-p[1]]))
 code=route='';only=false;paint()
 $('info').innerHTML='<h2>户界或待分拣参照</h2>'+E(l.sheet+' · '+l.edge+' · '+l.layer)+'<p>原图 '+n(l.length)+' m。横穿保持独立，不自动接入或计量。</p>'
}
<!--BENCH-->
<!--STUDIO-->
<!--NIGHT-->
<!--MOVING-->
<!--VERTICAL-->
<!--TRACE15-->
<!--TOOLS161-->
function learn(){
 const h=homes.find(x=>x.equipment.some(d=>d.uid===deviceId))||cur()||homes[0]
 center16(h,{homes,uid:deviceId,stage,device})
}
return {...actions161,learn,compare16:()=>openReconcile16(homes),trace15,focus15,move141,move141Point,move141Reset,...verticalActions141,precision:x=>precision=x,place14,board14,boardResult,mirrorCompare,visibility,powerPreview,textScale,scale,resolveRise,terminal,unlink:i=>operate('disconnect',{target:selected().links[i].target}),leave:()=>idleSafe()||confirm("离开当前编辑？未保存的内容会丢失"),dismiss,locatePinned,height,assign,operate,take,mergePick,joinCandidate,splitPick,reshape,adjustPoint,branch,locateBox,
 dock:movePanel,mini:setPanelMini,pin:b=>{pinnedPanel=!pinnedPanel;b.textContent='固定 '+(pinnedPanel?'✓':'○')},
 pinSystem:()=>gotoPlan(pinned[0].circuits.find(c=>c.code===$('breaker')?.value)?.sheet||pinned[0].circuits[0]?.sheet),
 resetDock:()=>{prefs={};$('edit').style.width='362px';$('edit').style.height=Math.min(650,innerHeight-120)+'px';movePanel('right')},
 many:()=>{select161=null;dragSelect=true;multi.clear();tip('在图纸上拖框，选择端点在框内的线路')},
 cutMode:()=>{let [h,r]=pinned;locatePinned();dismiss();splitHere=[h,r];tip('沿当前线点选切点')},
 nextSave:()=>{goNext=true;commitEdit()},
 cancelPick:()=>{multi.clear();linkFrom=splitHere=null;dragSelect=false;paint()},
 floorHelp:()=>{if(guarded())desk.helpV()},reference,start,copyId:()=>navigator.clipboard.writeText(selected().id),helpV:()=>modal('<h2>五分钟核量</h2><p>顶部选住户，点左侧空开，再在线路计算书选行。滚轮缩放、拖动平移，按空格对原图。双击改线，右键看更多操作，重叠处先选线。</p><p>一键查漏 → 下处 → 指定回路。补画只在单户动力图，从两点开始，回车完成。手工量必须预览后保存。撤销、恢复及修改记录只作用于当前户。</p><p>整层仅合计两原户。原有材料中的独立短接单列；完整回路和施工审批须另核。镜像确认前不并入整层。</p>'),amount,decision,page,wholeV,clearV,
 sortV:i=>{directionV=orderV===i?-directionV:1;orderV=i;tableV()},
 queryV:v=>{queryV=v;expandV();tableV()},copyTable:()=>navigator.clipboard.writeText(rowsV.map(a=>a.join('\t')).join('\n')),
 fullV:()=>{$('ledger').classList.toggle('full');ledgerV()},
 collapseV:()=>{$('ledger').classList.remove('full');$('desk').style.setProperty('--ledger','0px')},
 jump:(i,j)=>guarded()&&!draw&&stage(homes[i],{op:'jump',target:j,reason:'返回核量记录第 '+j+' 版'}),
 scopeEdit:()=>{$('extras').hidden=!!$('edgeV').value},
 snapV:()=>{snapV=!snapV;top()},orthoV:()=>{orthoV=!orthoV;top()},
 draftV:()=>{if(!guarded())return;if(!draw?.length)return alert('请先落点');return stage(cur(),{op:'draft',sheet:view.sheet,id:crypto.randomUUID().replaceAll('-',''),reason:'待填材料和回路',points:draw})},
 resumeV:(i,j)=>{if(!guarded()||draw)return;const h=homes[i],p=h.simulation[j];homepick(i);desk.power();draw=p.points.map(q=>q.slice());paint()},copy,recover,copyNow,sheet,homepick,pick,setcode,device,changeDevice,editRoute,step,audit,download,approve,commitEdit,layers,
 openDir:()=>api('show_root',edition),exportDir:()=>api('locate_export',{destination:edition.destination}),preview:async()=>{try{await choice()}catch(e){waiting('');alert(e.message)}},
 fit:()=>paint(true),all,prev:()=>{if(prev){[pose,prev]=[prev,pose];apply()}},mode:i=>{mode=i;top();render()},
 zoomLine:()=>{fit(selected().segments.flatMap(s=>s.local.map(p=>point(p,owner()))),370);apply()},
 tab:t=>{$('desk').classList.remove('right');tabV=t;deviceId='';select='';if(t==='线路'){route='';paint()}else{top();info()}},focus:()=>{const wide=!$('desk').matches('.left.right');for(const k of ['left','right'])$('desk').classList.toggle(k,wide)},
 fold:k=>$('desk').classList.toggle(k),box:()=>{box=!box;top()},ink:v=>{ink=v;render()},invert:()=>{light=!light;render()},
 layer:i=>{const k=allLayers()[i];hide.has(k)?hide.delete(k):hide.add(k);render()},
 isolate:()=>{only=!only&&!!code;filter='';if(tabV==='线路'&&!route)tabV='回路';paint()},legacy:i=>openP(homes[i].key),
 system:jumpPlan,power:()=>gotoPlan(homes[0].scope.sheet),
 search:v=>{$('results').innerHTML=list().flatMap(h=>h.routes).filter(r=>[r.name,...r.edges,r.id].some(x=>x.includes(v))).map(lineBtn).join('')},
 findId:id=>{let h=homes.find(h=>h.routes.some(r=>r.id===id));pick(homes.indexOf(h),h.routes.findIndex(x=>x.id===id),true)},
 issueScope:k=>{filter=k;only=k==='本路待核';paint()},lost:()=>{filter='漏收';paint()},pending:()=>{only=false;filter='待核';tabV='问题';paint()},spec:x=>{select=x;info()},
 revert:immediate161,simulation:()=>scenario(owner(),selected()),
 changeSim:(i,k)=>{let h=homes[i],p=h.simulation[k];scenario(h,h.routes.find(r=>r.id===p.id),p)},
 del:(i,k)=>guarded()&&!draw&&stage(homes[i],{op:'delete',reason:'删除比较草稿',id:homes[i].simulation[k].id}),
 beginDraw:i=>{$('edit').close();homepick(i);desk.power();desk.sketch()},sketch:()=>{if(!guarded()||draw)return;if(!cur()&&owner())who=owner().uid;if(!cur())return modal('<h2>选择补画住户</h2>'+homes.map((h,i)=>btn(h.instance,'beginDraw('+i+')','pick')).join(''));if(!cur()||view.kind!=='平面'||(cur().mirror&&!view.mirror))return alert('请先进入有定位依据的单户平面');draw=[];paint()},
 pop:()=>{draw.pop();paint()},cancelDraw:()=>{draw=reshaping=pendingPoint=null;paint()},finish:finishLine}
})()
