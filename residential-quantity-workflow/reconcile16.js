// One-way view of the current desk. No changes to ledger, learning state or drawings.
;(()=>{
const choices=['软件自动算量','软件审核后算量','独立复算计算书','外部Excel工程量']
const options=(items,selected)=>items.map((v,i)=>`<option value="${i}" ${i===selected?'selected':''}>${esc(v)}</option>`).join('')
const table=(head,rows)=>'<div class="rscroll"><table><thead><tr>'+head.map(k=>'<th>'+esc(k)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td title="'+esc(v??'—')+'">'+esc(v??'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
function current(input,auto){
 const list=Array.isArray(input)?input:input?.homes||[input],rows=[],locations=[]
 for (const [i,h] of list.entries()){
  if(!h||h.mirror)continue
  const s=h.selection||h.scope||{},base={工程:s.project,楼栋:s.building,楼层:s.floor,户型:h.group?.name||h.instance||s.layout,户实例:h.group?h.instance:'',配电箱:s.panel,出处:[h.key||h.project,h.revision_id||h.token||input.token,h.basis,h.scenario_only&&!auto?'修改演练':'原图'].join(' / ')}
  function add(r,loc){
   const item={...base,...r}
   rows.push(Object.fromEntries(Object.entries(item).map(([k,v])=>[k,v==null?'':String(v)])))
   locations.push(loc)
  }
  if(h.workbench?.budget_paths){
   const paths=h.workbench.budget_paths
   for(const e of (auto?h.automatic_events||[]:h.events)){
    if(e.status!==(auto?'suggested':'confirmed'))continue
    const line=paths.find(p=>p.event===e.id)
    for(const [core,v] of [['管',e.pipe_m],...Object.entries(e.wire_m)])if(v!=null){
     add({配电箱:e.panel,回路:e.circuit,分项:({horizontal:'实画',vertical:'竖向',gap:'交叉留白',allowance:'预算预留'})[e.kind],
      图号:e.sheet,设备:e.device,线路:e.edge,来源编号:e.edge,事件:e.id,芯号:core,规格:core==='管'?e.pipe:e.wire,
      单位:core==='管'?'管米':'单线米',数量:v,备注:JSON.stringify(e.evidence).slice(0,4000),计算式:e.m},
      line?.raw_mm?.length?{line,paths}:null)
    }
   }
   if(!auto)for(const f of h.figures||[])if(f.amount!=null)add({图号:f.sheet,设备:f.native.join('/'),来源编号:f.native.join('/'),材料名称:f.category,规格:f.model||f.category,单位:'件',数量:f.amount})
  }else if(!auto){
   for(const m of h.materials||[]){
    const j=h.routes.findIndex(r=>r.id===m.route)
    add({回路:m.circuit,设备:m.device,房间:m.room,图号:m.sheet,线路:m.route,来源编号:m.edge,事件:h.event_instances?.[m.event]||m.event,
     分项:m.kind,芯号:m.core,规格:m.spec,单位:m.unit,数量:m.m,备注:m.rule,计算式:m.m},j<0?null:{pick:()=>desk.pick(i,j,true)})
   }
   for(const [j,e] of (h.equipment||[]).entries())if(e.conditional)add({设备:e.id,图号:e.sheet,房间:e.room,来源编号:e.id,材料名称:e.category,规格:e.model||e.category,单位:'件',数量:e.conditional},{pick:()=>desk.device(i,j)})
  }
 }
 return {rows,locations}
}
function save(name,text,type){
 const a=document.createElement('a'),url=URL.createObjectURL(new Blob(['\ufeff',text],{type}))
 a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
}
window.openReconcile16=function(input){
 document.getElementById('r16')?.remove()
 const box=document.createElement('dialog')
 box.id='r16'
 box.innerHTML=`<style>
 #r16{color:#d6eaf3;background:#071623;width:min(1540px,95vw);height:92vh;border:1px solid #396474;padding:20px;overflow:auto;font:14px/1.55 "Microsoft YaHei",sans-serif}
 #r16::backdrop{background:#00101bd9} #r16 h2,#r16 b{color:#78e2d0;margin:0}
 #r16 .rbar{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:8px 0}
 #r16 .rgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(450px,100%),1fr));gap:15px}
 #r16 .rbox{background:#0e2334;border:1px solid #224456;border-radius:10px;padding:12px;min-width:0;overflow:auto}
 #r16 :is(input,button,select){background:#142e41;color:#def1f4;border:1px solid #406477;padding:6px 9px;max-width:220px;border-radius:5px;font:inherit}
 #r16 :is(button:hover,.ron){background:#65dace;color:#072127;cursor:pointer}
 #r16 .rscroll{max-height:42vh;overflow:auto}#r16 table{white-space:nowrap;width:100%;border-collapse:collapse;text-align:left;font-size:13px}
 #r16 th,#r16 td{padding:6px 9px;max-width:360px;overflow:hidden;text-overflow:ellipsis;border-bottom:1px solid #315264;color:#d4e5ed;background:#0f2331}
 #r16 th{position:sticky;top:0;color:#83dacf;background:#143244;z-index:1}
 #r16 #rdata tbody tr:hover td,#r16 tr.ron td{background:#205263;cursor:pointer}
 #r16 #rmsg{color:#ffc594}#r16 pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto}
 #r16 summary{cursor:pointer;color:#9abfd0}#r16 label{display:inline-block;margin:4px}
 </style>
 <div class=rbar><h2>独立对量中心</h2><span>本机复核　不回写工程</span><button id=rtemplate>下载字段模板</button>
 <button id=rclose style="margin-left:auto">返回工作台</button></div>
 <div class=rgrid><div id=r0 class=rbox></div><div id=r1 class=rbox></div></div>
 <div class=rbar><button id=rcompare class=ron>开始对量</button><span id=rmsg role=status></span></div>
 <div id=rout></div>`
 document.body.append(box)
 box.showModal()
 const el=id=>box.querySelector('#'+id), msg=s=>el('rmsg').textContent=s
 const handle=fn=>async()=>{try{await fn()}catch(e){msg(e.message)}}
 const books=[{},{}]
 let decisions={},past=[],future=[],revision=0,data,mode='明细',search=''
 el('rtemplate').onclick=()=>save('对量导入模板.csv','工程,楼栋,楼层,户型,户实例,配电箱,回路,房间,图号,设备,线路,来源编号,事件,分项,芯号,材料名称,规格,单位,数量,计算式,备注,调整依据,外部来源\r\n','text/csv')
 el('rclose').onclick=()=>box.close()
 function clear(){revision++;past=[];future=[];decisions={};data=null;el('rout').innerHTML='';msg('')}
 function source(n,index){
  const block=el('r'+n)
  block.innerHTML=`<div class=rbar><b>${n?'右侧对照':'左侧软件'}</b><select>${options(choices,index)}</select>
  ${input?'<button>读取工作台</button>':''}</div><input type=file accept=".xlsx,.csv,.tsv"> 选择本地 Excel 或 CSV
  <div class=preview></div><div class=note></div>`
  const sel=block.querySelector('select'),file=block.querySelector('input'),preview=block.querySelector('.preview'),note=block.querySelector('.note')
  let ticket=0
  const reset=()=>{ticket++;clear();books[n]={};note.textContent=''}
  function use(c){
   reset()
   if(!c.rows.length)throw Error('当前来源无可比较记录。新项目自动量读取零修改建议，审核量仅列已选分量。')
   books[n]={...c,name:choices[sel.value]}
   note.textContent='已载入 '+c.rows.length+' 行 · '+books[n].name+(c.skipped?'，另跳过镜像、未选分量或说明 '+c.skipped+' 行':'')
  }
  sel.onchange=()=>{reset();preview.innerHTML='';file.value=''}
  if(input)block.querySelector('button').onclick=handle(()=>{
   if(+sel.value>1)throw Error('读取工作台请先选择软件来源')
   preview.innerHTML='';file.value=''
   use(current(input,+sel.value===0))
  })
  file.onchange=handle(async()=>{
   reset();preview.innerHTML=''
   const f=file.files[0]
   if(!f)return
   if(f.size>8*1024**2)throw Error('文件超过 8 MiB')
   const start=ticket,reader=new FileReader()
   const bytes=await new Promise((ok,no)=>{reader.onload=()=>ok(reader.result.split(',')[1]);reader.onerror=no;reader.readAsDataURL(f)})
   async function render(sheet,header){
    reset();const id=ticket,query={op:'read',file:bytes,sheet,header}
    const p=await api('reconcile16',{...query,preview:true})
    if(ticket!==id)return
    preview.innerHTML=`<div class=rbar><select>${options(p.sheets,p.sheets.indexOf(p.sheet))}</select><label>表头行 <input type=number min=1 value="${p.header}" style="width:65px"></label><button>重读</button></div>
     <details open><summary>字段匹配 · 未识别列 ${esc(p.unknown.join('、')||'无')}</summary>
     ${p.fields.map(k=>'<label>'+esc(k)+' <select style="width:112px">'+options(['忽略',...p.labels.map((s,i)=>(i+1)+' '+s)],(p.mapping[k]??-1)+1)+'</select></label>').join('')}
     ${table(p.labels,p.preview)}</details><button class=ron>确认导入</button>`
    const [ws,...cols]=preview.querySelectorAll('select'),head=preview.querySelector('input')
    const reload=handle(()=>render(p.sheets[ws.value],+head.value))
    ws.onchange=handle(()=>render(p.sheets[ws.value]))
    head.oninput=reset
    cols.forEach(c=>c.onchange=reset)
    const [again,apply]=preview.querySelectorAll('button')
    again.onclick=reload
    apply.onclick=handle(async()=>{
     if(+head.value!==p.header||p.sheets[ws.value]!==p.sheet)throw Error('表头已改，请先重读')
     const mapping=Object.fromEntries(p.fields.flatMap((k,i)=>+cols[i].value?[[k,+cols[i].value-1]]:[]))
     const stamp=++ticket,a=await api('reconcile16',{...query,mapping})
     if(stamp!==ticket)return
     use({rows:a.rows,skipped:a.skipped});preview.querySelector('details').open=false
    })
   }
   if(start===ticket)await render()
  })
  if(input&&n===0)block.querySelector('button').click()
 }
 source(0,input?1:0);source(1,2)
 const req=async(op,changes=decisions)=>{
  const before=++revision,response=await api('reconcile16',{op,left:books[0].rows,right:books[1].rows,sources:books.map(b=>b.name),decisions:changes})
  if(before!==revision)throw Error('数据已更新，请重新核对')
  return response
 }
 async function revise(next,from,to){
  const result=await req('compare',next)
  if(from)from.pop()
  else future=[]
  to.push(decisions)
  decisions=next;data=result;paint()
  msg('已记录 '+Object.keys(next).length+' 项。请导出留存，切换数据会清空意见。')
 }
 function preview(loc){
  if(loc.pick){box.close();loc.pick();return}
  const p=loc.line.raw_mm.map(([x,y])=>[+x,-y]),xs=p.map(a=>a[0]),ys=p.map(a=>a[1])
  const frame=[Math.min(...xs)-800,Math.min(...ys)-800,Math.max(...xs)-Math.min(...xs)+1600,Math.max(...ys)-Math.min(...ys)+1600]
  const line=(points,color)=>points.length===1?`<circle cx="${points[0][0]}" cy="${points[0][1]}" r="60" fill="${color}"/>`:`<polyline points="${points.map(a=>a.join(',')).join(' ')}" fill="none" stroke="${color}" stroke-width="3" vector-effect="non-scaling-stroke"/>`
  el('rmap').innerHTML='<b>原图坐标 / 毫米　'+esc(loc.line.sheet)+'　'+esc(loc.line.edge)+'</b><svg style="width:100%;height:240px" viewBox="'+frame.join(' ')+'">'+loc.paths.filter(x=>x.sheet===loc.line.sheet&&x.raw_mm?.length).map(x=>line(x.raw_mm.map(([u,v])=>[+u,-v]),'#557e91')).join('')+line(p,'#ffcf82')+'</svg><pre>'+esc(JSON.stringify(loc.line.raw_mm))+'</pre>'
 }
 function pick(item){
  const prior=decisions[item.id]||{}
  const target=el('rdetail')
  const locations=item.定位.flatMap(i=>books[0].locations?.[i]||[])
  target.innerHTML=`<div class=rbox><b>原始依据与逐项算式</b>
   <div class=rgrid>${['左行','右行'].map((key,i)=>'<div><b>'+esc(books[i].name)+'</b><pre>'+esc(item[key].map(j=>Object.entries(books[i].rows[j]).filter(([k,v])=>v).map(([k,v])=>k+'　'+v).join('\n')).join('\n\n')||'无匹配行')+'</pre></div>').join('')}</div>
   <div class=rbar>${locations.map((_,i)=>'<button data-loc="'+i+'">定位原图 '+(i+1)+'</button>').join('')||'缺少直接图面绑定'}<select id=rop>${['采用软件','采用对照','手工修改','暂缓'].map(x=>'<option '+(prior.choice===x?'selected':'')+'>'+x+'</option>').join('')}</select>
   <input id=rvalue placeholder="手填数量" value="${esc(prior.value)}"><input id=rwhy placeholder="填写判断原因" value="${esc(prior.reason)}"><button id=rapply class=ron>记录判断</button></div><div id=rmap></div></div>`
  target.querySelectorAll('[data-loc]').forEach(b=>b.onclick=()=>preview(locations[b.dataset.loc]))
  el('rapply').onclick=handle(async()=>{
   const next={...decisions,[item.id]:{choice:el('rop').value,reason:el('rwhy').value,value:el('rvalue').value}}
   await revise(next,null,past)
  })
  target.scrollIntoView({block:'nearest'})
 }
 function paint(){
  const tabs=['明细','总量','材料','回路','房间','设备','线路']
  el('rout').innerHTML=`<div>左减右，绝对差逐项累计。相对差异以右侧为基数。未匹配行的空侧仅在差额计算时按零处理。毫米统一折米。召回按各有效明细较小量之和除以对照量，重复键不分配，绝对差按未匹配双侧计，缺依据时不报召回。共同字段为 ${esc(data.口径.join('、'))} ${data.缺列.length?'。无法逐项核对 '+esc(data.缺列.join('、')):''}</div>
   <div class=rbar>${tabs.map(x=>'<button data-tab="'+x+'" class="'+(x===mode?'ron':'')+'">'+x+'</button>').join('')}
   <input id=rfind placeholder="搜索差异或对象" value="${esc(search)}"><button id=rundo ${past.length?'':'disabled'}>撤销判断</button><button id=rredo ${future.length?'':'disabled'}>恢复判断</button><button id=rexport>导出中文差异计算书</button></div>
   <div id=rdata></div><div id=rdetail></div>`
  function rows(){
   const list=data[mode].filter(x=>Object.values(x).some(v=>String(v).includes(search)))
   const priority=['状态','回路','规格','单位','软件数量','对照数量','差额','绝对差额','正确数量召回率','复核意见','来源编号','相对差异']
   const fields=Object.keys(list[0]||{}).filter(x=>!['定位','id','左行','右行'].includes(x))
   const head=[...priority.filter(k=>fields.includes(k)),...fields.filter(k=>!priority.includes(k))]
   const value=(k,v)=>k==='可核召回'?(v?'是':'否'):v
   el('rdata').innerHTML=list.length?table(head,list.map(x=>head.map(k=>value(k,x[k])))):'该粒度缺少共同字段或无搜索结果'
   if(mode==='明细')el('rdata').querySelectorAll('tbody tr').forEach((tr,i)=>tr.onclick=()=>{el('rdata').querySelector('tr.ron')?.classList.remove('ron');tr.classList.add('ron');pick(list[i])})
  }
  rows()
  el('rfind').oninput=e=>{search=e.target.value;rows()}
  box.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{mode=b.dataset.tab;paint()})
  el('rundo').onclick=handle(()=>revise(past.at(-1),past,future))
  el('rredo').onclick=handle(()=>revise(future.at(-1),future,past))
  el('rexport').onclick=handle(async()=>save('工程差异计算书.csv',(await req('export')).csv,'text/csv'))
 }
 el('rcompare').onclick=handle(async()=>{
  if(!books.every(b=>b.rows))throw Error('请先分别确认两侧来源和字段')
  data=await req('compare');mode='明细';search='';paint();msg('点击明细行核对来源并记录判断')
 })
}
})()
