// Views contain stable references only. Quantities always come from the replayed home.
let prefs161={},pending161=Promise.resolve(),ready161=false
async function readPrefs161(){
 if(ready161)return
 prefs161=await send({action:'preferences161'})
 pro161=prefs161.pro===true
 digits161=[2,3,4,5,6].includes(prefs161.digits)?prefs161.digits:3
 quickOn161=prefs161.quick!==false
 ready161=true
}
function mem161(k,v){
 if(v!==undefined){
  prefs161[k]=v
  pending161=pending161.then(()=>send({action:'preferences161',view:prefs161})).catch(()=>{if($('desk'))tip('偏好未保存，不影响材料账')})
 }
 return prefs161[k]
}
let pro161=!!mem161('pro'),digits161=mem161('digits')??3,quickOn161=mem161('quick')??true
let focus161=null,select161=null,roomPick161=null,queue161=[]
const sheetKey161=h=>[h.key,h.uid,h.scope.snapshot].join('.')
const mat161=(m,d=2)=>Number(m).toFixed(pro161?6:d)
const roomAt161=(h,p)=>{
 if(!p)return ''
 const labels=h.rooms||[],a=labels.map((r,i)=>[i,Math.hypot(p[0]-r.local[0],p[1]-r.local[1])]).sort((a,b)=>a[1]-b[1])
 return a.length?labels[a[0][0]].value:''
}
function alias161(h,r){
 if(pro161||!h)return r.name
 const key=r.circuit||r.offer?.circuit||'待分'
 const names=h.equipment.filter(d=>parts(d).some(([s,id])=>s===r.sheet&&r.contacts.includes(id))).map(d=>d.legend||d.model||d.category)
 const pt=r.segments[0]?.local[0],room=roomAt161(h,pt)
 return key+'-'+r.number+' '+(room?'近'+room+' · ':'')+(names.length?names.join(' ↔ '):'线路待定位')
}
function progress161(h,c){
 const a=h.routes.filter(r=>r.circuit===c.code),ms=h.materials.filter(m=>m.circuit===c.code)
 const count=k=>new Set(ms.filter(x=>x.kind===k).map(x=>x.event)).size
 return (ms.length?'部分计量':a.length?'已识别':'未识别')+' · '+new Set(ms.map(x=>x.route).filter(Boolean)).size+'组 · 水平'+count('水平')+'段 / 竖向'+count('竖向')+'项'
}
function guidance161(h,r){
 const o=r?.offer
 return o&&r.missing&&!h.mirror&&!deferred14(r)&&(!r.proposed||r.proposed===o.circuit)&&h.circuits.filter(c=>c.code===o.circuit).length===1?o:null
}
async function quick161(advance=false){
 const h=owner(),r=selected(),o=guidance161(h,r)
 if(!idleSafe()||!r||task)return
 if(!o)return tip('没有唯一已核依据。请指定回路或先核实材料。')
 await stage(h,{op:'apply',code:o.circuit,id:r.id,reason:o.authority})
 goNext=advance
}
async function immediate161(i,f){
 const h=homes[i]
 if(!idleSafe()||savingEdit||!h||task)return
 const req={...form(h),edit:{op:f?'redo':'undo'}}
 const p=await api('preview_change',req)
 change=[h,{...req,proof:p.proof}]
 await commitEdit()
 if(!change)tip((f?'已重做':'已撤销')+' · '+(Object.entries(p.delta).map(([k,v])=>k+' '+mat161(v,3)).join(' / ')||'材料量不变')+' · 已自动保存')
}
function precision161(){
 modal('<h2>核图偏好</h2><p>显示取舍不改变计算精度。材料汇总通常显示两位，专业模式保留六位。</p>'+
 '<label>线路与差额<select onchange="desk.digits161(+this.value)">'+optsV([2,3,4,5,6].map(x=>[x,x+' 位']),digits161)+'</select></label>'+
 '<label>快捷工具及算式<input type=checkbox '+(quickOn161?'checked':'')+' onchange="desk.float161(this.checked)"></label>'+
 '<p>点击图线或设备查看常用动作。方向键切换，Enter 查看补量差额，Esc 关闭，空格对照，F 适应，Ctrl+Z 撤销和 Ctrl+Y 重做。</p>'+btn('文字及 Excel 格式','textScale()'))
}
function scoped161(h){
 return focus161?.uid===h.uid?h.routes.filter(r=>focus161.ids.includes(r.id)):[]
}
function cycle161(dir){
 if(!idleSafe())return
 const rows=queue161.map(id=>homes.flatMap(h=>h.routes).find(r=>r.id===id)).filter(Boolean)
 const usable=rows.filter(r=>needsCheck(homes.find(h=>h.routes.includes(r)),r))
 if(!usable.length){if(queue161.length)return tip('本组已处理，请重新查漏');return step(dir)}
 const index=rows.indexOf(selected())
 for(let j=1;j<=rows.length;j++){
  const r=rows[(index+j*dir+rows.length)%rows.length]
  if(usable.includes(r)){desk.findId(r.id);return}
 }
}
function issue161(range='',kind=''){
 const h=owner(),c=code||selected()?.offer?.circuit
 if(!range)range=focus161&&focus161.uid===h?.uid?'选区':c?'回路':h?'住户':'楼层'
 let pool=range==='全部图纸'||range==='楼层'?homes.filter(x=>!x.mirror):h?[h]:[]
 const classes=['全部问题','明确漏算','建议补量','需工程确认','资料不足','未解析对象','技术诊断']
 let groups=classes.map(()=>[]),ids=[]
 for(const a of pool){
  for(const r of a.routes){
   if(range==='回路'&&(!c||(r.circuit||r.offer?.circuit)!==c)||range==='选区'&&!scoped161(a).includes(r))continue
   if(!needsCheck(a,r))continue
   const k=guidance161(a,r)?1:r.missing?2:r.circuit?3:4
   if(!kind||kind===classes[k]){
    groups[k].push(btn(alias161(a,r)+' · '+r.state,'seek161('+ids.length+')','pick'))
    ids.push(r.id)
   }
  }
 }
 if(!kind||kind===classes[3])for(const h1 of pool){
  const subset=h1.routes.filter(r=>range==='回路'?c&&(r.circuit||r.offer?.circuit)===c:range==='选区'?scoped161(h1).includes(r):true)
  for(const [j,d] of h1.equipment.entries()){
   if(!d.pending||d.excluded||h1.device_edits?.[d.uid]?.excluded)continue
   if(range==='选区'&&!focus161?.devices.includes(d.uid))continue
   if(range==='回路'&&!parts(d).some(([sheet,id])=>subset.some(r=>r.sheet===sheet&&r.contacts.includes(id))))continue
   groups[3].push(btn(h1.instance+' · '+d.name+' · 设备待核','pending161('+homes.indexOf(h1)+','+j+')','pick'))
  }
 }
 const v=raw.views.filter(v=>range==='全部图纸'||v.sheet===view.sheet)
 groups[5]=v.map(v=>'<p>'+E(v.sheet)+' · '+E(JSON.stringify(v.unresolved??v.skipped??'原图解析未覆盖范围仍须人工复查').slice(0,300))+'</p>')
 groups[6]=[btn('复查动力原图与映射','audit()')+'<p>原图诊断独立于选区。未识别的设备、端口、预留和供电关系仍待核。</p>']
 queue161=ids
 const pick=(id,opts,value)=>'<select id="'+id+'" onchange="desk.filter161()">'+optsV(opts.map(x=>[x,x]),value)+'</select>'
 modal('<h2>连续核量 · '+ids.length+' 处线路</h2>'+pick('range161',['回路','选区','住户','楼层','全部图纸'],range)+pick('kind161',classes,kind||classes[0])+
 '<p>选区使用已选房间或框。楼层只汇原户。图面未解析和设备问题单列，空清单不代表已算完。</p>'+groups.map((a,i)=>i&&(!kind||kind===classes[i])?'<details '+(i<5?'open':'')+'><summary>'+classes[i]+' · '+a.length+'</summary>'+a.join('')+'</details>':'').join(''))
}
function rectangle161(a,b){
 const x=Math.min(a[0],b[0]),y=Math.min(a[1],b[1]),w=Math.abs(a[0]-b[0]),h=Math.abs(a[1]-b[1])
 function inside([u,v]){return u>=x&&u<=x+w&&v>=y&&v<=y+h}
 function cuts([u,v],[m,n]){
  let low=0,high=1
  for(const [p,d,l,r] of [[u,m-u,x,x+w],[v,n-v,y,y+h]]){
   if(!d){if(p<l||p>r)return false;continue}
   const i=(l-p)/d,j=(r-p)/d
   low=Math.max(low,Math.min(i,j));high=Math.min(high,Math.max(i,j))
  }
  return low<=high
 }
 return {inside,cuts,x,y,w,h}
}
function hit161(h,a,b,type,cross){
 const rect=rectangle161(a,b)
 const lines=[],devices=[],labels=[]
 if(type!=='设备')for(const r of h.routes){
  if(r.sheet!==view.sheet||only&&code!==r.circuit)continue
  const ls=r.segments.map(s=>s.local.map(p=>point(p,h)))
  if(!ls.length||r.segments.some(s=>{const l=view.lines.find(q=>q.id===s.id);return l&&(l.pen?.off||hide.has(l.layer))}))continue
  if(cross?ls.some(ps=>ps.some((p,i)=>i&&rect.cuts(ps[i-1],p))):ls.every(ps=>ps.length&&ps.every(rect.inside)))lines.push(r)
 }
 if(type!=='线路')for(const d of h.equipment){
  const moved=h.device_edits?.[d.uid],pt=parts(d).find(([s,id,p])=>s===view.sheet&&p)?.[2]
  if(pt&&rect.inside(point(moved?.to_local_mm||pt,h)))devices.push(d)
 }
 for(const room of h.rooms||[])if(rect.inside(point(room.local,h)))labels.push(room.value)
 return {lines,devices,labels,rect}
}
function zone161(){
 if(!cur())return tip('请先在上方选择一户，镜像与原户独立核对')
 modal('<h2>房间与框选</h2><p>房名来自图纸，文字附近仅供定位。先放大，再按实际墙面框定或修正范围。左向右全含，右向左交叉。可圈入多个房间。</p>'+
 '<select id="pick161">'+['全部','设备','线路'].map(x=>'<option>'+x+'</option>').join('')+'</select>'+btn('开始框选','box161(-1)','pri')+
 (cur().rooms||[]).map((r,i)=>'<div class=pair>'+btn(r.value+' · 定位并画范围','box161('+i+')')+(mem161(sheetKey161(cur())+i)?btn('上次范围','saved161('+i+')'):'')+'</div>').join(''))
}
function box161(i){
 select161=$('pick161').value;dismiss()
 roomPick161=i
 if(i>=0){const h=cur();if(view.kind!=='平面')desk.power();fit([point(h.rooms[i].local,h)],3000);apply()}
 dragSelect=true;box=false;only=false;filter='';multi.clear();paint();tip('左向右全含 · 右向左交叉')
}
function boxMove161(a,b,finish){
 const h=cur()
 if(!h)return
 const {lines,devices,labels,rect}=hit161(h,a,b,select161,a[0]>b[0])
 $('legend').textContent=(a[0]>b[0]?'交叉':'全含')+' · 线路 '+lines.length+' · 设备 '+devices.length+' · '+labels.join('、')
 $('brush161')?.remove()
 $('cad').insertAdjacentHTML('beforeend','<rect id="brush161" x="'+rect.x+'" y="'+rect.y+'" width="'+rect.w+'" height="'+rect.h+'" fill="#27d6c733" stroke="#2de3cb" vector-effect="non-scaling-stroke"/>')
 if(!finish)return
 dragSelect=false;select161=null
 if(roomPick161>=0&&roomPick161!==null){
  if(!rect.inside(point(h.rooms[roomPick161].local,h)))return tip('未包含选中房名，请核对范围')
  mem161(sheetKey161(h)+roomPick161,[a,b,view.sheet])
 }
 roomPick161=null
 focus161={uid:h.uid,ids:lines.map(r=>r.id),devices:devices.map(d=>d.uid),labels,a,b,sheet:view.sheet}
 multi=new Set(focus161.ids)
 room161()
}
function room161(){
 const h=cur(),q=focus161
 if(!h||h.uid!==q?.uid)return zone161()
 const rows=scoped161(h),ds=h.equipment.filter(d=>q.devices.includes(d.uid)),m=h.materials.filter(x=>q.ids.includes(x.route))
 const crossing=rows.filter(r=>r.segments.some(s=>s.local.some(p=>!rectangle161(q.a,q.b).inside(point(p,h)))))
 const kinds=['插座','开关','灯'].map(k=>k+' '+ds.filter(d=>(d.category.includes(k)||k==='插座'&&d.category.includes('五孔'))&&d.conditional&&!h.device_edits?.[d.uid]?.excluded).length)
 modal('<h2>'+E(q.labels.join('、')||'选区')+' · '+rows.length+' 线 / '+ds.length+' 设备</h2>'+
 '<p>按设备点统计条件件 · '+kinds.join('　')+'。按选中整线取材料，跨界 '+crossing.length+' 条，跨房间不可相加。</p>'+sum(m)+
 '<p>其中竖向</p>'+sum(m.filter(x=>x.kind==='竖向'))+'<p>线路待核 '+rows.filter(r=>needsCheck(h,r)).length+' · 设备待核 '+ds.filter(d=>d.pending).length+'</p>'+
 btn('查漏',"issue161('选区')")+btn('改水平规格','marked161()')+btn('指定回路',"batch161('circuit')")+btn('排除量',"batch161('remove_quantity')")+btn('批量确认核对',"batch161('note')")+btn('统一设备高度',"batch161('batch_mount')")+btn('调整范围','zone161()')+
 '<p>批量操作须同户同类，核对备注不增加材料。</p>'+rows.map(lineBtn).join('')+ds.map(d=>btn(d.name,'device('+homes.indexOf(h)+','+h.equipment.indexOf(d)+')')).join(''))
}
function grouped161(op){
 const h=cur(),rows=scoped161(h),ids=focus161.devices,m=h.mount_sheet[ids[0]]?.rule
 if(op==='batch_mount'){
  if(!ids.length)return tip('请先选设备')
  return promptEdit('同类设备高度 · '+ids.length+' 件',field('高度 m','ht161',m?.height_m||'')+select141('安装基点','pt161',['底边','中心','顶边','接线点'].map(x=>[x,x]),m?.point)+select141('标高基准','dt161',['完成面','结构面'].map(x=>[x,x]),m?.datum),()=>stage(h,{op,id:ids[0],ids,confirmed:true,height:val('ht161'),point:val('pt161'),datum:val('dt161'),reason:val('why')}))
 }
 if(!rows.length)return tip('请先选择同户线路')
 promptEdit('核对选中 '+rows.length+' 条 · '+({circuit:'指定回路',note:'仅记复核意见',remove_quantity:'排除已计量'})[op],
 (op==='circuit'?pickCode(h,''):'')+rows.map(r=>'<p>'+E(alias161(h,r))+'</p>').join(''),()=>{
 const reason=val('why')
 if(op==='circuit'&&!val('breaker'))return tip('请选择回路')
 return stage(h,{op:'group161',reason,items:rows.map(r=>({op,id:r.id,reason,...(op==='circuit'?{confirmed:true,code:val('breaker')}:op==='note'?{status:'备注',name:r.name,code:r.circuit||''}:{})}))})
 })
}
function floating161(e,fn,i,j){
 if(!quickOn161||!idleSafe()||!['pick','device'].includes(fn))return
 const h=homes[i],r=selected(),d=h.equipment[j],node=document.createElement('div')
 node.className='popover'
 if(fn==='pick'&&r){
  const items=h.materials.filter(m=>m.route===r.id)
  node.innerHTML='<b>'+E(alias161(h,r))+'</b><br>图示水平 '+(r.m==null?'待核':n(r.m)+' m')+' · 竖向 / 升降 / 预留见分项<br>'+
   E(items.map(m=>m.kind+' '+m.spec+' '+(m.core||'')+' = '+n(m.m)+m.unit).join('；')||'无已计分量')+
   '<div>'+(guidance161(h,r)?btn('推荐差额','quick161()','pri'):'')+btn('改规格','amount()')+btn('指定回路','assign()')+btn('接续',"take('接续')")+btn('拆分','splitPick()')+btn('合并','mergePick()')+btn('排除',"decision('remove_quantity')")+btn('算式','page(0)')+'</div>'
 }else if(fn==='device'&&d?.uid===deviceId){
  node.innerHTML='<b>'+E(d.name)+'</b> '+E(d.mount.join(' ')||'安装待核')+'<br>'+btn('移动',"move141('move')")+btn('高度与安装','mountEdit141('+i+','+j+')')+btn('设备明细','page(2)')
 }else return
 $('desk').append(node)
 node.style.left=Math.max(5,e.clientX+node.offsetWidth+24<innerWidth?e.clientX+14:e.clientX-node.offsetWidth-12)+'px'
 node.style.top=Math.max(5,Math.min(innerHeight-node.offsetHeight-6,e.clientY+14))+'px'
 node.onclick=()=>node.remove()
}
function scope161(){
 const h=owner(),r=selected()
 modal('<h2>导出已保存的条件分量</h2><p>包含确认后的人工补量。未核数值、建议及比较草稿不进合计。整层排除镜像，选线仅含归属所选线路的事件，回路导出另含该回路独立事件。</p>'+
 '<p>当前 Excel 显示 '+precision+' 位 · '+btn('设置精度','textScale()')+'</p>'+
 btn('整层原户 · 完整包',"send161('floor')",'pri')+
 (h?btn('当前户 '+h.instance,"send161('home')"):'')+(r?btn('当前线路',"send161('line')"):'')+
 (code&&h?btn('当前回路选线 '+code,"send161('circuit')"):'')+
 (h&&scoped161(h).length?btn('房间 / 框选 '+scoped161(h).length+' 条',"send161('room')"):'')+
 (h?'<details><summary>自定义线路</summary>'+h.routes.map((r,i)=>'<label><input class="chosen161" value="'+i+'" type=checkbox>'+E(alias161(h,r))+'</label>').join('')+btn('导出勾选项',"send161('chosen')")+'</details>':''))
}
async function send161(which){
 const h=owner(),trigger=which==='floor'?homes.filter(x=>!x.mirror):[h]
 const chosen=which==='chosen'?[...document.querySelectorAll('.chosen161:checked')].map(x=>h.routes[+x.value]):which==='line'?[selected()]:which==='circuit'?h.routes.filter(r=>r.circuit===code):which==='room'?scoped161(h):null
 if(chosen&&!chosen.length)return tip('请先选择线路')
 edition=await api('review_export',{homes:trigger.map(form),decimals:precision,named161:true,...(which==='circuit'?{circuit161:code}:{}),...(chosen?{lines161:chosen.map(r=>r.id)}:{})})
 modal('<h2>本次已导出</h2><p style="overflow-wrap:anywhere">'+E(edition.path)+'</p>'+btn('打开本次目录','exportDir()','pri'))
}
document.addEventListener('keydown',e=>{
 if(!$('desk')||document.querySelector('dialog[open]')||!$('busy').hidden||e.ctrlKey||e.altKey||e.metaKey||e.repeat||e.isComposing||e.target.isContentEditable||/INPUT|SELECT|TEXTAREA/.test(e.target.tagName)||!idleSafe())return
 if(e.key==='Enter'&&e.target.tagName!=='BUTTON'&&selected()){e.preventDefault();quick161(true)}
 if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();cycle161(e.key==='ArrowLeft'?-1:1)}
})
function history161(){
 const id=mem161('last')
 if(!homes.some(h=>h.routes.some(r=>r.id===id)))return tip('本项目还没有对应位置')
 desk.findId(id)
}
function start161(){
 focus161=null;queue161=[];select161=null
 const size=mem161('height')
 if(size)$('desk').style.setProperty('--ledger',Math.min(size,innerHeight*.54)+'px')
 if(!pro161&&!mem161('welcome')){
  tip('先选住户，再点回路或查漏。黄色表示部分计量，点图线查看已有量及待核事项。')
  mem161('welcome',true)
 }
}
const actions161={pending161(i,j){dismiss();device(i,j)},scope161,send161,precision161,box161,zone161,room161,quick161,issue161,history161,batch161:grouped161,
 marked161(){const h=cur(),rows=scoped161(h);if(!rows.length)return tip('请先选线');dismiss();multi=new Set(rows.map(r=>r.id));desk.findId(rows[0].id);amount('marked')},
 saved161(i){const [a,b,s]=mem161(sheetKey161(cur())+i);dismiss();if(s!==view.sheet)gotoPlan(s);roomPick161=i;select161='全部';boxMove161(a,b,true)},
 toggle161(){pro161=!pro161;mem161('pro',pro161);paint()},
 digits161(d){digits161=d;mem161('digits',d);paint()},float161(v){quickOn161=v;mem161('quick',v)},
 filter161(){issue161(val('range161'),val('kind161')==='全部问题'?'':val('kind161'))},
 seek161(i){dismiss();desk.findId(queue161[i])},cycle161,
 hold161(){const h=owner(),r=selected();if(idleSafe()&&r)return stage(h,{op:'note',id:r.id,name:r.name,code:r.circuit||'',reason:'连续核量暂缓',status:'暂缓'}).then(()=>{goNext=true})},
 ledger161(i){if(i===6)return desk.tab('回路');if(i===7)return desk.tab('概览');page(i)}
}
