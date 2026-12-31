// V8 workbench. This module shares the verified selection and camera with review.js.
let pageV=0, orderV=-1, directionV=1, queryV='', rowsV=[], snapV=true, orthoV=false, latestV=null
const tabsV=['线路计算书','材料明细','设备','问题','修改记录','分户对量']
style.textContent+=`
body.wide{overflow:hidden;background:#edf2f6}
#desk{grid-template-rows:auto auto minmax(0,1fr) var(--ledger,27vh) auto;gap:1px;background:#ccd8df;color:#1b3547}
#desk header{background:#102b40;padding:8px 13px;gap:6px}
#desk header b{font-size:16px;letter-spacing:.4px;margin-right:10px}
#desk .vbar{display:flex;align-items:center;padding:6px 10px;gap:5px;grid-column:1/-1;background:white;flex-wrap:wrap}
#desk .vbar select{max-width:165px}#desk .vbar button:not(.pri):not(.on){border-color:transparent}
#desk .amounts{padding:10px 12px;background:#f0f6fa;border-radius:8px;color:#15394c}
#desk .amounts div{display:flex;justify-content:space-between;margin:5px 0}
#desk .tools,#desk footer{background:#fff;gap:4px;padding:5px 7px}
 #desk .tools{position:absolute;z-index:2;top:5px;left:6px;right:6px;pointer-events:none;background:transparent;padding:0}#desk .tools>*{pointer-events:auto}#desk .tools button{background:#16384edb;color:white;border-color:#366077;font-size:12px}#desk .plot{grid-template-rows:minmax(0,1fr) auto}#desk .tools input{width:78px;accent-color:#42b3a2}#desk .legend{gap:8px;align-items:center}
#desk #side{background:#f6f9fc}#desk #side .pick{border-color:transparent}
#desk #side .pick:hover,#desk button:focus-visible{border-color:#008a70}
#desk .pick.on,#desk .on{background:#d9f4ee;color:#096458}
#desk .pri{background:#007a68;color:#fff}
#ledger{display:flex;flex-flow:column;grid-column:1/-1;min-width:0;overflow:hidden;background:white;position:relative}
#ledger.full{position:fixed;inset:0;z-index:10}
#ledger .handle{cursor:ns-resize;display:flex;justify-content:center;border-top:1px solid #a1b5c3;padding:2px;touch-action:none}
#ledger .handle:before{content:'';height:3px;width:55px;background:#94aabe;border-radius:4px}
#ledger .strip{display:flex;align-items:center;gap:4px;padding:2px 8px;flex-wrap:wrap}
#ledger input{width:190px}#ledger .grid{overflow:auto;flex:1;scrollbar-width:thin}
#ledger table{margin:0;border-collapse:separate;border-spacing:0;width:max-content;min-width:100%;font:13px/1.4 'Microsoft Yahei';font-variant-numeric:tabular-nums}
#ledger th,#ledger td{padding:5px 9px;white-space:nowrap;text-align:left;max-width:490px;overflow:hidden;text-overflow:ellipsis;border:0;border-right:1px solid #e4ecf1;border-bottom:1px solid #e4ecf1}
#ledger th{background:#e9f0f5;color:#2b485a;position:sticky;top:0;z-index:1;cursor:pointer}
#ledger tbody tr{background:white;cursor:pointer}#ledger tbody tr:hover{background:#eff7ff}
#ledger .chosen{background:#d4f4ed;color:#025948}
#ledger tr>:first-child{position:sticky;left:0;background:inherit;z-index:2}#ledger tr>th:first-child{background:#dfeaf2;z-index:3}
#ledger #sumsV{padding:4px 10px;color:#125f57;white-space:nowrap;overflow:auto;background:#eff9f7;font-size:12px;scrollbar-width:thin}
#desk .popover{position:fixed;z-index:50;max-height:85vh;overflow:auto;max-width:310px;box-shadow:0 7px 27px #102c4550;padding:6px;background:white;border-radius:10px}
#desk .popover button{display:block;width:100%;text-align:left;border:0}
#desk .popover button:hover{background:#def2f0}
#desk dialog{width:535px;overflow:auto}#desk dialog input,#desk dialog select{min-width:0}
#desk dialog h2{margin:0 0 10px}#desk .vnote{border-left:3px solid #00816c;background:#ecf7f5;padding:8px;margin:8px 0}
#desk .line-actions{display:flex;flex-wrap:wrap;gap:5px;margin:7px 0}
@media(max-width:1320px){#desk{font-size:12px}#desk:not(.left):not(.right){grid-template-columns:176px minmax(0,1fr) 268px}#desk button{padding:4px 5px}}
`
function ledgerV(){
 const el=$('ledger'), old=el.querySelector('.grid')?.scrollLeft||0
 el.innerHTML=`<div class=handle title="拖动调整高度"></div><div class=strip>${[7,6,0,2,1,3,4,5].map(i=>btn(['线路','材料','设备','待核问题','修改记录','对量','回路','工程汇总'][i],'ledger161('+i+')',i===pageV?'on':'')).join('')}
 <input value="${E(queryV)}" placeholder="搜设备、材料、房间、编号" oninput="desk.queryV(this.value)">
 ${btn('清空范围','clearV()')}<span class=push></span>${btn('复制','copyTable()')+btn(el.classList.contains('full')?'还原':'全屏','fullV()')+btn('收起','collapseV()')}</div>
 <div class=grid></div><div id=sumsV></div>`
 const handle=el.firstChild
 handle.onpointerdown=e=>{handle.setPointerCapture(e.pointerId);handle.onpointermove=p=>$('desk').style.setProperty('--ledger',Math.max(112,Math.min(innerHeight*.68,innerHeight-p.clientY-$('foot').offsetHeight))+'px')}
 handle.onlostpointercapture=()=>{handle.onpointermove=null;mem161('height',el.clientHeight)}
 tableV()
 el.querySelector('.grid').scrollLeft=old
}
const addV=arr=>arr.reduce((s,x)=>s+Number(x.m),0)
function metricsV(a){
 const agg=new Map()
 for(const x of a)agg.set(x.spec+' '+x.unit,(agg.get(x.spec+' '+x.unit)||0)+Number(x.m))
 return [...agg].map(([k,v])=>k+' '+mat161(v)).join(' ｜ ')||'无入账项'
}
function tableV(){
 const sets=pageV===5?homes:list(),all=sets.flatMap(h=>h.materials)
 const columns=[
 '线路名称|住户|配电箱|回路|状态|水平实画 m|避让 m|竖向 m|高差 m|预留 m/芯|敷设|导管×管数|导线×根数|计算式|已计材料|图号|图元|稳定编号|原名 / 端点',
 '材料|住户|箱|回路|线路|计量项|芯 / 管|数量|单位|原图|依据|事件|线路编号',
 '设备|住户|状态|原始标识|安装依据|图例|设备编号',
 '问题位置|住户|回路|状态|处理方法|图纸|图元|稳定编号',
 '变更|住户|版本|时间|修改原因|回路|改后差量|返回此版',
 '住户|范围|材料|条件量|单位|与原户差|设备件数|版本']
 const header=columns[pageV].split('|'),arr=[]
 for(const [i,h]of homes.entries()){
  if(!sets.includes(h))continue
  const checks=pageV===3?problemRows(h):[]
  const put=(cells,action='',active=false,ms=[])=>{if(!queryV||cells.join(' ').toLowerCase().includes(queryV.toLowerCase()))arr.push({cells,action,active,ms})}
  if(pageV===2){h.equipment.forEach((d,j)=>put([d.name,h.instance,d.conditional?'已计件':d.excluded?'排除':'待核',d.raw,d.mount.join(' '),d.legend,d.uid],`device(${i},${j})`,deviceId===d.uid));continue}
  if(pageV===4){h.log.forEach((x,j)=>put([x.edit.name||label14(x.edit),h.instance,j+1,tm(x.time),x.edit.reason,x.edit.code,Object.entries(x.delta||{}).map(([k,v])=>k+' '+mat161(v)).join(' '),'恢复此版…'],`jump(${i},${j+1})`));continue}
  if(pageV===5){
   const ref=homes.find(g=>g.key===h.key&&!g.mirror)
   for(const s of new Set([...h.materials,...ref.materials].map(x=>x.spec))){
    let ms=h.materials.filter(x=>x.spec===s),base=ref.materials.filter(x=>x.spec===s)
    put([h.instance,h.mirror?'镜像 · 未计入整层':'原户',s,n(addV(ms)),(ms[0]||base[0]).unit,n(addV(ms)-addV(base)),h.count,h.log.length],`homepick(${i})`)
   }continue
  }
  const separate=h.materials.filter(x=>!x.route&&!route&&(pageV===0&&!only||!code||h===owner()&&x.circuit===code))
  if(pageV===1)for(const x of separate)put([x.spec,h.instance,h.scope.panel,x.circuit,'独立'+x.kind,x.kind,x.core||'管',n(x.m),x.unit,x.edge,x.rule,x.event,'独立事件'],"tab('材料')",false,[x])
  if(pageV===0)for(const event of new Set(h.materials.filter(x=>!x.route&&(!only||h===owner()&&x.circuit===code)).map(x=>x.event))){
   const group=h.materials.filter(x=>x.event===event),x=group[0]
   put(['独立'+x.kind+' · '+x.edge,h.instance,h.scope.panel,x.circuit,'已计独立分量','—','—','—','—','—','见依据','','',n(x.m)+' × 对应管/芯',metricsV(group),x.sheet,x.edge,event,x.rule],"tab('材料')",false,group)
  }
  for(const [j,r]of h.routes.entries()){
   const ms=h.materials.filter(m=>m.route===r.id),fn=`pick(${i},${j},true)`,active=r.id===route
   if(only&&(owner()!==h||code!==r.circuit))continue
   if(pageV===1){
    if((route&&!active)||(!route&&code&&(owner()!==h||code!==r.circuit)))continue
    for(const x of ms)put([x.spec,h.instance,h.scope.panel,x.circuit,r.name,x.kind,x.core||x.pipe_index||'管',n(x.m),x.unit,x.edge,x.rule,x.event,r.id],fn,active,[x])
    continue
   }
   if(pageV===3){
    const items=checks.filter(a=>a.r===r)
    put([alias161(h,r),h.instance,r.circuit,items.map(x=>x.type).join(' / '),items.map(x=>x.desc).join(' · '),r.sheet,r.edges.join(' '),r.id],fn,active)
    continue
   }
   const part=k=>{let z=ms.filter(x=>x.kind.includes(k));return z.length?n(addV([...new Map(z.map(x=>[x.event,x])).values()])):'—'}
   const groups=[...new Set(ms.map(x=>x.event))].map(id=>ms.filter(x=>x.event===id))
   const specs=u=>[...new Set(groups.map(g=>g.filter(x=>x.unit===u)).filter(a=>a.length).map(a=>a[0].spec+'×'+a.length))].join(' / ')
   put([alias161(h,r),h.instance,h.scope.panel,r.circuit,r.state,n(addV(r.segments)),r.gaps.length?n(addV(r.gaps)):'—',part('竖'),part('高差'),materialGuide(h,r).reserve_m==null?'—':n(materialGuide(h,r).reserve_m),r.method,specs('管米'),specs('单线米'),
    groups.flatMap(g=>['管米','单线米'].map(u=>g.filter(x=>x.unit===u))).filter(g=>g.length).map(g=>g[0].kind+' '+n(g[0].m)+'×'+g.length+' '+g[0].unit).join(' + '),metricsV(ms),r.sheet,r.edges.join(' / '),r.id,[r.original,...r.contacts].join(' ')],fn,active,ms)
  }
 }
 if(orderV>=0)arr.sort((a,b)=>directionV*String(a.cells[orderV]).localeCompare(String(b.cells[orderV]),'zh',{numeric:true}))
 rowsV=[header,...arr.map(x=>x.cells)]
 const grid=$('ledger').querySelector('.grid')
 grid.innerHTML=`<table><thead><tr>${header.map((x,i)=>`<th onclick="desk.sortV(${i})">${x}${i===orderV?directionV===1?' ↑':' ↓':''}</th>`).join('')}</tr></thead><tbody>${arr.map(x=>`<tr class="${x.active?'chosen':''}" tabindex="0" onclick="desk.${x.action}" onkeydown="if(event.key==='Enter')this.click()">${x.cells.map(v=>`<td title="${E(v??'')}">${E(v??'')}</td>`).join('')}</tr>`).join('')}</tbody></table>`
 const a=grid.querySelector('.chosen')
 if(a)grid.scrollTop=a.offsetTop-34
 $('sumsV').textContent=arr.length+' 行　'+(pageV<=1?'筛选 '+metricsV(arr.flatMap(x=>x.ms))+'　　范围总计 '+metricsV(all):pageV===5?'镜像按对照户独立列示，不并入整层。':'本页不汇入材料总量')
}
function page(i){
 pageV=i;orderV=-1;queryV='';expandV();ledgerV()
}
function expandV(){if($('ledger').clientHeight<100)$('desk').style.setProperty('--ledger','28vh')}
function clearV(){route=code=filter=deviceId=queryV='';only=false;tabV='概览';paint()}
function lineActions(r){
 return `<div class=line-actions>${btn('修改线路','amount()','pri')+btn('指定回路',r.offer&&r.missing?'approve()':'amount()')+btn('查看材料','page(1)')+btn('只比较，不保存','amount("compare")'.replaceAll('"',"'"))+btn('不计工程量',"decision('remove_quantity')")+btn('恢复原值',"decision('restore_line')")}</div>`
}
function popup(e,ks){
 document.querySelector('.popover')?.remove()
 let el=document.createElement('div')
 el.className='popover'
 el.innerHTML=ks?'<b>选择重叠线路</b>'+ks.map(k=>{let [,i,j]=k.split(':'),h=homes[i];return btn(h.instance+' · '+h.routes[j].name+' · '+h.routes[j].edges.join(' / '),`pick(${i},${j})`)}).join(''):
 lineActions(selected())+btn('选整个回路','wholeV()')+btn('批改本路水平材料',"amount('batch')")+btn('定位','zoomLine()')+btn('备注改名','editRoute()')+btn('暂不处理',"decision('note')")+btn('补画线路','sketch()')
 $('desk').append(el)
 el.style.left=Math.max(0,Math.min(e.clientX,innerWidth-el.offsetWidth-8))+'px'
 el.style.top=Math.max(0,Math.min(e.clientY,innerHeight-el.offsetHeight-8))+'px'
 el.onclick=()=>el.remove()
}
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.popover'))document.querySelector('.popover')?.remove()})
function hitV(e,k){
 let ks=[...new Set(document.elementsFromPoint(e.clientX,e.clientY).map(x=>x.closest('[data-pick]')?.dataset.pick).filter(x=>x?.startsWith('pick:')))]
 if(ks.length>1)return popup(e,ks)
 if(!k)return
 const [fn,...idx]=k.split(':'),again=fn==='pick'&&route===homes[idx[0]].routes[idx[1]].id&&latestV?.key===k&&
  !e.button&&performance.now()-latestV.t<400&&Math.hypot(e.clientX-latestV.x,e.clientY-latestV.y)<=4
 desk[fn](...idx.map(Number))
 latestV=again||e.button?null:{key:k,t:performance.now(),x:e.clientX,y:e.clientY}
 if(selected()&&fn==='pick'&&e.button===2)popup(e)
 else if(again&&!linkFrom&&!$('edit').open)amount()
 else floating161(e,fn,...idx.map(Number))
}
function wholeV(){if(!code)return alert('请先指定有依据的回路');who=owner().uid;only=true;tabV='回路';route='';paint()}
function decision(op){
 const r=selected(),h=owner()
 promptEdit(({remove_quantity:'不计工程量',restore_line:'恢复原值',note:'暂不处理'})[op],E(r.name)+' · '+(op==='restore_line'?'恢复审核底账，新增手绘将从本版移除':'原始依据完整保留'),()=>stage(h,{op,id:r.id,reason:val('why'),...(op==='note'?{name:r.name,status:'暂缓',code:r.circuit||''}:{})}))
}
function amount(modeV='line'){
 if(!guarded())return
 const marked=modeV==='marked',batch=modeV==='batch'||marked
 const points=modeV==='new'?draw:null,h=points?cur():owner(),r=points||batch?null:selected()
 if(!h||(!points&&!r&&!batch))return alert('先在平面图选择一条动力线路')
 if(r?.missing)return r.offer?approve():alert('未取得本户补充依据，请先核对来源')
 if(points&&points.length<2)return alert('请至少绘制两个不同点')
 const ms=h.materials.filter(m=>m.route===r?.id),one=ms.find(x=>x.kind==='水平')?.event
 const sample=ms.filter(m=>m.event===one),p=sample.filter(x=>!x.core),w=sample.filter(x=>x.core)
 const g=r?materialGuide(h,r):{},vertical=g.vertical?.parts||[],extras=ms.some(x=>x.kind!=='水平')
 const extra=k=>[...new Map(ms.filter(x=>x.kind.includes(k)).map(x=>[x.event,x.m])).values()]
 const bound=vertical.filter(p=>p.device&&p.kind==='竖向')
 if(r&&deferred14(r))return alert('已暂缓，保留已有量。请在核对意见中选择重新打开。')
 const targets=h.routes.filter(t=>(!marked||multi.has(t.id))&&t.circuit===code&&h.materials.some(m=>m.route===t.id&&m.kind==='水平'))
 if(marked){
 const excluded=targets.filter(t=>t.missing||t.state==='人工排除'||t.sheet!==view.sheet||deferred14(t))
 const blocked=multi.size-targets.length+excluded.length
 if(!multi.size||blocked||!code)return alert('已选 '+multi.size+' 条，可改 '+(code?targets.length-excluded.length:0)+' 条。请取消跨户、跨图、不同回路、未计水平和暂缓线路后重新选择。本次不修改。')
 }
 if(batch&&targets.some(deferred14))return alert('包含已暂缓线路，请先重新打开或缩小选择范围')
 if(batch&&(!code||!targets.length))return alert('请先选择有已计水平材料的回路')
 const originalCode=code,sheetId=r?.sheet||view.sheet
 const initial=points?{points,id:crypto.randomUUID().replaceAll('-','')}:{id:r?.id}
 const title=marked?'仅选中线路 · 改水平材料':batch?'整路修改 · 仅已计水平材料':points?'人工补画':modeV==='compare'?'只比较，不保存':'修改线路'
 promptEdit(title,`<div class=vnote>${E(h.instance)} · ${E(h.scope.panel)}　${E(r?.name||'')}<br>${E(metricsV(ms))}</div>`+
 (batch?'影响 '+targets.length+' 条，保留竖向、高差、预留及缺证段。'+E(targets.map(t=>t.number+' '+t.name).join('、')):points?field('名称','handName','补画 '+initial.id.slice(0,6))+drawTools141(h,points):
 `<label>修改范围<select id=edgeV onchange="desk.scopeEdit()">${optsV([['','整条 · 已计区间优先'],...r.edges.map(e=>[e,(ms.some(m=>m.kind==='水平'&&m.edge===e)?'只改这一段 · ':'补计这一段 · ')+e]),...r.gaps.map((a,i)=>['gap:'+i,'仅补已确认留白 '+a.a+' / '+a.b])],'')}</select></label>`)+
 (g.mixed||batch?'<label>同意统一多种规格<input type=checkbox id=replaceAll></label>':'')+pickCode(h,batch?code:r?.circuit||r?.proposed)+field('导管 如 PC20','mPipe',g.mixed?'':p[0]?.spec||'')+field('导管数','mPipes',g.mixed?'':p.length||1)+
 field('导线 如 BV 4mm²','mWire',g.mixed?'':w[0]?.spec||'')+field('总根数','mCores',g.mixed?'':w.length||'')+field('敷设 如 FC/WC','mMethod',r?.method==='分段见明细'?'':r?.method||'')+
 (batch?'':`<div id=extras>${extras?'<label>仅改水平，端部保留原根数及预留<input type=checkbox id=keepEnd checked'+(bound.length?' disabled':'')+'></label>'+(bound.length?'<p>已绑定 '+E(bound.map(p=>p.device+' · '+p.m+' m').join('、'))+'。改高、解除端部或另加升降请返回线路竖向明细，整条修改不会覆盖。</p>':''):''}${field('竖向合计 m','mRise',extra('竖').length?String(extra('竖').reduce((s,x)=>s+Number(x),0)):'')+field('各次升降 m','mSteps',vertical.filter(x=>x.kind==='高差').map(x=>x.signed_m).join(' '))+field('每芯预留 m','mTail',g.reserve_m??'')}</div>`)+
 '<p class=sub><b>竖向空白表示待确认。</b>仅填独立增量。升降按次用空格分隔。0 表示本次不列该项，非实测为零。请核实材质、进出端及已有数量，原值见上方。人工量不授予实际连接或采购资格。</p><div class=pulse id=estimate></div><label>核对确认<input type=checkbox id=okV></label>',()=>{
 const e=$('edgeV')?.value, gap=e?.startsWith('gap:')?r.gaps[Number(e.slice(4))]:null,edge=gap?'':e
 const keep=batch||!!edge||!!gap||$('keepEnd')?.checked
 if(batch&&originalCode!==val('breaker'))return alert('请重新选择回路')
 if(!$('okV').checked){$('okV').scrollIntoView({block:'center'});$('okV').focus();return tip('核实本户区间、管数和根数后，请勾选「核对确认」')}
 const op=batch?{op:marked?'selected_material':'batch_material',ids:targets.map(t=>t.id),...($('replaceAll')?.checked?{replace_specs:true}:{})}:{op:'manual',...initial,...(points?{name:val('handName'),snap_ends:drawEnds141(h,points)}:{}),...(edge?{edge,add_edge:!ms.some(m=>m.kind==='水平'&&m.edge===edge)}:gap?{gap:[gap.a,gap.b]}:keep?{horizontal_only:true}:{}),...($('replaceAll')?.checked?{replace_specs:true}:{})}
 return stage(h,{...op,confirmed:true,reason:val('why'),sheet:sheetId,code:val('breaker'),pipe:val('mPipe'),pipes:Number(val('mPipes')),wire:val('mWire'),cores:Number(val('mCores')),method:val('mMethod'),rise:keep?'0':val('mRise')||null,steps:keep?[]:val('mSteps').split(/[\s,，]+/).filter(Boolean),allowance:keep?'0':val('mTail')||'0'},modeV==='compare')
 })
 const sync=()=>{
 const e=$('edgeV')?.value,lock=$('keepEnd')?.checked
 for(const k of ['mRise','mSteps','mTail'])if($(k))$(k).disabled=lock
 const t=$('estimate')
 if(t){
 if(batch){t.textContent='仅调整清单内已计水平材料，既有端部另核。';return}
 let rise=val('mRise'),values=val('mSteps').split(/[\s,，]+/).filter(Boolean).map(Number)
 const z=values.reduce((a,x)=>a+Math.abs(x),0)
 t.textContent=batch?'仅调整清单内已计水平材料':e?'区间修改，原竖向量保留':lock?'只修改已计水平。端部、升降及预留仍按原规格和根数，取消勾选后才能替换。':
 '独立升降 '+(Number.isFinite(z)?n(z):'格式待核')+' m · 竖向 '+(rise?rise+' m':'待确认')+'。预览逐项增减后确认。'
 }}
 $('edit').oninput=e=>{if(e.target!==$('okV')&&$('okV'))$('okV').checked=false;sync()}
 if($('edgeV'))$('edgeV').onchange=()=>{
 const edge=val('edgeV')
 $('extras').hidden=!!edge
 const rows=ms.filter(m=>!edge||m.edge===edge),id=rows.find(x=>x.kind==='水平')?.event,a=rows.filter(m=>m.event===id)
 if(a.length||g.mixed){
 const pipes=a.filter(m=>!m.core),wires=a.filter(m=>m.core)
 const ev=h.events.find(t=>t.id===id)
 const method=ev?.basis?.edit?.method||h.circuits.find(c=>c.code===val('breaker'))?.method
 $('mMethod').value=edge?(method||''):r.method==='分段见明细'?'':r.method||''
 $('mPipe').value=pipes[0]?.spec||'';$('mPipes').value=pipes.length||''
 $('mWire').value=wires[0]?.spec||'';$('mCores').value=wires.length||''
 if(g.mixed&&!edge)for(const k of ['mPipe','mWire','mCores','mPipes'])$(k).value=''
 }
 sync()
 }
 if(points)prefill141(h,points)
 sync()
 if(batch)$('breaker').disabled=true
 if(!batch&&!p.length&&!g.mixed)$('breaker').onchange=()=>{
   const c=h.circuits.find(x=>x.code===val('breaker'))
   for(const k of ['mPipe','mWire','mCores','mMethod'])$(k).value=''
   if(!c)return
   const m=/^([A-Z-]+)\s*(\d+)[×x*]([0-9.]+)$/.exec(c.wire)
   if(m){$('mWire').value=m[1]+' '+m[3]+'mm²';$('mCores').value=m[2]}
   $('mPipe').value=c.pipe||'';$('mMethod').value=c.method||'';$('okV').checked=false
 }
}
