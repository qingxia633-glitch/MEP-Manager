// Shared with the review selection. A form captures the original owner, route and revision.
let pinned=null, multi=new Set(), linkFrom=null, dragSelect=false, splitHere=null, reshaping=null
let pinnedPanel=true, goNext=false, pendingPoint=null
const optionsKey='cad4.14.panel'
let dock='right', prefs={}
try{prefs=JSON.parse(localStorage.getItem(optionsKey)||'{}');dock=prefs.dock||dock}catch{}
style.textContent+=`
#desk{--ledger:48px;--teal:#007868;font-family:"Microsoft YaHei UI","Microsoft YaHei",sans-serif}
#desk #top{background:#112b3c;padding:8px 14px;border-bottom:1px solid #284153}
#desk #top b::before{content:'◈';color:#4ed3bc;font-size:21px;margin-right:9px}
#desk #side{background:white;padding:11px}
#desk #side .pick{font-size:13px}
#desk #side h3{margin-bottom:6px}
#desk #chips{padding:4px 10px;color:#c2efed}
#desk #chips strong{color:#fff;margin-right:10px}
#desk #legend{overflow-x:auto;white-space:nowrap;flex-wrap:nowrap;scrollbar-width:thin}
#desk #legend button{flex-shrink:0}
#desk #legend #chips{margin-left:auto}
#desk #legend small{margin-left:auto;color:#b9d7e9}
#desk .summarybar{grid-column:1/-1;background:#fff;overflow:auto;white-space:nowrap;padding:6px 12px;font-size:13px;scrollbar-width:thin}
#desk .summarybar b{margin-right:13px}
#desk .summarybar strong{color:#007064;padding:0 5px}
#desk .summarybar span{margin-right:14px}
#desk{grid-template-rows:auto auto minmax(0,1fr) auto var(--ledger) auto}
#desk.focus .summarybar{display:none}
@media(max-height:635px){#desk .summarybar{font-size:12px;padding:3px 6px}}
#desk #side .pick{padding:7px 6px;text-align:left;border-bottom:1px solid #edf1f2;border-radius:3px}
#desk #side button:hover,#desk #info button:hover,#desk #ledger button:hover{background:#e1f4ef;color:#006c63}
#desk .plot{overflow:hidden}#desk #cad{background:#101e2b}
#desk .legend{background:#132e42;font-size:12px;gap:9px}
#desk .vbar{padding:6px 10px}
#desk .vbar button{padding:5px 9px}
#desk .vnote{line-height:1.6}
#desk #info{padding:14px}
#desk .toolrow{display:flex;flex-wrap:wrap;gap:4px;padding:6px 0}
#desk .toolrow button{flex:auto}
#desk #edit{position:fixed;inset:auto;margin:0;z-index:14;padding:0;resize:both;overflow:auto;
 min-width:min(315px,94vw);max-width:96vw;min-height:min(200px,45vh);max-height:95vh;box-shadow:0 9px 35px #001d3555;
 border:1px solid #8bbfb7;border-radius:9px;font-size:13px}
#desk #edit.narrow{resize:none;height:auto!important;min-height:0}
#desk #edit.narrow>:not(.grab){display:none}
#edit .grab{position:sticky;top:0;display:flex;align-items:center;color:white;background:#006e66;cursor:move;padding:7px;gap:4px;touch-action:none;z-index:2}
#edit .grab b{margin-right:auto;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#desk #edit .grab button{color:white;border:1px solid #75bdb5;background:#167f77;font-size:12px;white-space:nowrap;padding:4px 6px}
#edit .bind{background:#eef8f7;padding:9px 12px;overflow-wrap:anywhere}
#edit .bind button{margin:5px 4px 0 0}
#edit .payload{padding:12px;overflow-wrap:anywhere}
#desk #edit label{margin:6px 0;font-size:13px;grid-template-columns:minmax(95px,.95fr) minmax(0,1.5fr);gap:6px}
#desk #edit input:not([type=checkbox]),#desk #edit select{width:100%;min-width:0}
#edit .approve{position:sticky;bottom:0;background:white;padding:8px 12px;border-top:1px solid #ccdcde;display:flex;gap:5px;flex-wrap:wrap}
#edit .approve button{flex:auto}
#edit .payload h2{margin-top:0}
#desk .pulse{background:#ddf7ee;border-left:3px solid #1ca88e;padding:7px 10px;color:#07534c;line-height:1.55}
#desk .popmsg{position:fixed;left:50%;bottom:68px;transform:translateX(-50%);background:#072f42;color:white;padding:12px 18px;max-width:65vw;z-index:18;border:1px solid #489a99;border-radius:7px;pointer-events:none}
#desk .legend button{font-size:12px}
#desk .vbar .push{flex:auto}
#desk #side .meter{font:12px Consolas;margin-right:5px;background:#ddf5f0;color:#00675e;padding:3px}
#desk #ledger .grid{min-height:0}
#desk #ledger:not(.full) .strip{flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;flex-shrink:0}
#desk #ledger .strip input{min-width:130px}
#desk .tools button:hover{background:#00786f}
#desk #chips{font-size:12px;overflow:auto;white-space:nowrap}
#desk button:disabled{cursor:default;opacity:.5}
@media(max-height:670px),(max-width:1180px){#desk header,#desk .vbar,#desk footer{padding:4px;gap:3px;flex-wrap:nowrap;overflow:auto;white-space:nowrap}#desk .tools{gap:2px}#desk .tools button{font-size:11px}
 #desk .vbar select{max-width:125px}#desk .legend{white-space:nowrap;overflow:auto;flex-wrap:nowrap}
 #desk .tools input{width:45px}#desk #info{padding:8px}#desk .vbar button{padding:4px}}
`
function tip(t){
 document.querySelector('.popmsg')?.remove()
 const el=document.createElement('div');el.className='popmsg';el.textContent=t;el.role='status'
 $('desk').append(el);setTimeout(()=>el.remove(),3500)
}
function locatePinned(){
 if(!pinned)return
 const [h,r]=pinned
 if(!r)return
 if(who!==h.uid){who=h.uid;only=false}
 pick(homes.indexOf(h),h.routes.indexOf(r),true)
}
function movePanel(place,x,y){
 let d=$('edit');if(!d?.open)return
 dock=place
 const w=d.offsetWidth,h=d.offsetHeight
 const clamp=(x,m)=>Math.max(0,Math.min(x,m))
 d.style.left=clamp(place==='left'?5:place==='right'?innerWidth-w-5:x??prefs.x??40,innerWidth-w)+'px'
 d.style.top=clamp(place==='float'?y??prefs.y??100:Math.min($('vbar').getBoundingClientRect().bottom+5,innerHeight-h-5),innerHeight-h)+'px'
 prefs={dock,x:d.offsetLeft,y:d.offsetTop,w,h:d.classList.contains('narrow')?prefs.h:h}
 try{localStorage.setItem(optionsKey,JSON.stringify(prefs))}catch{}
}
window.addEventListener('resize',()=>movePanel(dock))
function dismiss(){
 if(change&&!savingEdit)draft14(null)
 if(!$('edit')?.open)return
 $('edit').close()
 pinned=null;choice=null;change=null;goNext=false
 render()
}
function panel(html,title,form='',actions=''){
 const d=$('edit')
 d.oninput=null
 d.classList.remove('narrow')
 if(!d.open)d.show()
 d.style.width=(prefs.w||362)+'px'
 d.style.height=Math.min(prefs.h||675,Math.max(200,innerHeight-111))+'px'
 const ref=pinned?.[1]
 d.innerHTML='<div class=grab><b>⠿ '+E(title)+'</b>'+['左','浮动','右'].map((t,i)=>btn(t,"dock('"+['left','float','right'][i]+"')")).join('')+btn('收起','mini()')+btn('✕','dismiss()')+'</div>'+
 (ref?'<div class=bind><b>'+E(pinned[0].instance+' · '+ref.name)+'</b><br>'+btn('返回本线','locatePinned()')+btn('查系统图','pinSystem()')+btn('固定 '+(pinnedPanel?'✓':'○'),'pin(this)')+btn('复位','resetDock()')+'</div>':'')+
 '<div class=payload>'+html+form+'</div><div class=approve>'+btn('返回','dismiss()')+actions+'</div>'
 d.scrollTop=0
 movePanel(dock)
 const bar=d.firstChild
 bar.onpointerdown=e=>{
 if(e.target.closest('button'))return
 const x=e.clientX-d.offsetLeft,y=e.clientY-d.offsetTop;bar.setPointerCapture(e.pointerId)
 bar.onpointermove=e=>movePanel('float',e.clientX-x,e.clientY-y)
 bar.onpointerup=()=>{bar.onpointermove=null;movePanel(d.offsetLeft<10?'left':d.offsetLeft+d.offsetWidth>innerWidth-10?'right':'float')}
 }
 d.onpointerup=()=>movePanel(dock,d.offsetLeft,d.offsetTop)
 d.querySelector('.grab button:last-child').onclick=closePrompt
 d.querySelector('.approve button').onclick=closePrompt
 d.oncancel=e=>{e.preventDefault();if(!/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName))closePrompt()}
 render()
}
function closePrompt(){
 if(!(choice||change)||confirm('关闭编辑？未确认的修改不会计入。'))dismiss()
}
function guarded(){
 if(!$('edit')?.open)return true
 if(pinnedPanel&&(choice||change)){tip('当前编辑已固定，请先保存或关闭后切换编辑对象');return false}
 if((choice||change)&&!confirm('切换编辑对象并放弃未保存内容？'))return false
 dismiss();return true
}
function idleSafe(){return !$('edit')?.open&&!draw}
window.addEventListener('beforeunload',e=>{
 if($('desk')&&(draw?.length||$('edit')?.open&&(choice||change))){e.preventDefault();e.returnValue=''}
})
function materialGuide(h,r){
 return h.guidance?.[r.id]||{}
}
function riseView(h,r){
 const g=materialGuide(h,r), v=g.vertical||{}, parts=v.parts||[]
 return '<div class="vnote"><b>竖向 · '+E(v.status||'待确认')+'</b>　'+(v.m==null?'未知，不作零计':n(v.m)+' m')+
 parts.map((p,i)=>'<div class=pair>'+E([p.kind,p.end,p.device,p.height_m==null?'':'安装 '+p.height_m+' m'].filter(Boolean).join(' '))+
 '　'+(p.signed_m==null?'':Number(p.signed_m)>0?'↑ ':'↓ ')+n(p.m)+' m'+(p.editable?btn('改安装高','height('+i+')'):'')+'<br><small>'+E([p.start_m,p.stop_m].filter(x=>x!=null).join(' → ')+' '+(p.source||''))+'</small></div>').join('')+
 riseOptions(g)+(g.proposals||[]).map((x,i)=>'<p>'+E(x.name+' · '+x.status+' '+(x.reason||''))+(x.allowed?btn('确认有效端 '+n(x.m)+' m','terminal('+i+')'):'')+'</p>').join('')+'<br>预留 '+(g.reserve_m==null?'无独立依据':n(g.reserve_m)+' m / 芯')+'</div>'
}
function height(i){
 if(!guarded())return
 const r=selected(),h=owner(),p=materialGuide(h,r).vertical.parts[i]
 const choices=Object.keys(p.batch||{}).map(x=>[x,'本'+x+' · '+p.batch[x].length+' 个可改端'])
 promptEdit('修改有效端高度',E(p.device)+' · 不批量覆盖例外、其他住户或独立裁定'+field('安装高度 m','height13',p.height_m)+field('完成面 m','finish13',p.finish_m)+
 '<label>调整范围<select id=range13>'+optsV([['','仅本端'],...choices],'')+'</select></label><div class=pulse id=hcalc></div>',()=>{
 if(!update()){alert($('hcalc').textContent);return}
 const k=val('range13')
 return stage(h,{op:k?'batch_height':'height',id:r.id,event:p.event,height:val('height13'),finish:val('finish13'),reason:val('why'),confirmed:true,...(k?{scope:k,ids:p.batch[k]}:{})})})
 const update=()=>{
 const decimal=/^[+-]?\d{1,4}(?:\.\d{1,12})?$/
 const warn=msg=>{$('hcalc').textContent=msg;return false}
 if(!decimal.test(val('height13'))||Number(val('height13'))<0)return warn('请填写非负安装高度，单位米。缺少依据不预估。')
 if(!decimal.test(val('finish13')))return warn('请填写建筑完成面标高，单位米。')
 const targets=p.batch?.[val('range13')]||[p.event],q=Number(val('finish13'))+Number(val('height13'))-Number(p.slab_m)
 if(!Number.isFinite(q)||q<=0)return warn('请核对完成面、安装高度与板面的高程关系。')
 const rows=h.routes.flatMap(t=>materialGuide(h,t).vertical.parts.filter(x=>targets.includes(x.event)).map(x=>t.name+' · '+x.device+' '+n(x.m)+' → '+n(q)+' m'))
 const apart=h.routes.flatMap(t=>materialGuide(h,t).vertical.parts).filter(x=>x.device===p.device&&!targets.includes(x.event))
 $('hcalc').textContent=(apart.length?'同设备另有 '+apart.length+' 个端未选中或已有单独裁定。':'')+'影响 '+rows.length+' 个端部 · '+rows.join(' ｜ ')+'。同类之外的对象、其他安装高度和跨户项不批改。';return true}
 for(const k of ['height13','finish13','range13'])$(k).oninput=update
 update()
}
function terminal(i){
 const h=owner(),r=selected(),p=materialGuide(h,r).proposals[i]
 promptEdit('确认有效端',E(p.name+' · '+p.reason)+'<p>完成面 '+E(p.finish_m)+' + 安装高 '+E(p.height_m)+' − 路径标高 '+E(p.slab_m)+' = '+n(p.m)+' m</p>'+
 '<label>端部<select id=dir13><option value="">请选择</option><option>进</option><option>出</option></select></label><label>确认普通板、非短接且无重复<input type=checkbox id=normal13></label>',
 ()=>stage(h,{op:'terminal',id:r.id,edge:p.edge,end:p.end,device:p.device,direction:val('dir13'),normal_floor:$('normal13').checked,confirmed:true,reason:val('why')}))
}
function topoButtons(r){
 const g=materialGuide(owner(),r)
 return '<h3>接续与分段</h3><div class=toolrow>'+btn('连接下一段',"take('接续')")+btn('新建分支',"take('分支')")+btn('合并线路 '+(multi.size||''),'mergePick()')+btn('拆分线路','splitPick()')+
 (r.members?btn('取消合并',"operate('unmerge')"):'')+btn('加入回路','assign()')+btn('移出回路','assign(true)')+
 (r.drawn?btn('调整折点','reshape()'):'')+btn('框选线路','many()')+'</div>'+
 (r.links||[]).map((x,i)=>E(x.relation)+' '+lineBtn(owner().routes.find(y=>y.id===x.target))+btn('解除接续','unlink('+i+')')).join('')+
 (g.next||[]).map((x,i)=>btn('核对 '+n(x.distance_m)+' m · '+(x.conflict||x.relation||'接近'),'joinCandidate('+i+')','pick')).join('')
}
function operate(op,data={}){
 if(!guarded())return
 const h=owner(),r=selected()
 promptEdit('调整本线关系',E(r.name)+' · 仅还原核量分段关系，不修改原图。',()=>stage(h,{op,id:r.id,reason:val('why'),...data}))
}
function assign(remove=false){
 if(!guarded())return
 const h=owner(),r=selected()
 promptEdit(remove?'移出回路':'加入回路',E(r.name)+(remove?' · 已计量的线路请先核对并排除':pickCode(h,r.circuit))+
 '<p>更改分组不推断实际接线，不替换材料。不一致的规格须另核。</p>',
 ()=>stage(h,{op:'circuit',id:r.id,code:remove?'':val('breaker'),confirmed:true,reason:val('why')}))
}
function take(relation){
 if(!guarded())return
 linkFrom=[owner(),selected(),relation];only=false;filter='';paint()
 tip('请点选同户同图的目标线路，Esc 取消')
}
function joinCandidate(i){
 const h=owner(),r=selected(),to=h.routes.find(x=>x.id===h.guidance[r.id].next[i].id)
 if(to&&guarded())join(h,r,to,h.guidance[r.id].next[i].relation)
}
function join(h,r,to,relation){
 linkFrom=null;top()
 if(!h.routes.includes(to)||to.sheet!==r.sheet||r===to)return tip('须在本户同张图选择另一条线')
 const ends=x=>x.segments.flatMap(s=>[s.local[0],s.local.at(-1)])
 const distance=Math.min(...ends(r).flatMap(a=>ends(to).map(b=>Math.hypot(a[0]-b[0],a[1]-b[1])/1000)))
 const showOne=t=>'<div class=pair><b>'+E(t.name)+'</b>　'+E(t.circuit||'待分回路')+' · '+E(t.method)+'<br>'+E(metricsV(h.materials.filter(m=>m.route===t.id)))+'</div>'
 promptEdit('核对'+relation+'关系',showOne(r)+showOne(to)+'<p class=vnote>最近图线端距 '+n(distance)+' m。'+
 (r.circuit&&to.circuit&&r.circuit!==to.circuit?'回路不同，不能接续。':'请核实中间设备、端口和规格。')+
 '本次新增管线为零。只登记关系，留白与竖向另核，横穿不接入。</p>'+linkHint(h,r,to),()=>stage(h,{op:'connect',id:r.id,target:to.id,relation,reason:val('why')}))
}
function mergePick(){
 if(!guarded())return
 let r=selected(),h=owner()
 multi.add(r.id)
 const rows=h.routes.filter(t=>multi.has(t.id))
 if(rows.length<2){top();render();return tip('按 Ctrl 点击其余线段，或框选后再合并')}
 if(rows.length!==multi.size)return tip('请清空选择，只选同户线段')
 promptEdit('合并线路',rows.map(t=>'<p>'+E(t.name)+' · '+E(t.state)+' '+n(t.m)+' m</p>').join('')+
 field('新线路名称','joinName',r.name+'（接续）')+'<div class=vnote>仅合并核量关系。未知区间不会自动补量，分支不能当成一条直线。</div>',
 ()=>stage(h,{op:'merge',id:r.id,ids:[...multi],name:val('joinName'),reason:val('why')}))
}
function splitPick(edge,percent){
 if(!guarded())return
 let r=selected(),h=owner()
 promptEdit('拆分线路','<label>原线段<select id=cutEdge>'+optsV(r.edges.map(k=>[k,k]),edge||r.edges[0])+'</select></label>'+
 '<label>定位方式<select id=cutUnit><option value=p>百分比 %</option><option value=m>长度定位 m</option></select></label>'+field('切点位置','cutAt',percent??50)+'<p class=vnote id=cutInfo></p>'+btn('在图上点选切点','cutMode()')+
 '<p>从原线段起点沿线量取。拆分不增设备、引下或材料。</p>',()=>
 {
 const at=cutInfo()
 if(at===null){$('cutAt').focus();return tip('请填写有效切点')}
 return stage(h,{op:'split',id:r.id,edge:val('cutEdge'),at,reason:val('why')})})
 if($('cutUnit')){
 for(const id of ['cutUnit','cutEdge','cutAt'])$(id).oninput=cutInfo
 cutInfo()
 }
}
function nearest(a,b,p){
 const u=b[0]-a[0],v=b[1]-a[1],t=Math.max(0,Math.min(1,((p[0]-a[0])*u+(p[1]-a[1])*v)/(u*u+v*v||1)))
 const pos=[a[0]+t*u,a[1]+t*v]
 return {t,pos,d:Math.hypot(p[0]-pos[0],p[1]-pos[1]),length:Math.hypot(u,v)}
}
function cutAt(p){
 const [h,r]=splitHere;splitHere=null
 let best
 for(const s of r.segments){
 const ps=s.local.map(x=>point(x,h)),line=ps.slice(1).map((x,i)=>nearest(ps[i],x,p)),total=line.reduce((a,x)=>a+x.length,0)
 let done=0
 for(const x of line){
 if(!best||x.d<best.d)best={d:x.d,at:100*(done+x.t*x.length)/total,edge:s.edge}
 done+=x.length
 }}
 if(!best||best.d*$('cad').getScreenCTM().a>16)return tip('未点中本线，请重新选择')
 splitPick(best.edge,best.at.toFixed(6))
}
function reshape(){
 if(!guarded())return
 const r=selected(),h=owner()
 who=h.uid;reshaping=[h,r];draw=r.segments.flatMap(x=>x.local.map(a=>a.slice()));pendingPoint=null;paint()
}
function adjustPoint(action){
 const k=Number(val('ptIndex'))
 if(action==='delete'){
 if(draw.length<=2)return tip('至少保留两个点')
 draw.splice(k,1);paint();return
 }
 pendingPoint={k,action};tip('在图上点击新的折点位置')
}
function finishLine(){
 if(!reshaping)return amount('new')
 let [h,r]=reshaping
 promptEdit('修改人工路径','仅调整补画折点。原生图线保持不变。核对端点与引下位置。',()=>stage(h,{op:'reshape',id:r.id,points:draw,reason:val('why')}))
}
function allLayers(){
 return [...new Set([...view.lines.map(l=>l.layer),...view.layers,...view.text_pens.map(t=>t.layer)])]
}
function snapPoint(e,p){
 const threshold=12/$('cad').getScreenCTM().a
 if(!snapV||e.altKey)return p
 let result=p,dist=threshold
 const meet=q=>{const d=Math.hypot(q[0]-p[0],q[1]-p[1]);if(d<dist){dist=d;result=q}}
 const paths=[]
 if(mode!==2)for(const [i,ps]of view.strokes.entries())if(!hide.has(view.layers[i])&&!view.pens[i]?.off)paths.push(ps)
 const visible=new Set(cur().routes.filter(r=>!only||r.circuit===code).flatMap(r=>r.segments.map(s=>s.id)))
 for(const l of view.lines)if(!hide.has(l.layer)&&!l.pen?.off&&(mode!==2||visible.has(l.id)))paths.push(l.local)
 if(!only)for(const d of view.devices)if(!hide.has(d.layer)&&d.area===cur().scope.layout)meet(point(d.local,cur()))
 const near=[]
 for(const ps of paths)for(let i=1;i<ps.length;i++){
 const a=point(ps[i-1],cur()),b=point(ps[i],cur())
 const m=nearest(a,b,p)
 if(m.d>threshold)continue
 meet(a);meet(b);meet([(a[0]+b[0])/2,(a[1]+b[1])/2]);near.push([a,b,m])
 }
 for(let i=0;i<Math.min(near.length,48);i++){
 const [a,b]=near[i],x=b[0]-a[0],y=b[1]-a[1]
 for(const [c,d]of near.slice(0,i)){
 const u=d[0]-c[0],v=d[1]-c[1],det=x*v-y*u
 if(!det)continue
 const t=((c[0]-a[0])*v-(c[1]-a[1])*u)/det,k=((c[0]-a[0])*y-(c[1]-a[1])*x)/det
 if(t>=0&&t<=1&&k>=0&&k<=1)meet([a[0]+x*t,a[1]+y*t])
 }}
 if(dist===threshold)for(const [a,b,m]of near)meet(m.pos)
 return result
}
function baseInk(){
 const neutral=light?'#45596a':'#b7cddd'
 const rgb=p=>{
 if(!p?.rgb)return neutral
 return p.rgb==='#ffffff'&&light?'#172c41':p.rgb
 }
 const by=new Map()
 function stroke(ps,p,l){
 if(p?.off||hide.has(l))return
 let weight=p?.weight>0?Math.max(7,Math.min(65,p.weight*.5)):13
 const dash=/dash|hidden|虚线/i.test(p?.type)?' stroke-dasharray="80 45"':/center|轴/i.test(p?.type)?' stroke-dasharray="150 30 25 30"':''
 const k='stroke="'+rgb(p)+'" stroke-width="'+weight+'"'+dash
 if(!by.has(k))by.set(k,[])
 by.get(k).push('M'+ps.map(q=>q[0]+','+(-q[1])).join('L'))
 }
 view.strokes.forEach((p,i)=>stroke(p,view.pens[i],view.layers[i]))
 view.lines.forEach(l=>stroke(l.local,l.pen,l.layer))
 const paths=[...by].map(([k,ds])=>'<path '+k+' fill="none" d="'+ds.join('')+'"/>').join('')
 return '<g opacity="'+(space||mode===0?Math.max(.78,ink):ink)+'">'+paths+view.texts.map(([x,y,t,z,a],i)=>hide.has(view.text_pens[i]?.layer)?'':
 '<text transform="translate('+x+','+(-y)+')rotate('+(-a)+')" font-size="'+(Math.abs(z)*labelSize)+'" fill="'+rgb(view.text_pens[i])+'">'+E(t)+'</text>').join('')+'</g>'
}
function deferred14(r){
 return r.tags.findLast(t=>t==='暂缓'||t==='重新打开')==='暂缓'||r.original_members?.some(v=>deferred14(v))||false
}
function problemRows(h){
 let rows=[]
 for(const r of h.routes){
 const ms=h.materials.filter(m=>m.route===r.id),g=materialGuide(h,r)
 const item=(type,desc)=>rows.push({type,desc,r})
 if(r.state==='人工排除'){item('已排除','本次明确不计，保留来源');continue}
 if(deferred14(r)){item('暂不计算','已暂缓核对，原本有量的部分保留');continue}
 if(r.missing)item('漏算','实画线路未进入分户清册，先核实指定回路')
 else if(!ms.length)item('待确认',r.circuit?'缺少有效材料事件':'所属回路或计量范围待核')
 else if(g.vertical?.m==null)item('缺少资料','已核水平，有效端或高度待核')
 else item('已处理','已有独立计量分量，不代表全回路')
 if(g.vertical?.m!=null&&(g.proposals||[]).length)item('待确认','已有竖向，另一端或接续关系待确认')
 if(ms.length&&!r.contacts.length&&!r.drawn)item('缺少资料','端部没有唯一挂接设备')
 if(!r.circuit&&r.gaps.length)item('待确认','交叉留白已还原几何，回路未定')
 if(!r.circuit&&r.contacts.length)item('缺少资料','端部图符可见，暂不能由图形接触认定回路')
 if(g.mixed)item('归属冲突','含多种规格或根数，请逐段检查')
 const ids=ms.map(m=>[m.event,m.core,m.pipe_index].join('/'))
 if(new Set(ids).size<ids.length)item('疑似重复','核查同一事件下各管、芯编号')
 if(r.proposed&&r.circuit&&r.proposed!==r.circuit)item('归属冲突','拟选空开与当前回路不同')
 }
 return rows
}
function moreChecks(pool,scope){
 return '<h3>逐线检查</h3>'+pool.map(h=>{
 const rows=problemRows(h).filter(v=>!scope||scope.has(v.r))
 return '<b>'+E(h.instance)+'</b>'+[...new Set(rows.map(x=>x.type))].map(t=>{
 const a=rows.filter(x=>x.type===t)
 return '<details><summary>'+E(t)+' · '+a.length+'</summary>'+a.map(x=>lineBtn(x.r)+E(x.desc)).join('')+'</details>'
 }).join('')
 }).join('')
}
function branch(back){
 let h=owner()
 if(!h||!code)return tip('请先选择空开')
 const items=h.routes.filter(r=>r.circuit===code)
 const source=items.find(r=>r.links?.some(x=>x.target===route&&x.relation==='分支'))
 if(back&&source)return desk.findId(source.id)
 const targets=items.flatMap(r=>r.links||[]).filter(x=>x.relation==='分支').map(x=>x.target)
 if(!back&&targets.length)return desk.findId(targets[(targets.indexOf(route)+1)%targets.length])
 tip('没有已证实的相应分支点，不按图线顺序推断供电')
}
function locateBox(){
 const h=owner()||list()[0]
 const j=h.equipment.findIndex(d=>parts(d).some(([s,id])=>id===h.scope.panel_ref&&s===h.scope.sheet))
 if(j>=0)return device(homes.indexOf(h),j)
 tip('平面箱体未唯一定位，请查看配电系统图')
}
function setPanelMini(){
 const d=$('edit')
 d.querySelector('.grab button:nth-last-child(2)').textContent=d.classList.toggle('narrow')?'展开':'收起'
 movePanel(dock)
}
document.addEventListener('keydown',e=>{
 if(!$('desk')||!$('busy').hidden||e.repeat||e.isComposing)return
 if(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.target.isContentEditable)return
 if(e.key==='Escape'&&$('edit').open){e.preventDefault();closePrompt();return}
 if((e.ctrlKey||e.metaKey)&&['KeyZ','KeyY','KeyS'].includes(e.code)){
 e.preventDefault()
 if(e.code==='KeyS')return change?commitEdit():choice?choice():draw?desk.draftV():tip('已确认修改均已自动保存')
 if(idleSafe()&&owner())desk.revert(homes.indexOf(owner()),e.code==='KeyY')
 }
})

function needsCheck(h,r){
 const g=materialGuide(h,r)
 return r.state!=='人工排除'&&!deferred14(r)&&
  (['待核','漏收','部分计量'].includes(r.state)||g.mixed||g.vertical?.m==null||g.proposals?.length)
}
function progressLabel(h,c){
 const rows=h.routes.filter(t=>t.circuit===c.code)
 return rows.length?rows.filter(t=>h.materials.some(m=>m.route===t.id)).length+' / '+rows.length:'待归属'
}
function equipmentOn(h,rows){
 const matched=h.equipment.map((d,i)=>[d,i]).filter(([d])=>parts(d).some(([s,id])=>rows.some(r=>r.sheet===s&&r.contacts.includes(id))))
 return matched.length?'<details><summary>图面相关设备 '+matched.length+' · 接触不代表接线</summary>'+matched.map(([d,i])=>btn(d.name,'device('+homes.indexOf(h)+','+i+')','pick')+E(d.mount.join(' · ')||'安装待核')).join('')+'</details>':''
}
function circuitReview(h,c){
 const rows=h.routes.filter(r=>r.circuit===c.code)
 return reviewCircuit(h,c)+equipmentOn(h,rows)+ (rows.length?rows.map(lineBtn).join(''):'<p>还没有唯一回指此空开的线路，未将图面近邻当作出线。</p>')+
 '<p class=sub>核量顺序仅供浏览。以下关系按本户人工记录列示。</p>'+
 (rows.flatMap(r=>(r.links||[]).map(x=>E(r.name+' · '+x.relation)+' → '+lineBtn(h.routes.find(t=>t.id===x.target)))).join('')||'尚未确认支路关系')
}

function linkHint(h,r,to){
 const tip=materialGuide(h,r).next?.find(x=>x.id===to.id)
 const pending=(r.circuit||to.circuit)&&!(r.circuit&&to.circuit)
 const base=tip?.conflict?'冲突 · '+tip.conflict:tip?.relation?'候选关系 · '+tip.relation:'无唯一建议，按实际端部证据审核'
 return '<div class=pulse>'+E(base)+(pending?'。可核对 '+E(r.circuit||to.circuit)+'，不自动赋予未核侧回路':'')+
 '。已有避让 '+(r.gaps.length+to.gaps.length)+' 处。冲突时请分开保留，或另核回路与分段材料。</div>'
}
function summaryBar(){
 const hs=list(), keys=new Set(hs.flatMap(h=>Object.keys(h.totals)))
 return '<b>'+E(who?cur().instance:hs.length+' 原户')+' · 隔离小计</b>'+
 [...keys].map(k=>'<span>'+E(k)+'<strong>'+n(hs.reduce((a,h)=>a+Number(h.totals[k]||0),0))+'</strong>'+(hs.flatMap(h=>h.materials).find(m=>m.spec===k)?.unit||'')+'</span>').join('')+
 '<span>已核图示 '+hs.reduce((v,h)=>v+h.count,0)+' 件</span>'
}
