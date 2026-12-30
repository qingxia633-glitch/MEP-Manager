// Budget elevations are admitted by replay. Local estimates never supply quantities.
function mountLabel141(s){
 return [s?.point||'基点待核',s?.datum||'参照面待核',s?.height_m==null?'高度待核':n(s.height_m)+' m',s?.source||'',s?.reason||''].filter(Boolean).join(' · ')
}
function mountTools141(h,d){
 const s=h.mount_sheet?.[d.uid]
 if(!s)return ''
 return '<div class=vnote>'+E(mountLabel141(s.rule))+btn('安装高度设置','mountEdit141('+homes.indexOf(h)+','+h.equipment.indexOf(d)+')')+'</div>'
}
function select141(title,id,items,value=''){
 return '<label>'+E(title)+'<select id="'+id+'">'+optsV(items,value)+'</select></label>'
}
function mountEdit141(i,j){
 const h=homes[i],d=h.equipment[j],s=h.mount_sheet?.[d.uid]
 if(!s)return tip('请重新打开本户设备')
 const m=s.rule,group=s.group||[],modes=[['single','此设备 · 单独调整']]
 if(group.includes(d.uid))modes.push(['default','同类缺省 · 仅 '+group.length+' 件缺值设备'])
 if(h.mount_rules?.[d.uid])modes.push(['reset','恢复图纸依据'])
 const aliases=[[d.sheet,d.id],...d.aliases].filter(x=>x[0]===h.scope.sheet).map(x=>x[1])
 const affected=h.events.filter(x=>x.kind==='vertical'&&aliases.includes(x.device))
 const overrides=affected.filter(x=>x.height_override)
 if(overrides.length)modes.push(['restore_all','整体恢复 · 清除设备与端部例外'])
 const levels=h.levels||{},reuse=m.level_sources?.finish_m==='明确沿用本户'?'finish':m.level_sources?.slab_m==='明确沿用本户'?'slab':''
 const choices=xs=>[['','请指定'],...xs.map(x=>[x,x])]
 promptEdit('项目安装高度 · '+h.instance,
 '<b>'+E(d.name+' · '+d.category)+'</b><p>图纸 '+E(mountLabel141(s.observed))+'<br>当前 '+E(mountLabel141(m))+
 '<br>关联 '+affected.length+' 个已计端 · 保留 '+overrides.length+' 个独立端高度，按当前标高复算 · '+E(affected.map(x=>x.edge+' '+x.design.m+' m'+(x.height_override?'（独立高 '+x.height_override.height_m+' m）':'')).join('、'))+'</p>'+
 select141('应用范围','ruleMode',modes,'single')+
 (group.includes(d.uid)?'<details><summary>同类缺省适用清单</summary>'+E(h.equipment.filter(x=>group.includes(x.uid)).map(x=>x.name).join('、'))+'</details>':'')+
 field('安装高度 m','ruleHeight',m.height_m??'')+select141('安装基点','rulePoint',choices(['底边','中心','顶边','接线点']),m.point)+
 select141('参照面','ruleDatum',choices(['完成面','结构面']),m.datum)+
 '<p>本户板顶 '+E(levels.slab_m??'待核')+' · 完成面 '+E(levels.finish_m??'待核')+' m。沿顶需另核路径，板底、吊顶不替代板顶。</p>'+
 '<details '+(m.level_sources||Number(levels.drop_m)?'open':'')+'><summary>降板、沿顶、箱体与安装侧 · 单设备</summary>'+
 '<p>局部升降请同时核实板顶、完成面。若一项与本户相同，请在下方明确选择并注明依据。房间依据只作用于当前设备。</p>'+
 select141('标高范围','levelScope',[['局部','局部'],['房间','房间']],Object.values(m.level_sources||{}).includes('房间')?'房间':'局部')+
 select141('沿用依据','reuseLevel',[['','不借用单项标高'],['finish','沿用本户完成面，只填板顶'],['slab','沿用本户板顶，只填完成面']],reuse)+
 field('本处板顶标高 m','localSlab',reuse==='slab'?'':m.slab_m??'')+field('本处完成面标高 m','localFinish',reuse==='finish'?'':m.finish_m??'')+
 field('已核顶部敷设标高 m','localTop',m.top_m??'')+field('吊顶标高 m（参考）','localCeiling',m.ceiling_m??'')+
 field('安装侧','localSide',m.side??'')+field('箱体高度 m','localBox',m.box_height_m??'')+
 field('接线点相对基点偏移 m（上正下负）','localOffset',m.offset_m??'')+'</details>'+
 '<p>数值为同一标高体系。顶部标高须另核。设置依据会随本户保存，未核同类例外不会被覆盖。</p>',
 ()=>stage(h,{op:'mount_rule',id:d.uid,mode:val('ruleMode'),confirmed:true,reason:val('why'),
 ...(val('ruleMode')==='default'?{ids:group}:{}),height:val('ruleHeight'),point:val('rulePoint'),datum:val('ruleDatum'),
 level_scope:val('levelScope'),reuse:val('reuseLevel'),slab:val('localSlab'),finish:val('localFinish'),top:val('localTop'),ceiling:val('localCeiling'),side:val('localSide'),
 box_height:val('localBox'),offset:val('localOffset')}))
}
function heightEstimate141(p,height,finish){
 const m=p.installation,base=m?.datum==='结构面'?(m.slab_m??p.reference_slab_m??p.slab_m):finish
 const target=Number(base)+Number(height)+Number(m?.offset_m??0)
 return p.direction&&Number(p.slab_m)>Number(p.finish_m)?Number(p.slab_m)-target:target-Number(p.slab_m)
}
function verticalConfirm141(i){
 const h=owner(),r=selected(),p=materialGuide(h,r).proposals[i]
 promptEdit('确认有效端',E(p.name+' · '+mountLabel141(p.installation))+
 '<p>'+E(p.method+' · |接线 '+p.target_m+' − 路径 '+p.path_m+'| = '+n(p.m)+' m')+'</p>'+
 select141('端部方向','dir13',[['','请选择'],['进','进'],['出','出']])+
 '<label><input type=checkbox id=normal13>'+E([h.mirror?'单独核实本镜像户':'本户',p.wall_peer?'同墙短接、仅在高端计一次':'有效独立端，无重复升降',
 p.independent?'另有独立端，已核分线及端口':'','已核敷设路径和接线基点'].filter(Boolean).join(' · '))+'</label>',
 ()=>stage(h,{op:'terminal',id:r.id,edge:p.edge,end:p.end,device:p.device,direction:val('dir13'),
 normal_floor:$('normal13').checked,reference_confirmed:true,mirror_confirmed:h.mirror,independent:p.independent,
 confirmed:true,reason:val('why')}))
}
function verticalTools141(h,r,g){
 const rows=h.materials.filter(m=>m.route===r.id),parts=g.vertical?.parts||[]
 const units=u=>rows.filter(m=>m.unit===u).reduce((a,m)=>a+Number(m.m),0)
 const gap=rows.filter(m=>m.kind==='水平'&&h.events.find(e=>e.id===m.event)?.kind==='gap')
 const measure=items=>[...new Map(items.map(m=>[m.event,m.m])).values()].reduce((a,v)=>a+Number(v),0)
 const endName=p=>p.end===0?'段起点':'段终点'
 const horizontal=rows.filter(x=>x.kind==='水平'),counts=[...new Set([...new Set(horizontal.map(m=>m.event))].map(id=>horizontal.filter(m=>m.event===id&&m.unit==='单线米').length))]
 return '<div class=vnote><b>已计水平 '+n(measure(horizontal))+' m</b> · 含留白 '+n(measure(gap))+' m<br>'+
 '导管 '+n(units('管米'))+' 管米 · '+(counts.join(' / ')||'待核')+' 芯 · 导线 '+n(units('单线米'))+' 单线米<br>'+
 '各段（水平＋端部＋独立升降）分别乘管数或芯数，导线另加预留。'+
 parts.map((p,i)=>'<p>'+E(p.device?endName(p)+' · '+(p.name||p.device)+' · '+(p.manual?'已经人工修改':'已自动计入')+' '+n(p.m)+' m':'独立'+p.kind+' '+n(p.m)+' m')+
 (p.device?'<br>'+E('设备高 '+(p.device_height_m??'待核')+' · 基点 '+(p.height_m??'待核')+' · 偏移 '+(p.offset_m??'未另加')+' · 本端计量高 '+(p.measured_height_m??'待核')+' m · '+p.height_source+' ｜ '+(p.start_m??'?')+' → '+(p.stop_m??'?')+' m'):'')+
 (p.installation?'<br>'+E(mountLabel141(p.installation)):'')+
 (p.editable?btn('恢复采用设备高度','endChange141('+i+',false)'):'')+(p.cancel?btn('取消此端','endChange141('+i+',true)'):'')+'</p>').join('')+
 (g.proposals||[]).map(p=>{const d=h.equipment.find(x=>x.uid===p.uid)
 return '<p>'+E(endName(p)+' · '+p.name+' · '+(p.allowed?'建议计入 |'+p.target_m+' − '+p.path_m+'| = '+n(p.m)+' m':p.estimate_m!=null?'只试算 '+n(p.estimate_m)+' m · 未入账':/重复|已有/.test(p.reason)?'与其他数量重复或待核':'资料不足 · '+p.reason))+
 (d?mountTools141(h,d):'')+'</p>'}).join('')+
 (r.segments?.length?btn('另增独立升降','addRise141()'):'')+btn('暂不处理',"decision('note')")+'</div>'
}
function verticalImpact141(h,a){
 if(!['end_cancel','end_restore'].includes(a.op))return ''
 const r=h.routes.find(x=>x.id===a.id),p=materialGuide(h,r).vertical.parts.find(x=>x.event===a.event)
 if(!p)return ''
 const cancel=a.op==='end_cancel'
 return '<div class=vnote>'+E((p.name||p.device)+' · '+p.edge+' · '+(p.end?'终端':'起端')+' '+(p.direction||'')+
 ' · 端部基点高 '+(p.height_m??'待核')+' m · 原竖向 '+p.m+' m。'+
 (cancel?'新量 0 m，取消此端自动复算及三维竖向，保留设备位置和水平线路。':'按当前设备设置复算本端，保留设备和三维位置。')+
 '可通过撤销恢复。')+'</div>'
}
function endChange141(i,cancel){
 const h=owner(),r=selected(),p=materialGuide(h,r).vertical.parts[i]
 const a={op:cancel?'end_cancel':'end_restore',id:r.id,event:p.event,confirmed:true}
 promptEdit(cancel?'取消单端竖向':'恢复自动高度',verticalImpact141(h,a),()=>stage(h,{...a,reason:val('why')}))
}
function addRise141(){
 const h=owner(),r=selected()
 promptEdit('另增独立升降',select141('实画区间','riseSegment',r.segments.map((s,i)=>[s.edge,'第 '+(i+1)+' 段 · '+n(s.m)+' m']))+
 field('距该段起点 m','riseStation','')+field('升降 m（上正下负）','riseValue','')+'<p>请确认本位置无重复量，沿用该段导管、导线和根数。</p>',
 ()=>stage(h,{op:'independent_rise',id:r.id,edge:val('riseSegment'),station:val('riseStation'),signed:val('riseValue'),confirmed:true,reason:val('why')}))
}
const verticalActions141={mountEdit141,endChange141,addRise141}

function drawCandidates141(h){
 if(view.sheet!==h.scope.sheet)return []
 return h.equipment.map(d=>({d,...h.mount_sheet?.[d.uid]})).filter(x=>x.xy&&!x.changed)
}
function snapDevice141(h,p){
 const radius=12/Math.abs($('cad').getScreenCTM().a)
 const matches=drawCandidates141(h).filter(x=>h.device_edits?.[x.d.uid]?.to_local_mm&&Math.hypot(x.xy[0]-p[0],x.xy[1]-p[1])<radius)
 return matches.length===1?[...matches[0].xy]:p
}
function drawAt141(h,points){
 return [points[0],points.at(-1)].map(p=>{
 const hits=drawCandidates141(h).filter(x=>Math.hypot(x.xy[0]-p[0],x.xy[1]-p[1])<=1e-6)
 return hits.length===1?hits[0]:null})
}
function drawTools141(h,points){
 return '<div class=vnote>捕捉仅供核对。选择进或出即确认独立接线、预算路径及安装基点'+(h.mirror?'，本镜像单独核对':'')+'。'+
 drawAt141(h,points).map((x,i)=>{
 const title=i?'终点':'起点'
 if(!x)return '<p>'+title+' · 普通折点或未唯一捕捉，不添加竖向</p>'
 const occupied=h.events.some(e=>e.device===x.device&&['link','vertical'].includes(e.kind))
 return '<p>'+E(x.d.name+' · '+mountLabel141(x.rule))+'</p>'+
 select141(title,'drawEnd'+i,[['bind','关联设备，暂不计竖向'],['','普通折点'],...(occupied?[]:[['进','确认进端'],['出','确认出端']])],'bind')+
 (occupied?'已有端部，请保存后独立核实其他进出位置。':'')}).join('')+'<div id=drawAdvice></div></div>'
}
function drawEnds141(h,points){
 return drawAt141(h,points).map((x,i)=>{
 const k=x&&val('drawEnd'+i)
 return !k?null:{uid:x.d.uid,...(k==='bind'?{}:{direction:k,mirror_confirmed:h.mirror})}})
}
function prefill141(h,points){
 const matches=drawAt141(h,points).filter(Boolean)
 const routes=h.routes.filter(r=>r.sheet===view.sheet&&r.circuit&&r.state!=='人工排除'&&!deferred14(r)&&
 matches.some(x=>r.contacts.includes(x.device)))
 const codes=[...new Set(routes.map(r=>r.circuit))]
 const code=codes.length===1?codes[0]:null,c=h.circuits.find(v=>v.code===code)
 const tip=$('drawAdvice')
 if(!c){tip.textContent='没有唯一关联回路，请指定本户空开。';return}
 $('breaker').value=code
 const rows=h.materials.filter(m=>m.circuit===code&&m.kind==='水平'&&routes.some(r=>r.id===m.route))
 const specs=[...new Set([...new Set(rows.map(m=>m.event))].map(id=>{
 const ms=rows.filter(m=>m.event===id),pipes=ms.filter(m=>m.unit==='管米'),wires=ms.filter(m=>m.unit==='单线米')
 const method=h.events.find(e=>e.id===id)?.basis?.edit?.method||h.routes.find(t=>t.id===ms[0].route)?.method
 return JSON.stringify([pipes.map(m=>m.spec),wires.map(m=>m.spec),method])
 }))]
 if(specs.length===1){
 const [pipes,wires,method]=JSON.parse(specs[0])
 if(new Set(pipes).size===1&&new Set(wires).size===1&&method&&method!=='分段见明细'){
 $('mPipe').value=pipes[0];$('mWire').value=wires[0];$('mCores').value=wires.length
 $('mPipes').value=pipes.length;$('mMethod').value=method
 tip.textContent='按相连已计线路推荐 '+code+' 和材料，请核对后确认。';return}}
 if(!specs.length){
 const m=/^([A-Z-]+)\s*(\d+)[×x*]([0-9.]+)$/.exec(c.wire)
 if(m){$('mWire').value=m[1]+' '+m[3]+'mm²';$('mCores').value=m[2]}
 $('mPipe').value=c.pipe||'';$('mMethod').value=c.method||''}
 tip.textContent='建议回路 '+code+'，请核对规格及敷设。'
}

function mountPage141(pool){
 return pool.map(h=>'<details class=vnote><summary>'+E(h.instance)+' · 项目安装高度设置</summary>'+
 h.equipment.map(d=>{const s=h.mount_sheet?.[d.uid];return s?
 '<p><b>'+E(d.name)+'</b> · 图纸 '+E(mountLabel141(s.observed))+'</p>'+mountTools141(h,d):''}).join('')+'</details>').join('')
}
