// New surveys only. The established reviewed project remains a separate workspace.
let view15=null, group15=null
const n15=x=>Number(x).toFixed(6)
function offer15(a){
 return (a.groups?.length?'<article><h2>整层核量</h2><p>按本次楼栋、楼层及同图住户标记重新调查。首次打开承接本项目单户已保存的试算。整层保存后独立重放，不与其他调查或审核账相加。</p><button class=pri id=openFloor16 onclick="floor16()">打开本次调查整层工作台</button><div id=deskFloor16></div></article>':'')+(a.groups||[]).map((g,i)=>g.feed?'<article><b>'+esc(g.name)+'</b>　<button class=pri onclick="run15('+i+')">支路试算 · 看建议与差额</button><p>从本次图纸重新核对户箱、下游、安装和逐芯预留。只选户位不会确认数量。与下方图示件调查分账，不可相加。</p><div id="house15'+i+'"></div></article>':'').join('')
}
const caption15={horizontal:'平面实画',vertical:'独立竖向',allowance:'箱端预留',gap:'交叉留白'}
const status15={confirmed:'条件量',held:'暂缓',excluded:'排除',incomplete:'未齐待核',suggested:'建议'}
function quantities15(obj){
 return Object.entries(obj).map(([k,v])=>'<span style="display:inline-block;margin:3px 14px 3px 0">'+esc(k)+'　<b>'+n15(v)+'</b></span>').join('')||'暂未列量'
}
function ruleRows15(x){
 return Object.entries(x.labels).map(([name,label])=>{
   const rules=x.workbench.rules.filter(r=>r.name===name)
   if(!rules.length)return ''
   const selected=rules.filter(r=>r.selected).length
   return '<div class=row><label><input data-rule="'+esc(name)+'" type=checkbox '+(selected===rules.length?'checked':'')+'> '+
     esc(rules[0].level)+' · '+esc(label)+'</label>'+
     (name==='laundry'?'<p class=alert>'+esc(x.proof.laundry?.warning)+' 本项依赖厨房留白及其上下游。未核实请保留建议。</p>':'')+
     '<div class=bar>'+rules.map(r=>'<label><input type=checkbox data-part="'+esc(r.id)+'" data-name="'+esc(name)+'" '+(r.selected?'checked':'')+(rules.length===1?' hidden':'')+'> '+
       esc([r.panel,r.circuit,r.device].filter(Boolean).join(' · ')||x.group.name)+'（'+r.events.length+' 项）</label>').join('')+'</div></div>'
 }).join('')
}
function sync15(input){
 for(const rule of document.querySelectorAll('#run15 [data-rule]')){
   const parts=[...document.querySelectorAll('#run15 [data-part]')].filter(e=>e.dataset.name===rule.dataset.rule)
   if(input===rule)parts.forEach(e=>e.checked=rule.checked)
   rule.checked=parts.every(e=>e.checked)
   rule.indeterminate=!rule.checked&&parts.some(e=>e.checked)
 }
}
function adjustments15(x){
 const controls=x.workbench.controls
 if(!controls.length)return '<p>当前未取得可独立调整的插座端点或同箱可比规格。</p>'
 return '<details '+(x.choice.edits.length?'open':'')+'><summary>修改预算 · 安装底边、设备位移与回路材料　'+x.choice.edits.length+' 处</summary>'+
  '<p>只列已核齐图示端部的插座，以及同箱同敷设方式的三芯规格。位移从原图起算，各端同步移动，保留折点和原图接触关系。替代规格作用于该回路全部分量。仅作预算比较，需另核实际供电、碰撞、载流及施工条件。</p>'+
  controls.map((c,i)=>{
   const a=x.choice.edits.find(e=>e.id===c.id)
   const field=(k,label,v)=>'<label>'+label+' <input size=9 data-field="'+k+'" value="'+esc(a?.[k]??v)+'"></label>'
   const edit=c.kind==='device'?field('height_m','底边距完成面 m',c.height_m)+field('dx_mm','X 位移 mm','0')+field('dy_mm','Y 位移 mm','0'):
    '<label>改用 <select data-field="material"><option value="">选择管及三芯规格</option>'+
    Object.keys(c.options).map(s=>'<option '+(a?.material===s?'selected':'')+'>'+esc(s)+'</option>').join('')+'</select></label>'
   return '<div class=row data-edit="'+i+'"><label><input type=checkbox data-use '+(a?'checked':'')+'> '+
    esc([c.panel,c.circuit,c.device?'插座 '+c.device:'整回路换材'].join(' · '))+'　联动 '+c.events.length+' 项　'+esc(c.system+' · '+c.row)+'</label>'+
    '<div class=bar>'+edit+'<label>修改依据 <input data-field="reason" maxlength=160 value="'+esc(a?.reason)+'"></label>'+
    '<button onclick="goto15('+x.events.findIndex(e=>e.id===c.events[0])+')">查原线</button></div></div>'
  }).join('')+'<p>取消勾选并预览可撤回该项修改。</p></details>'
}
function collect15(){
 const result={icons:[...document.querySelectorAll("#run15 [data-icon]:checked")].map(el=>el.dataset.icon),decisions:[],rules:[],edits:[],hold:[],drop:[],reviewer:$('name15').value.trim()}
 document.querySelectorAll('#run15 [data-part]:checked').forEach(el=>{
   result.rules.push(el.dataset.part)
   if(!result.decisions.includes(el.dataset.name))result.decisions.push(el.dataset.name)
 })
 document.querySelectorAll('#run15 [data-edit]').forEach(el=>{
   if(!el.querySelector('[data-use]').checked)return
   const edit={id:view15.workbench.controls[+el.dataset.edit].id}
   el.querySelectorAll('[data-field]').forEach(e=>edit[e.dataset.field]=e.value.trim())
   result.edits.push(edit)
 })
 document.querySelectorAll('#run15 [data-line]').forEach(x=>{
   if(x.value)result[x.value].push(view15.events[Number(x.dataset.line)].id)
 })
 return result
}
async function run15(i,op='open'){
 const a=answers,g=a.groups[i],prev=view15
 if(!g||$('busy').hidden===false)return
 if($('dirty15')?.textContent&&!['open','preview'].includes(op))return alert('当前有未预览的改动，请先预览或放弃修改。')
 if(op==='open'&&$('dirty15')?.textContent&&!confirm('放弃尚未预览的修改？'))return
 const request={instance:g.id,token:prev?.token}
 if(['preview','save'].includes(op)){
   Object.assign(request,collect15())
   if(!request.reviewer)return $('name15').focus()
   if(op==='save')request.confirmation=prev.confirmation
 }
 const x=await api('estimate_'+op,request)
 if(a!==answers||!$('house15'+i))return
 if($('run15'))$('run15').remove()
 view15=x;group15=i
 const old=x.choice,steps=x.events,issues=[...x.issues,...(x.proof.observations||[])],scope=x.proof.levels||{}
 const deviceRows=x.figures.map((d,j)=>'<label class=row><input type=checkbox data-icon="'+esc(d.id)+'" '+(d.amount?'checked':'')+'> '+(j+1)+'　'+esc(d.category)+' · '+esc(d.model)+'　'+esc(d.legends.join(' / '))+
   '<br><small>'+esc(d.sheet)+' · '+esc(d.native.at(-1))+'　图中位置 '+esc(x.group.devices[j].local?.map(v=>Math.round(v)).join('，'))+'</small></label>').join('')
 const summary=(x.proof.rows||[]).map(c=>{
   const lines=steps.filter(e=>e.circuit===c.label&&e.panel===c.panel)
   const planned=lines.filter(e=>e.status==='confirmed')
   return '<p><b>'+esc(c.panel)+' · '+esc(c.label)+'　'+esc(c.purpose)+'</b>　'+esc(c.breaker)+'　'+esc(c.sheet+' / '+c.h)+'　'+(lines.length?'已选 '+planned.length+' / 建议范围 '+lines.length+' 项':'没有已定位分量，需核出线、设备和路径')+'</p>'
 }).join('')
 const check=op==='preview'
 const mode=check?'预览，尚未保存':(x.mode==='A'?'原图调查，未作决定':'已保存的本户试算')
 const totals='<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px">'+
  [[x.scenario_only?'修改演练量':'已选条件量',x.counted],['建议补量',x.suggested],['全部适用时',x.potential]].map(([k,v])=>'<div class=row>'+k+'<br>'+quantities15(v)+'</div>').join('')+'</div>'+
  (x.scenario_only?'<div class=alert>以下为独立修改演练，未核户界及设备碰撞，不计入原图。相同选择下原图条件量　'+quantities15(x.drawing_counted)+'</div>':'')
 const btn15=(k,l,css='')=>'<button class="'+css+'" onclick="run15('+i+',\''+k+'\')">'+l+'</button>'
 const xy=x.workbench.budget_paths.map((p,i)=>(p.budget_mm||steps[i].world||[]).map(v=>v.map(Number)))
 let paths=xy.flat()
 let svg=''
 if(paths.length){
   const xs=paths.map(p=>p[0]),ys=paths.map(p=>-p[1]),left=Math.min(...xs),top=Math.min(...ys)
   const w=Math.max(500,Math.max(...xs)-left),h=Math.max(500,Math.max(...ys)-top)
   svg='<svg aria-label="本次图示支路" style="width:100%;height:42vh;background:#101d30;border-radius:10px" viewBox="'+[left-270,top-270,w+540,h+540].join(' ')+'">'+
   steps.map((e,j)=>{
     const a=xy[j],p=a[0]
     if(!p||e.kind==='gap')return ''
     const color=({confirmed:'#5ee7bd',suggested:'#ffbd61'})[e.status]||'#8393a2'
     return '<g id="path15'+j+'" style="cursor:pointer" onclick="goto15('+j+')"><title>'+esc(e.edge)+' · '+esc(e.circuit)+'</title>'+
       (a.length>1?'<polyline stroke="'+color+'" stroke-width="34" fill="none" points="'+a.map(p=>[p[0],-p[1]].join(',')).join(' ')+'"/>':'<circle fill="'+color+'" cx="'+p[0]+'" cy="'+(-p[1])+'" r="64"/>')+
       '<text font-size="140" fill="white" x="'+p[0]+'" y="'+(-p[1]-92)+'">'+(j+1)+'</text></g>'
   }).join('')+'</svg>'
 }
 const filters=['circuit','kind','pipe','status'].map((k,n)=>'<select data-filter="'+k+'" onchange="filter15()"><option value="">全部'+['回路','分量','管材','状态'][n]+'</option>'+
  [...new Set(steps.map(e=>e[k]).filter(Boolean))].map(v=>'<option value="'+esc(v)+'">'+esc(k==='kind'?caption15[v]:k==='status'?status15[v]:v)+'</option>').join('')+'</select>').join('')
 const events=steps.map((e,j)=>'<div id="ev15'+j+'" tabindex="-1" class=row><b>'+(j+1)+'　'+esc(e.circuit)+' · '+esc(e.purpose)+'　'+caption15[e.kind]+'</b>　'+(x.scenario_only&&e.status==='confirmed'?'修改演练':status15[e.status])+
   '　<select data-line="'+j+'"><option value="">随依据</option><option value="hold" '+(old.hold.includes(e.id)?'selected':'')+'>暂缓</option><option value="drop" '+(old.drop.includes(e.id)?'selected':'')+'>排除</option></select>'+
   '<p>'+esc(e.pipe||'不计管')+'　'+n15(e.m)+' m × '+Object.keys(e.wire_m).length+' 芯 '+esc(e.wire)+'　'+esc(e.core||e.laying||'')+
   (e.from_m!=null?'　起止标高 '+esc(e.from_m)+' → '+esc(e.to_m)+' m':'')+'</p>'+
   '<small>'+esc([e.sheet,e.panel,e.edge,e.device].filter(Boolean).join(' · '))+'　'+esc(e.requires.map(v=>x.labels[v]).join(' '))+'</small></div>').join('')
 const delta=Object.entries(x.delta).map(([k,v])=>esc(k)+' '+n15(v)).join('　')
 const circuits=[...new Set(steps.map(e=>e.circuit))]
 const buttons=circuits.map(c=>'<button onclick="circuit15('+steps.findIndex(e=>e.circuit===c)+')">'+esc(c)+'</button>').join('')
 $('house15'+i).innerHTML='<section id=run15><h2>极夜青岚 · 新项目核量　'+mode+'</h2>'+totals+
  '<p>导管按管米，导线按单线米。预留仅作预算。建议不进已核账，整路仍待核。</p>'+
  '<p>结构板顶 '+esc(scope.slab_m??'待核')+'，建筑完成面 '+esc(scope.finish_m??'待核')+' m　·　'+issues.length+' 项需要查看</p>'+
  '<div class=bar>按回路追溯 <button onclick="circuit15(-1)">全部回路</button>'+buttons+'<span id=traceSummary15></span></div>'+
  svg+'<p>预算投影（不含底图） · 青色已选、琥珀色建议、灰色暂缓或排除。点编号查看，留白不连横线。按回路筛选仅影响图和清单，汇总仍为全户。</p>'+
  '<details><summary>待判断与无法计量 · '+issues.length+'</summary>'+issues.map(z=>'<p>'+esc(z)+'</p>').join('')+'</details>'+
  '<details><summary>配电箱与空开 · 各回路核量进度（不代表整路完整）</summary>'+summary+'</details>'+
  '<details><summary>本次选取图示件 '+x.units+' / '+x.figures.length+'　·　逐件复核</summary><p>只勾选确属本户且无用途冲突的定位件。同一图例多种文字时仅核共同图示件，附件、安装与箱内接口另核。与其他设备表不能重复相加。</p>'+deviceRows+'</details>'+
  '<h3>逐项选择本户预算依据</h3><p>未核实请留空。图面和施工解释分开，勾选只代表本次独立试算。预览后才能保存。</p>'+
  '<p>勾选整组即采用该组所列全部范围。多回路可分别选取。换图或换户须重新核对。</p>'+ruleRows15(x)+adjustments15(x)+
  '<label>核对人 <input id=name15 maxlength=80 value="'+esc(old.reviewer)+'"></label> '+btn15('preview','预览本户增减','pri')+
  (check?'<div id=accept15><b>相对已保存　'+(delta||'管线无变化')+'　图示件变化 '+(x.units-x.previous_units)+'</b> '+btn15('save','确认保存本次试算','pri')+btn15('open','放弃预览')+'</div>':
    (x.undo?btn15('undo','撤销上批'):'')+(x.redo?btn15('redo','恢复上批'):'')+btn15('export','导出试算明细'))+
  '<p id=dirty15></p>'+(x.path?'<p>本次导出到 '+esc(x.path)+'</p>':'')+
  '<details><summary>本户试算记录　当前第 '+x.cursor+' / '+x.revisions.length+' 批</summary>'+
  x.revisions.map((r,n)=>'<p>第 '+(n+1)+' 批 · '+esc(r.reviewer)+'　审核 '+r.decisions.length+' 组，暂缓 '+r.hold.length+' 项，排除 '+r.drop.length+' 项　'+esc(r.edits.map(e=>e.reason).join('、'))+'</p>').join('')+'</details>'+
  '<h3>本户分量 · '+steps.length+' 项</h3>'+filters+'<button onclick="hold15()">暂缓筛选项</button><button onclick="next15()">下一处建议</button>'+
  events+'<details><summary>回查原图和推导依据</summary><pre style="white-space:pre-wrap;max-height:320px;overflow:auto">'+esc(JSON.stringify(x.proof,null,1))+'</pre></details></section>'
 sync15()
 $('run15').oninput=e=>{
   if(e.target.dataset.filter)return
   if(e.target.dataset.field)e.target.closest('[data-edit]').querySelector('[data-use]').checked=true
   sync15(e.target)
   if($('accept15'))$('accept15').hidden=true
   $('dirty15').textContent='选择已变化，请重新预览。当前数字仍为上次计算结果。'
 }
 if(!check)attach16($('run15'),x)
 $('run15').scrollIntoView({block:'start'})
}
function goto15(i){
 const el=$('ev15'+i)
 if(!el)return
 el.hidden=false;el.focus();el.scrollIntoView({block:'center'})
 el.animate([{background:'#00867780'},{}],1100)
}
function circuit15(i){
 for(const el of document.querySelectorAll('#run15 [data-filter]'))el.value=el.dataset.filter==='circuit'&&i>=0?view15.events[i].circuit:''
 filter15()
}
function filter15(){
 const items=[...document.querySelectorAll('#run15 [data-filter]')]
 let n=0
 view15.events.forEach((e,i)=>{
   const hide=items.some(x=>x.value&&e[x.dataset.filter]!==x.value)
   $('ev15'+i).hidden=hide
   if($('path15'+i))$('path15'+i).style.opacity=hide?'0.08':'1'
   if(!hide)n++
 })
 $('traceSummary15').textContent='当前显示 '+n+' 项'
}
function hold15(){
 filter15()
 for(const el of document.querySelectorAll('#run15 [data-line]')){
   if(!$('ev15'+el.dataset.line).hidden&&!el.value)el.value='hold'
 }
 $('run15').oninput({target:$('name15')})
}
function next15(){
 const j=view15.events.findIndex((e,i)=>!$('ev15'+i).hidden&&e.status==='suggested'&&!$('ev15'+i).querySelector('select').value&&$('ev15'+i).getBoundingClientRect().top>innerHeight/2)
 goto15(j<0?view15.events.findIndex((e,i)=>e.status==='suggested'&&!$('ev15'+i).hidden):j)
}

function attach16(node,result){
 const actions=document.createElement('div')
 actions.className='bar'
 if(window.openReconcile16){
  const b=document.createElement('button')
  b.textContent='独立对量'
  b.onclick=()=>window.openReconcile16(result)
  actions.appendChild(b)
 }
 node.prepend(actions)
 window.tools16?.(actions,result)
}

let floorView16=null
const groups16=[
 ['basic','户位及图版',['scope']],
 ['schedule','系统行与原线单管',['schedule']],
 ['vertical','楼层与端高',['bottom','ceiling']],
 ['branches','独立分支和局部留白',['arms','bedside','arrival','crossing','laundry']],
 ['reserve','预算预留',['allowance']]
]
function collectFloor16(){
 const choices={}
 for(const el of document.querySelectorAll('#deskFloor16 [data-home16]')){
  const h=floorView16.homes[+el.dataset.home16]
  const read=s=>[...el.querySelectorAll(s)]
  const rules=read('[data-part16]:checked')
  const edits=read('[data-edit]').filter(a=>a.querySelector('[data-use]').checked).map(a=>{
   const edit={id:h.workbench.controls[+a.dataset.edit].id}
   for(const v of a.querySelectorAll('[data-field]'))edit[v.dataset.field]=v.value.trim()
   return edit
  })
  const lines=k=>read('[data-event16]').filter(x=>x.value===k).map(x=>h.events[+x.dataset.event16].id)
  const item={decisions:[...new Set(rules.map(x=>x.dataset.rule16))],rules:rules.map(x=>x.dataset.part16),
              icons:read('[data-icon16]:checked').map(x=>x.dataset.icon16),hold:lines('hold'),drop:lines('drop'),edits}
  const sections=read('[data-section16]').map(x=>({event:h.events[+x.dataset.section16].id,
   cut:x.querySelector('[data-cut16]').value.trim(),join:x.querySelector('[data-join16]').value.trim(),
   reason:x.querySelector('[data-note16]').value.trim()})).filter(x=>x.cut||x.join)
  const before=h.choice
  if(sections.length||before.sections)item.sections=sections
  if(floorView16.preview||Object.keys(item).some(k=>JSON.stringify(item[k])!==JSON.stringify(before[k]??[])))choices[h.instance]=item
 }
 return {choices,reviewer:$('author16').value.trim()}
}
async function floor16(op='open'){
 const node=$('deskFloor16'),old=floorView16
 if(!node||task)return
 if(op==='open'&&$('dirtyFloor16')?.textContent&&!confirm('放弃尚未预览的整层改动？'))return
 const d={token:old?.token}
 if(op==='preview'||op==='save'){
  const data=op==='save'?old.pending16:collectFloor16()
  if(!data.reviewer)return $('author16').focus()
  if(!Object.keys(data.choices).length)return alert('请先选择或修改一个核对项。')
  Object.assign(d,data)
  if(op==='save')d.confirmation=old.confirmation
 }
 const x=await api('estimate_floor_'+op,d)
 if(node!==$('deskFloor16'))return
 if(op==='preview')x.pending16={choices:d.choices,reviewer:d.reviewer}
 window.showFloor16(x)
}
function jumpFloor16(i,j){
 const el=$('event16-'+i+'-'+j)
 if(!el)return
 el.closest('details').open=true
 el.focus()
 el.scrollIntoView({block:'center'})
 el.animate([{background:'#00867780'},{}],1250)
}
function floorMap16(homes){
 const paths=homes.flatMap((h,i)=>h.workbench.budget_paths.flatMap((p,j)=>
   !p.view_mm||p.kind==='gap'?[]:[{i,j,p,pts:p.view_mm.map(([x,y])=>[x,-y])}]))
 if(!paths.length)return '<p>没有取得可定位的预算路径</p>'
 const xy=paths.flatMap(x=>x.pts),xx=xy.map(p=>p[0]),yy=xy.map(p=>p[1])
 const left=Math.min(...xx),top=Math.min(...yy)
 const box=[left-400,top-450,Math.max(...xx)-left+800,Math.max(...yy)-top+900]
 return '<svg style="width:100%;height:45vh;background:#0c1a28" viewBox="'+box.join(' ')+'">'+paths.map(({i,j,p,pts})=>{
   const color=homes[i].mirror?'#95a1bd':p.status==='confirmed'?'#5ee7bd':p.status==='suggested'?'#ffbd61':'#516577'
   const [x,y]=pts[0]
   return '<g style="cursor:pointer" onclick="jumpFloor16('+i+','+j+')"><title>'+esc(homes[i].group.name+' · '+p.edge)+'</title>'+
    (pts.length===1?'<circle cx="'+x+'" cy="'+y+'" r="66" fill="'+color+'"/>':
     '<polyline stroke-width="44" fill="none" stroke="'+color+'" points="'+pts.map(p=>p.join(',')).join(' ')+'"/>')+
    '<text x="'+x+'" y="'+(y-85)+'" fill="white" font-size="140">'+(i+1)+'-'+(j+1)+'</text></g>'
 }).join('')+'</svg><small>预算投影 · 青色已选，琥珀色建议，灰蓝为镜像参考或待核。点击图号看原线。留白及预留不画线。</small>'
}
function homeFloor16(h,i){
 const old=h.choice
 const section=(e,j)=>{
  if(e.kind!=='horizontal')return ''
  const a=old.sections?.find(x=>x.event===e.id)
  return '<details data-section16="'+j+'" '+(a?'open':'')+'><summary>拆分或接续预算路径</summary>'+
   '<p>仅对已选实画段标记材料区间。接续仅限同户、同回路、同规格、无设备的唯一相邻折点。保留原线及总长，清空两项可撤回。</p>'+
   '<label>沿原线起点拆分 m <input size=8 data-cut16 value="'+esc(a?.cut)+'"></label>'+
   '<label>接续至原线号 <input size=9 data-join16 value="'+esc(a?.join)+'"></label>'+
   '<label>依据 <input data-note16 maxlength=160 value="'+esc(a?.reason)+'"></label></details>'
 }
 const lines=h.events.map((e,j)=>'<div tabindex="-1" class=row id="event16-'+i+'-'+j+'"><b>'+(i+1)+'-'+(j+1)+'　'+
  esc([e.panel,e.circuit,e.sheet,e.edge,e.device,caption15[e.kind]].filter(Boolean).join(' · '))+'</b>　'+
  status15[e.status]+' <select data-event16="'+j+'"><option value="">随依据</option><option value="hold" '+(old.hold.includes(e.id)?'selected':'')+'>暂缓</option><option value="drop" '+(old.drop.includes(e.id)?'selected':'')+'>排除</option></select>'+
  '<p>'+esc([e.pipe||'不计管',e.wire,n15(e.m)+' m × '+Object.keys(e.wire_m).length+' 芯',e.core,e.laying,
   e.kind==='vertical'?e.from_m+' → '+e.to_m+' m':''].filter(Boolean).join('　'))+'</p>'+section(e,j)+'</div>').join('')
 const choices=h.workbench.rules.map(r=>'<label class=row><input type=checkbox data-rule16="'+esc(r.name)+'" data-part16="'+esc(r.id)+'" '+(r.selected?'checked':'')+'> '+
   esc([r.level,r.panel,r.circuit,r.device].filter(Boolean).join(' · '))+'　'+esc(h.labels[r.name])+'（'+r.events.length+' 项）</label>').join('')
 const figures=h.figures.map(x=>'<label class=row><input type=checkbox data-icon16="'+esc(x.id)+'" '+(x.amount?'checked':'')+'> '+esc([x.sheet,x.native.at(-1),x.legends.join(' / ')].join(' · '))+'</label>').join('')
 const refs=(h.proof.rows||[]).map(x=>'<p>'+esc([x.sheet,x.h,x.panel,x.label,x.purpose,x.breaker,x.laying].join(' · '))+'</p>').join('')
 return '<details data-home16="'+i+'"><summary><b>'+(i+1)+'　'+esc(h.group.name)+'</b>　'+h.events.filter(e=>e.status==='confirmed').length+'/'+h.events.length+' 项，已选图示 '+h.units+' 件　'+
  (h.mirror?'仅镜像参考':h.scenario_only?'预算演练':'原户条件量')+'</summary><p>'+quantities15(h.counted)+'</p><p>建议补量　'+quantities15(h.suggested)+'</p>'+
  (h.scenario_only?'<p>同一选择下的原图条件量　'+quantities15(h.drawing_counted)+'</p>':'')+
  '<p>'+esc(h.issues.join('。'))+'</p><details><summary>系统行与支路证据</summary>'+refs+
  '<pre style="white-space:pre-wrap;max-height:40vh;overflow:auto">'+esc(JSON.stringify(h.network,null,1))+'</pre></details>'+
  '<h3>本户核对范围</h3>'+choices+adjustments15(h).replaceAll('goto15(','jumpFloor16('+i+',')+
  '<details><summary>逐件核对图例 · '+h.figures.length+' 件</summary>'+figures+'</details>'+lines+'</details>'
}
window.showFloor16=function(x){
 const target=$('deskFloor16')
 if(!target)return
 floorView16=x
 const button=(k,t)=>'<button id="'+k+'Floor16" onclick="floor16(\''+k+'\')">'+t+'</button>'
 const original=x.homes.filter(h=>!h.mirror)
 const grouped=groups16.map(([k,title,names])=>{
  const rules=original.flatMap(h=>h.workbench.rules.filter(r=>names.includes(r.name)))
  return rules.length?'<details class=row><summary><label><input type=checkbox data-group16="'+k+'"> '+title+' · '+rules.length+' 项</label></summary>'+
   [...new Set(rules.map(r=>x.homes[0].labels[r.name]))].map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>':''
 }).join('')
 target.innerHTML='<h2>'+esc(x.selection.building)+' · '+esc(x.selection.floor)+' 层　'+(x.preview?'预览未保存':'已保存第 '+x.cursor+' 批')+'</h2>'+
  '<p>原户 '+original.length+'，镜像参考 '+(x.homes.length-original.length)+'。只合并本次原户已核分量，含已选预算修改。镜像、旧账、未核分量均不叠加。未签发整层工程量。</p>'+
  '<p>'+esc(x.issues.join('。'))+'</p><h3>原户已核分量 · '+x.units+' 件图示设备</h3>'+quantities15(x.counted)+
  '<p>本次状态涉及 '+x.rule_count+' 个适用范围，另有 '+x.adjustments+' 项勾选、例外或调整。</p>'+floorMap16(x.homes)+
  '<h3>按组核对原户 · 不影响镜像</h3><p>展开查看依据，勾选表示采用本组全部所列原户范围。各户可单独调整。未确认时保持留空。</p>'+
  grouped+x.homes.map(homeFloor16).join('')+'<div class=bar><label>核对人 <input id=author16 maxlength=80 value="'+esc(x.choice.reviewer)+'"></label>'+
  button('preview','预览整层增减')+'<span id=acceptFloor16>'+
  (x.preview?'相对已保存　'+quantities15(x.delta)+button('save','确认保存本批')+button('open','放弃预览'):
   (x.undo?button('undo','撤销整批'):'')+(x.redo?button('redo','恢复整批'):'')+button('export','导出整层 Excel 及离线核图'))+'</span></div>'+
  '<p id=dirtyFloor16></p>'+(x.path?'<p>已导出到 '+esc(x.path)+'</p>':'')+
  '<details><summary>操作记录 · 第 '+x.cursor+' / '+x.revisions.length+' 批</summary>'+
  x.revisions.map((r,i)=>'<p>第 '+(i+1)+' 批 · '+esc(r.reviewer)+'　'+Object.values(r.choices).reduce((n,c)=>n+c.edits.length,0)+' 处预算调整</p>').join('')+'</details>'
 function sync(input){
  for(const [k,,names] of groups16){
   const group=target.querySelector('[data-group16="'+k+'"]')
   if(!group)continue
   const parts=[...target.querySelectorAll('[data-part16]')].filter(el=>
    names.includes(el.dataset.rule16)&&!x.homes[+el.closest('[data-home16]').dataset.home16].mirror)
   if(input===group)parts.forEach(el=>el.checked=group.checked)
   group.checked=parts.every(el=>el.checked)
   group.indeterminate=!group.checked&&parts.some(el=>el.checked)
  }
 }
 target.oninput=e=>{
  if(e.target.dataset.field)e.target.closest('[data-edit]').querySelector('[data-use]').checked=true
  if(e.target.closest('[data-part16],[data-group16]'))sync(e.target)
  $('acceptFloor16').hidden=true
  $('dirtyFloor16').textContent='尚有未预览选择，数字仍为上次结果。'
 }
 sync()
 if(!x.preview)attach16(target,x)
 if(x.learning16){
  const warning=document.createElement('p')
  warning.textContent=x.learning16
  target.prepend(warning)
 }
 target.scrollIntoView()
}
