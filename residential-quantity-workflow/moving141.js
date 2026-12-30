// The original equipment inventory is never rewritten. The confirmed overlay
// and trial diamonds have separate selections and separate histories.
let moving141=null
const xy141=p=>p?p.map(x=>+x.toFixed(3)).join(', ')+' mm':'待核'
const edit141=(h,id)=>h.device_edits?.[id]
const add141=(h)=>Object.values(h.device_edits||{}).filter(m=>m.added)
function sheet141(h,d){
 if(!d)return h.scope.sheet
 if(edit141(h,d.uid))return edit141(h,d.uid).sheet
 return parts(d).some(([s])=>s===h.scope.sheet)||d.aliases.length!==1?h.scope.sheet:d.aliases[0][0]
}
function refs141(h,d){
 if(!d)return []
 const sheet=sheet141(h,d)
 const keys=new Set([[d.sheet,d.id],...d.aliases].filter(([s])=>s===sheet).map(([s,id])=>id))
 return h.routes.filter(r=>r.sheet===sheet&&r.segments.some(t=>t.contacts.some(c=>c.some(id=>keys.has(id)))))
}
function lines141(h,d){
 const rs=refs141(h,d), ids=new Set(rs.map(r=>r.id))
 return rs.map(r=>'<div class=pair>'+E([r.number,r.circuit||'回路待核',r.state,deferred14(r)?'暂缓':'',r.name].join(' '))+
  ' · '+n(r.m)+' m</div>').join('')+sum(h.materials.filter(x=>ids.has(x.route)))||
  '本平面缺少独立接线依据，不按近邻接入'
}
function moveSummary141(h,a){
 const d=h.equipment.find(d=>d.uid===a.id)
 return '<p>'+E(a.category||d?.name||'设备')+' · '+E(a.start?xy141(a.start)+' → ':'')+E(xy141(a.target))+'</p>'+
  '<p>'+E(a.path==='only'?'线路及原审核量保持，清单调整单列':names141[a.path]+' · 仅调整已绑定的预算路径')+
  ' · '+E(a.room||'房间待核')+' · '+E(a.side||'安装侧待核')+'</p>'+
  (a.mode==='move'||a.mode==='restore'?'<details><summary>调整前关联线路及已有量</summary>'+lines141(h,d)+'</details>':'')
}
function deviceTools141(pool){
 let h=pool.find(h=>h.equipment.some(d=>d.uid===deviceId)||edit141(h,deviceId))
 if(!h)return pool.map(h=>btn('新增设备 · '+h.instance,"move141('new',"+homes.indexOf(h)+")")+
   add141(h).map((m,i)=>btn(m.category+' · '+m.status,"move141('select',"+homes.indexOf(h)+","+i+")",'pick')).join('')).join('')
 const m=edit141(h,deviceId),d=h.equipment.find(x=>x.uid===deviceId)
 return '<div class=vnote><b>'+E(m?.category||d?.category||'设备')+'</b>'+
  (m?'<p>'+E(m.status)+'<br>预算 '+E(xy141(m.to_local_mm))+'<br>'+E([m.room||'房间待核',m.side||'安装侧待核',m.rotation==null?'角度待核':m.rotation+'°'].join(' · '))+'</p>':'')+
  btn('移动设备',"move141('move')",'pri')+btn('沿墙移动',"move141('wall')")+btn('精确偏移',"move141('move')")+
  btn('安装侧 / 旋转 / 类型',"move141('properties')")+(d?btn('修改安装高度',"move141('height')"):'')+
  btn('复制设备',"move141('copy')")+btn('新增设备',"move141('new',"+homes.indexOf(h)+")")+
  btn(m?.excluded?'恢复预算设备':'排除预算设备',m?.excluded?"move141('include')":"move141('exclude')")+
  (m?.original_local_mm?btn('恢复原图位置',"move141('restore')"):'')+
  '<p>预算清单单列，原图审核件数不变。空格查看原图。</p></div>'
}
function markers141(){
 let html=''
 for(const h of (who?[cur()]:homes)){
  if(h.mirror&&!view.mirror)continue
  for(const m of Object.values(h.device_edits||{})){
   if(m.sheet!==view.sheet)continue
   const [x,y]=point(m.to_local_mm,h), i=homes.indexOf(h)
   const action=m.added?'added:'+i+':'+add141(h).indexOf(m):'device:'+i+':'+h.equipment.findIndex(d=>d.uid===m.uid)
   const color=m.excluded?'#87949f':m.pending?'#ffba44':'#5df1ef'
   html+='<g data-pick="'+action+'" transform="translate('+x+' '+y+') rotate('+((h.mirror?1:-1)*(m.rotation||0))+')"><title>'+E(m.category+' · '+m.status)+'</title>'+
    '<rect x="-78" y="-60" width="156" height="120" rx="20" fill="#153444" stroke="'+color+'" stroke-width="18"/><path d="M-40 0H44L16 -30M44 0L16 30" fill="none" stroke="'+color+'" stroke-width="16"/></g>'
  }
 }
 return html
}
const names141={keep:'保持原有折点',orthogonal:'正交重连 · 先竖后横',orthogonal_y:'正交重连 · 先横后竖',
 slide:'移动相邻线段',wall:'沿同一墙面直段',manual:'人工指定折点',only:'只移设备，保留线路待核'}
function move141(action,i,j){
 if(!guarded()||draw||box||dragSelect||linkFrom||splitHere||placing14)return tip('请先完成当前绘图或按 Esc 取消')
 const h=homes[i]||homes.find(h=>h.equipment.some(d=>d.uid===deviceId)||edit141(h,deviceId))
 if(!h)return tip('请先选择设备')
 const fresh=action==='new',d=!fresh&&h.equipment.find(d=>d.uid===deviceId),m=!fresh&&edit141(h,deviceId)
 const sheet=action==='select'?add141(h)[j].sheet:m?.sheet||sheet141(h,d)
 const plane=raw.views.find(v=>v.sheet===sheet&&v.kind==='平面')
 if(!plane||h.mirror&&!plane.mirror)return tip('本户缺少可核实的平面配准')
 if(action==='select'){
  const m=add141(h)[j];who=h.uid;view=plane;deviceId=m.uid;route=code='';only=false;tabV='设备'
  $('desk').classList.remove('right');fit([point(m.to_local_mm,h)],1000);paint();return
 }
 if(action==='height')return mountEdit141(homes.indexOf(h),h.equipment.indexOf(d))
 const ps=d?parts(d).filter(([s,k,p])=>s===plane.sheet&&p):[]
 if(!fresh&&(!d&&!m||d&&(ps.length!==1||d.area!==h.scope.layout)))return tip('缺少本户唯一的平面定位，暂不调整')
 const original=ps[0]?.[2], start=fresh?null:m?.to_local_mm||original
 const frozen=['restore','exclude','include'].includes(action), mode141=['wall','properties'].includes(action)?'move':action
 const fixed=mode141!=='move'||!d, linked=refs141(h,d)
 const path=action==='restore'?'keep':fixed||!linked.length?'only':action==='wall'?'wall':'keep'
 const id=fresh?crypto.randomUUID().replaceAll('-',''):deviceId
 who=h.uid;view=plane;route=code='';only=false;mode=1
 if(start)fit([point(start,h)],2000)
 paint(!start)
 const opts=(title,id,xs,current)=>'<label>'+title+'<select id="'+id+'">'+optsV(xs,current)+'</select></label>'
 const title={move:'移动设备',restore:'恢复原图位置',copy:'复制设备',new:'新增设备',include:'恢复预算设备',exclude:'排除预算设备'}[mode141]
 const rows='<p>'+E(h.instance)+' · '+E(d?.name||m?.category||'新增预算设备')+'</p>'+
  (sheet!==h.scope.sheet?'<p>非动力平面，仅核对几何，不计入材料。</p>':'')+
  (original?'<div>原图 '+E(xy141(original))+'</div>':'')+(start?'<div>当前 '+E(xy141(start))+'</div>':'')+
  (frozen?'':('<p>直接点图或拖到新位置，也可输入偏移。Esc 取消。</p>'+
   opts('捕捉','snap141',[['free','自由'],['wall','墙面'],['corner','墙角 / 端点'],['device','预算设备'],['horizontal','水平'],['vertical','垂直']],action==='wall'?'wall':'free')+
   (start?field('向右偏移 mm','dx141','0')+field('向上偏移 mm','dy141','0'):'')))+
  '<div class=vnote id="result141"></div>'+
  (fixed?'':opts('预算线路','route141',Object.entries(names141),path)+
   '<div id="manual141" hidden>先选设备新位置，再从该点向线路内部依次选折点。'+btn('添加折点',"move141Point()")+btn('全部重选',"move141Reset()")+'</div>')+
  (frozen?'':field('设备类型','cat141',m?.category||d?.category||'普通五孔')+
    field('房间（可留空）','room141','')+opts('安装侧','side141',['','原侧','另一侧','左侧','右侧'].map(x=>[x,x||'待核']),'')+
    field('旋转 °','rotation141',m?.rotation??''))+
  (start?'<label><input type=checkbox id=moveLevels>已核对新位置安装侧、板顶与完成面，原依据仍适用</label><small>跨墙或标高改变时，请只移设备，保留线路待核。</small>':'')+
  '<p>只改预算位置和已确认线路。新增、复制、排除与类型修改仅记入预算清单，原审核计件不变。</p>'+
  (d?'<details open><summary>本平面关联线路 '+linked.length+' 条</summary>'+lines141(h,d)+'</details>':'')
 const session={h,plane,start,mode:mode141,target:action==='restore'?original:start,via:[],addPoint:false}
 promptEdit(title,rows,async()=>{
   if(!validMove141())throw Error('本次选点已过期，请重选设备')
   const {target,via}=session
   if(!target||target.some(n=>!Number.isFinite(n)))throw Error('请先在图中选点或填写有效偏移')
   const a={op:'device_move',id,mode:mode141,home:h.uid,sheet:plane.sheet,start,target,confirmed:true,reason:val('why'),
            levels_confirmed:!!$('moveLevels')?.checked,registration:[plane.frame,plane.origin,plane.scale,h.mirror?plane.mirror.offset:null],path:fixed?path:val('route141')}
   if(!frozen){
    a.category=val('cat141')
    if(val('side141'))a.side=val('side141')
    if(val('room141'))a.room=val('room141')
    if(val('rotation141')){
     a.rotation=Number(val('rotation141'))
     if(!Number.isFinite(a.rotation))throw Error('请填写有效角度')
    }
   }
   if(a.mode==='copy')a.new_id=crypto.randomUUID().replaceAll('-','')
   if(a.path==='manual')a.via=via
   await stage(h,a)
   moving141=null;render()
 })
 moving141=session
 if($('dx141'))for(const id of ['dx141','dy141'])$(id).oninput=()=>{
   const dx=Number(val('dx141')),dy=Number(val('dy141'))
   session.target=val('dx141')&&val('dy141')&&Number.isFinite(dx)&&Number.isFinite(dy)?
    [start[0]+(h.mirror?-dx:dx),start[1]+dy]:null
   showMove141()
 }
 if($('route141'))$('route141').onchange=()=>{move141Reset();showMove141()}
 showMove141()
}
function move141Point(){if(validMove141()){moving141.addPoint=true;tip('点选折点，按顺序可添加多个')}}
function move141Reset(){if(validMove141()){moving141.addPoint=false;moving141.via=[];showMove141()}}
function validMove141(){
 return moving141&&$('edit')?.open&&$('result141')&&moving141.h===cur()&&moving141.plane===view
}
function showMove141(){
 const {h,start,target,via}=moving141
 if($('manual141'))$('manual141').hidden=val('route141')!=='manual'
 $('result141').textContent='新位置 '+xy141(target)+(target&&start?' · 移动 '+Math.hypot(...start.map((v,i)=>v-target[i])).toFixed(2)+' mm':'')+(via.length?' · 已选 '+via.length+' 个折点':'')
 $('ghost141')?.remove()
 if(!target||space||mode===0)return
 const [x,y]=point(target,h),ps=[start,target,...via].filter(Boolean)
 $('cad').insertAdjacentHTML('beforeend','<g id="ghost141" pointer-events="none"><polyline points="'+pstr(ps,h)+'" stroke="#ffdf7e" fill="none" stroke-dasharray="36 20" stroke-width="14"/><circle cx="'+x+'" cy="'+y+'" r="65" fill="#ffdf7e" stroke="#19334a" stroke-width="12"/></g>')
}
function snapMove141(q){
 const {h,start}=moving141, kind=val('snap141')
 if(kind==='free')return q
 if(kind==='horizontal'||kind==='vertical'){
  if(!start)return null
  return kind==='horizontal'?[q[0],start[1]]:[start[0],q[1]]
 }
 let best=null,min=18/$('cad').getScreenCTM().a
 const meet=p=>{if(!p)return;const d=Math.hypot(...q.map((x,i)=>p[i]-x));if(d<min){min=d;best=p}}
 if(kind==='device'){
  for(const d of h.equipment)if(d.area===h.scope.layout)for(const [s,k,p] of parts(d))if(s===view.sheet)meet(edit141(h,d.uid)?.to_local_mm||p)
  for(const m of add141(h))meet(m.to_local_mm)
 }else for(const [i,ps] of view.strokes.entries()){
  if(!['建筑参照/A-WALL','A-WALL'].includes(view.layers[i])||hide.has(view.layers[i])||view.pens[i]?.off)continue
  for(let j=1;j<ps.length;j++){
   const a=ps[j-1],b=ps[j]
   if(kind==='corner'){meet(a);meet(b);continue}
   const u=b[0]-a[0],v=b[1]-a[1],l=u*u+v*v
   if(!l)continue
   const t=Math.max(0,Math.min(1,((q[0]-a[0])*u+(q[1]-a[1])*v)/l))
   meet([a[0]+t*u,a[1]+t*v])
  }
 }
 return best
}
function bindMove141(svg){
 let drag=null,last=null
 function update(e,final){
  if(!validMove141())return
  const s=moving141,p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse())
  const q=snapMove141(orig(p.x,p.y,s.h))
  if(!q){if(final)tip('捕捉范围内没有有效对象，请靠近后重试');return}
  if(s.addPoint){if(final)s.via.push(q)}
  else{
   s.target=q
   if($('dx141')){
    $('dx141').value=(s.h.mirror?-1:1)*(q[0]-s.start[0])
    $('dy141').value=q[1]-s.start[1]
   }
  }
  showMove141()
 }
 svg.addEventListener('pointerdown',e=>{
  if(validMove141()&&$('snap141')&&!space&&mode!==0&&e.button===0){
   drag=e.pointerId;svg.setPointerCapture(drag);e.stopImmediatePropagation();return
  }
  if(space||mode===0||draw||box||dragSelect||linkFrom||splitHere||placing14||$('edit').open)return
  const pick=document.elementsFromPoint(e.clientX,e.clientY).map(t=>t.closest('[data-pick]')?.dataset.pick).find(k=>k?.startsWith('device:')||k?.startsWith('added:'))
  if(!pick)return
  const [kind,i,j]=pick.split(':'),now=performance.now(),again=last&&last.key===pick&&now-last.time<450
  last={key:pick,time:now}
  e.stopImmediatePropagation()
  if(kind==='added')move141('select',+i,+j);else device(+i,+j)
  if(e.button===2||again)move141('move')
 },true)
 svg.addEventListener('pointermove',e=>{if(drag===e.pointerId){e.stopImmediatePropagation();update(e,false)}},true)
 svg.addEventListener('pointerup',e=>{if(drag===e.pointerId){drag=null;e.stopImmediatePropagation();update(e,true)}},true)
 svg.addEventListener('pointercancel',()=>drag=null,true)
}
document.addEventListener('keydown',e=>{
 if(e.code==='Escape'&&validMove141()){e.stopImmediatePropagation();e.preventDefault();moving141=null;dismiss();tip('已取消移动')}
},true)
