// New surveys only. The established reviewed project remains a separate workspace.
let view15=null, group15=null
const n15=x=>Number(x).toFixed(6)
function offer15(a){
 return (a.groups||[]).map((g,i)=>g.feed?'<article><b>'+esc(g.name)+'</b>　<button class=pri onclick="run15('+i+')">支路试算 · 看建议与差额</button><p>从本次图纸重新核对户箱、下游、安装和逐芯预留。只选户位不会确认数量。与下方图示件调查分账，不可相加。</p><div id="house15'+i+'"></div></article>':'').join('')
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
