
let placing14=null
function place14(){
 if(!guarded()||draw)return
 const h=homes.find(x=>x.equipment.some(d=>d.uid===deviceId))
 const d=h.equipment.find(d=>d.uid===deviceId),sheet=h.scope.sheet
 const src=parts(d).filter(([s,id,p])=>p&&s===sheet)
 const plane=raw.views.find(v=>v.sheet===sheet)
 if(src.length!==1||!plane||h.mirror&&!plane.mirror)return tip('缺少唯一的动力定位点，无法试摆')
 const p=src[0][2]
 who=h.uid;view=plane;placing14={h,d,p,sheet}
 fit([point(p,h)],1500);paint()
 tip('在本户图上点选试摆位置 · Esc 取消')
}
// The text bands are navigational anchors only. Require the selected panel and
// a unique row containing its token, breaker and purpose. Do not create links.
function rowAnchors(h){
 if(!h||view.kind!=='系统')return []
 const norm=t=>String(t).normalize('NFKC').toUpperCase().replace(/\s/g,'')
 const labels=view.texts.filter(([x,y,t,z,a],i)=>!hide.has(view.text_pens[i]?.layer)&&
  !view.text_pens[i]?.off&&Math.abs(a)<1e-5&&z>0)
 const heads=labels.filter(p=>norm(p[2])===norm(h.scope.panel))
 if(heads.length!==1)return []
 const [left,top]=heads[0]
 return h.circuits.flatMap((c,i)=>{
  if(c.sheet!==view.sheet||!c.breaker||!c.purpose)return []
  const hit=labels.filter(([x,y,t])=>x>left&&y<top&&norm(t)===norm(c.code)).map(([x,y,t,z])=>{
    const row=labels.filter(p=>p[0]>=left&&Math.abs(p[1]-y)<.65*z&&Math.abs(p[0]-x)<z*38)
    const k=row.filter(p=>norm(p[2])===norm(c.breaker)&&p[0]<x)
    const name=row.filter(p=>norm(p[2])===norm(c.purpose)&&p[0]>x)
    if(k.length===1&&name.length===1)return {x:k[0][0],y:-y,z,end:name[0][0],idx:i,code:c.code}
  }).filter(Boolean)
  return hit.length===1?hit:[]
 })
}
function planRows(h){
 if(!h)return ''
 return rowAnchors(h).map(t=>'<rect data-pick="setcode:'+homes.indexOf(h)+':'+t.idx+'" x="'+(t.x-t.z)+'" y="'+(t.y-1.4*t.z)+'" height="'+t.z*2+'" width="'+(t.end-t.x+6*t.z)+'" stroke="#50e3d0" vector-effect="non-scaling-stroke" fill="#50e3d0" fill-opacity="'+(code===t.code?.24:.055)+'"><title>'+E(t.code)+' · 返回对应空开核量</title></rect>').join('')
}
function jumpPlan(){
 const h=owner()
 const c=h?.circuits.find(x=>x.code===code)
 if(!c)return tip('请先在左侧选择配电箱的具体回路')
 gotoPlan(c.sheet)
 if(view.sheet!==c.sheet)return
 const p=rowAnchors(h).find(t=>t.code===c.code)
 if(p){fit([[p.x,p.y],[p.end,p.y]],p.z*8);apply()}
 else tip('本图尚无唯一文字行，请按箱号复核。可由左侧空开返回平面。')
}
function board14(){
 if(!guarded())return
 const hs=homes.filter(x=>!x.mirror)
 panel('<p>以当前原画住户为模板，输入另一层的层号与层高。仅比较材料，不推断实际安装或自动改变竖向。</p>'+
 hs.map((h,i)=>'<label>'+E(h.instance)+'<input id=repeat'+i+' type=checkbox checked></label>').join('')+
 field('目标楼层','newFloor','')+field('层高 m','newHeight','')+'<div id=boardOutput></div>','楼栋方案对比','',btn('查看参考量','boardResult()','pri'))
}
async function boardResult(){
 const hs=homes.filter(x=>!x.mirror)
 const x=await api('building_preview',{homes:hs.map(form),copies:[{source:hs[0].scope.floor,floor:val('newFloor'),height_m:val('newHeight'),include:hs.filter((v,i)=>$('repeat'+i).checked).map(h=>h.uid)}]})
 if(!$('boardOutput'))return
 $('boardOutput').innerHTML=x.floors.map(f=>'<h3>'+E(f.floor+' 层 · '+f.mode)+'</h3>'+Object.entries({...f.totals,...f.reference}).map(([k,v])=>'<div class=pair>'+E(k)+'　<b>'+n(v)+' '+E(x.units[k])+'</b></div>').join('')).join('')
}
function mirrorCompare(){
 const h=owner()
 if(!h||!guarded())return
 const orig=homes.find(x=>x.key===h.key&&!x.mirror),m=homes.find(x=>x.key===h.key&&x.mirror)
 if(!orig||!m)return tip('没有同图对应户')
 const specs=new Set([...Object.keys(orig.totals),...Object.keys(m.totals)])
 const rows=[...specs].map(k=>'<div class=pair>'+E(k)+'<br>'+n(orig.totals[k]||0)+' → '+n(m.totals[k]||0)+'　Δ '+n(Number(m.totals[k]||0)-Number(orig.totals[k]||0))+'</div>').join('')
 panel('<p>原户 → 镜像。镜像仅供独立试算，不汇入整层。下列修改须按安装侧逐项核实，未覆盖任何一侧。</p>'+rows+
 [orig,m].map(x=>'<h3>'+E(x.instance)+' · 历史</h3>'+x.log.map(v=>'<p>'+E(v.edit.reason||label14(v.edit))+'</p>').join('')).join(''),'镜像差异预览')
}
function visibility(value,kind){
 if(kind==='pending')showPending=value
 if(kind==='stroke')lineFactor=Number(value)
 if(kind==='bulb')deviceFactor=Number(value)
 if(kind==='brightness')lum=Number(value)
 render()
}
let showPending=true,lineFactor=1,deviceFactor=1,lum=1
function layerBase(){
 const stamp=JSON.stringify([labelSize,ink,light,space||mode===0,[...hide].sort(),lum])
 if(lastInk?.view===view&&lastInk.stamp===stamp)return lastInk.paths
 const paths=baseInk()
 lastInk={paths,view,stamp}
 return paths
}
function edgeLabel(h,r,edge){
 const ids=new Set(h.materials.filter(m=>m.route===r.id&&m.kind==='水平'&&m.edge===edge).map(m=>m.event))
 if(!ids.size)return '本段尚未计入'
 const source=r.segments.find(s=>s.edge===edge)?.source_edge||edge
 const base=h.prior?.routes.filter(x=>x.sheet===r.sheet&&x.edges.includes(source))
 const methods=[...new Set(h.events.filter(e=>ids.has(e.id)).map(e=>e.basis?.edit?.method||(base?.length===1?base[0].method:r.method)))]
 return methods.map(x=>x||'待核').join(' / ')
}

// View extensions do not change the ledger. All confirmations go through trial_app.
const nightCSS=document.getElementById('night14')
if(nightCSS)document.head.append(nightCSS)
let labelSize=1, lastInk=null, onlyIssues=false, lastVisited=[]
// Only a preview is recoverable in this tab. Never resubmit on reload.
const recoverKey='cad4-review-draft-141'
function draft14(v){
 try{if(v)sessionStorage.setItem(recoverKey,JSON.stringify(v));else sessionStorage.removeItem(recoverKey)}catch{}
}
async function resumePreview(){
 let held
 try{held=JSON.parse(sessionStorage.getItem(recoverKey))}catch{return}
 if(!held)return
 const h=homes.find(x=>x.key===held.key&&x.mirror===held.mirror)
 if(!h)return
 draft14(null)
 if(h.revision_id!==held.revision){
  alert('上次预览后版本已更新。请在修改记录中核对是否已保存，不会自动再次计量。')
  return
 }
 if(!confirm(h.instance+' 有上次未完成的预览，是否重新核对？只恢复预览，不会自动保存。'))return
 homepick(homes.indexOf(h))
 await stage(h,held.edit)
 if(change?.[1].proof!==held.proof){dismiss();alert('来源或预览已变，请重新核对本次修改。')}
}
let precision=6
function textScale(){
 if(!guarded())return
 panel('<p>界面字号</p><input type=range min=12 max=19 value="'+(parseFloat(getComputedStyle($('desk')).fontSize)||14)+'" oninput="desk.scale(this.value,false)">'+
 '<p>底图亮度</p><input type=range min=.35 max=1.6 step=.05 value="'+lum+'" oninput="desk.visibility(this.value,\'brightness\')">'+
 '<p>算量线宽</p><input type=range min=.6 max=2.5 step=.1 value="'+lineFactor+'" oninput="desk.visibility(this.value,\'stroke\')">'+
 '<p>设备标记</p><input type=range min=.6 max=2.5 step=.1 value="'+deviceFactor+'" oninput="desk.visibility(this.value,\'bulb\')">'+
 '<label>显示待核线路<input type=checkbox '+(showPending?'checked':'')+' onchange="desk.visibility(this.checked,\'pending\')"></label>'+
 '<p>Excel 显示小数位 · 不改变计算精度</p><select onchange="desk.precision(Number(this.value))">'+Array.from({length:10},(_,i)=>'<option '+(precision===i?'selected':'')+'>'+i+'</option>').join('')+'</select>'+
 '<p>图纸文字大小</p><input type=range min=70 max=180 step=10 value="'+labelSize*100+'" oninput="desk.scale(this.value,true)">','显示设置')
}
function scale(v,isPlan){
 if(isPlan){labelSize=Number(v)/100;render()}
 else $('desk').style.fontSize=v+'px'
}
function cutInfo(){
 const seg=selectedForCut().segments.find(x=>x.edge===val('cutEdge'))
 const s=val('cutAt').replace(/[%％]$/,'').trim()
 const length=Number(seg.m), meters=val('cutUnit')==='m'
 let percent=Number(s)/(meters?length:100)
 const ok=/^(?:[0-9]+(?:[.][0-9]+)?|[.][0-9]+)$/.test(s)&&(!meters||s===val('cutAt'))&&percent>=0&&percent<=1
 $('cutInfo').textContent=ok?'本段 '+n(length)+' m　前 '+n(length*percent)+' m　后 '+n(length*(1-percent))+' m'+
  (percent===0||percent===1?' · 仅内部折点可用':''):'请填写有效的本段距离或百分比，空白不会拆分'
 return ok?percent:null
}
function selectedForCut(){return pinned?.[1]||selected()}
function riseOptions(g){
 return (g.unlocated||[]).map((a,j)=>{
 const buttons=a.kind==='高差'?(a.local?btn('标明独立升降位置','resolveRise('+j+',-1)'):'请在原记账段定位升降'):
 (g.proposals||[]).filter(p=>!p.allowed).map(p=>btn('扣旧并改按 '+p.name,'resolveRise('+j+','+g.proposals.indexOf(p)+')')).join('')
 return '<p class=mark>原人工量 '+E(a.kind)+' '+n(a.m)+' m · 记在 '+E(a.source)+'，尚未定位</p>'+buttons
 }).join('')
}
function resolveRise(index,i){
 const h=owner(),r=selected(),g=materialGuide(h,r),a=g.unlocated[index],p=g.proposals[i]
 const summary='原人工量 '+E(a.source)+' · '+E(a.edge)+' '+n(a.m)+' m'
 if(i<0)return promptEdit('定位独立升降',summary+field('距该段起点 m','station14','')+
 '<label>与设备竖向独立，已有位置依据<input id=confirmed14 type=checkbox></label>',()=>stage(h,{op:'resolve_rise',mode:'independent',event:a.event,id:r.id,edge:a.edge,station:val('station14'),confirmed:$('confirmed14').checked,reason:val('why')}))
 promptEdit('指定原人工量对应设备端',summary+'<p>先扣除此笔全部管线，再按 '+E(p.name)+' 的实际高度与本段配法重算。不能证明独立端时请返回。</p>'+
 '<label>端部<select id=dir14><option value="">请选择</option><option>进</option><option>出</option></select></label><label>确认对应此端、普通楼板且不重复<input type=checkbox id=confirmed14></label>',
 ()=>stage(h,{op:'resolve_rise',id:r.id,event:a.event,mode:'replace',edge:p.edge,end:p.end,device:p.device,direction:val('dir14'),confirmed:$('confirmed14').checked,normal_floor:true,reason:val('why')}))
}
function suggestions14(h,r,c){
 const items=h.power?.suggestions||[]
 return items.map((a,k)=>{
 if((r&&!(a.ids||[a.id]).includes(r.id))||(c&&a.code!==c))return ''
 return '<div class=vnote><b>'+E(a.code+' · '+a.kind)+'</b><br>'+E(a.reason)+'<br>'+btn('查看依据与差量','powerPreview('+homes.indexOf(h)+','+k+')')+'</div>'
 }).join('')
}
function powerPreview(i,k){
 const h=homes[i],a=h.power.suggestions[k]
 if(h.mirror)return tip('镜像请单独核实')
 const lines=(a.items||[]).map(v=>'<p class=pair>'+E([v.number,v.name,v.device,v.direction,v.edges?.join(' → ')].filter(Boolean).join(' · '))+'<br>'+
 (v.direction?E(v.finish_m+' + '+v.height_m+' − '+v.slab_m)+' = ':'')+n(v.m)+' m</p>').join('')
 promptEdit(E(a.code+' · '+a.kind),'<b>仅作条件建议，未自动计入</b><p>'+E(a.reason)+'</p>'+lines+
 '<p>'+Object.entries(a.delta).map(([s,m])=>E(s)+'　+'+n(m)).join('<br>')+'</p>'+
 '<p>分线须核对每个进出方向。双盒不因同一回路补盒间短接，端子接法另核。存在共管、例外或其他用途时请逐段核查。</p>'+
 ('graphic_review' in a.edit?'<label>存在共用轮廓或多接触，已独立查明这些水平段属于同一空开，不以接触点替代实际端口<input type=checkbox id=faceOK></label>':'')+
 '<label>已按图逐项核实所列线路、独立管线、端口与无重复<input type=checkbox id=powerOK></label>',
 ()=>stage(h,{...a.edit,...($('faceOK')?{graphic_review:$('faceOK').checked}:{}),confirmed:$('powerOK').checked}))
 if($('powerOK')&&$('why')){$('why').value=a.edit.reason;$('why').readOnly=true}
}
function reviewCircuit(h,c){
 let v=h.power?.circuits.find(x=>x.code===c.code)
 if(!v)return ''
 const p=v.coverage
 return '<div class=vnote>'+E(v.complete?'整路已核':'已计部分 · 整路仍待核')+
 (p?'<p>水平实段 '+E(p.covered)+' / '+E(p.segments)+'　端部 '+E(p.measured)+' / '+E(p.ports)+'</p>':'')+
 (v.issues||[]).map(x=>'<small>'+E(x)+'</small>').join('<br>')+'</div>'+
 suggestions14(h,null,c.code)+v.routes.filter(t=>t.relation!=='已归属').map(t=>'<p>'+E(t.relation+' · '+t.reason)+lineBtn(h.routes.find(r=>r.id===t.id))+'</p>').join('')
}
function inspectHover(e){
 const field=$('hover14')
 if(!field)return
 const [type,i,j]=(e.target.closest('[data-pick]')?.dataset.pick||'').split(':')
 const h=homes[i],obj=type==='pick'?h?.routes[j]:type==='device'?h?.equipment[j]:null
 field.textContent=obj&&!space?[h.instance,obj.name,obj.circuit,obj.state,obj.m!=null?n(obj.m)+' m':''].filter(Boolean).join(' · '):''
}
function currentAmount(){
 const h=owner(),r=selected()
 if(!h||!r)return ''
 let part=h.materials.filter(x=>x.route===r.id)
 return '<span>选中 '+E(r.number)+' · '+(part.length?E([...new Set(part.map(x=>x.spec))].map(s=>s+' '+n(part.filter(x=>x.spec===s).reduce((v,x)=>v+Number(x.m),0))).join(' / ')):'尚无已计分量')+'</span>　'
}
function circuitButton(h,c,i){
 const active=h===owner()&&code===c.code
 return '<button class="pick circuit '+(active?'on':'')+'" onclick="desk.setcode('+homes.indexOf(h)+','+i+')"><strong>'+E(c.code)+'</strong>'+E(c.purpose)+
 '<span class="'+(h.materials.some(x=>x.circuit===c.code)?'live':'')+'">'+E(progressLabel(h,c))+'</span></button>'
}
function meter(h){
 const p=h.routes.filter(r=>r.sheet===h.scope.sheet&&!r.drawn)
 const got=p.filter(r=>h.materials.some(x=>x.route===r.id&&x.kind==='水平')).length
 return '<div class=focusbar>含水平量的组 <strong>'+got+' / '+p.length+'</strong></div><progress max="'+Math.max(p.length,1)+'" value="'+got+'"></progress>'+
 '<div class=focusbar>条件图示件 <strong>'+h.count+' / '+h.equipment.length+'</strong></div><progress max="'+Math.max(1,h.equipment.length)+'" value="'+h.count+'"></progress>'
}

function label14(edit){return ({device_move:'设备位置编辑',mount_rule:'安装设置',end_cancel:'取消端部',end_restore:'恢复端部',independent_rise:'独立升降',undo:'撤销',redo:'恢复',jump:'切换历史版本',apply:'确认计量',delete:'移除',sketch:'补画',draft:'保留方案',simulate:'试算',device:'设备对照',merge:'合并',unmerge:'取消合并',connect:'接续',split:'拆分',circuit:'调整回路',reshape:'调整路径'})[edit.op]||'核量调整'}
