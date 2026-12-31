
;(()=>{
 const fields={shape:'图形轮廓',category:'类别',attributes:'额定属性',legend:'图例',layer:'图层',wall:'墙侧',room:'房间',installation:'安装参数',circuits:'回路',nearby:'邻近文字',model:'型号'}
 const el=id=>document.getElementById(id), safe=esc, post=(mode,d={})=>api('experience16',{mode,...d})
 const style=document.createElement('style')
 style.textContent=`
 #exp16{background:#0c1b28;color:#d9eceb;border:1px solid #29545b;border-radius:16px;max-height:91vh;max-width:96vw;width:1040px;padding:0;box-shadow:0 20px 65px #0007;font:14px/1.6 "Microsoft Yahei",sans-serif}
 #exp16::backdrop{background:#04111b91}
 #exp16 header,#exp16 .line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
 #exp16 header{position:sticky;top:0;background:#102533;padding:12px 20px;z-index:3}
 #exp16 section{padding:18px 22px;background:#0c1b28;color:#d9eceb;border:0}#exp16 .card,#exp16 p,#exp16 details,#exp16 summary,#exp16 h3{background:transparent;color:#d9eceb}#exp16 input[type=checkbox]{width:auto}#exp16 summary{cursor:pointer}#exp16 h2{font-size:19px;margin:0 auto 0 0;color:#80ecd4}
 #exp16 button,#exp16 select,#exp16 input,#notify16{font:inherit;border-radius:7px;color:#d6f5ef;background:#122f3f;border:1px solid #345867;padding:7px 11px;cursor:pointer;max-width:100%}
 #exp16 button:hover,#exp16 .go{background:#7adfc9;color:#042231}#exp16 button:disabled{opacity:.45}
 #exp16 small{color:#9eb9c4;font-size:13px}#exp16 p{overflow-wrap:anywhere}
 #exp16 .card{border-top:1px solid #243d49;padding:12px 0;overflow-wrap:anywhere}
 #exp16 pre{padding:12px;background:#08151d;color:#bcdbd8;white-space:pre-wrap;overflow-wrap:anywhere}
 #exp16 .tag{color:#73d9d5;font-weight:600}#notify16{position:fixed;bottom:18px;right:25px;z-index:99999;border-color:#23bba4}
 `
 document.head.append(style)
 function panel(title){
  el('exp16')?.remove()
  let box=document.createElement('dialog');box.id='exp16'
  box.innerHTML=`<header><h2>${safe(title)}</h2><button>返回原工作</button></header><section>正在核对本机经验…</section>`
  box.querySelector('button').onclick=()=>box.close()
  document.body.append(box);box.showModal()
  return box.querySelector('section')
 }
 window.learnToast=(s,click)=>{
  el('notify16')?.remove()
  const b=document.createElement('button');b.id='notify16';b.textContent=s
  b.onclick=()=>{b.remove();click?.()};document.body.append(b);setTimeout(()=>b.remove(),click?15000:4600)
 }
 window.suggest16=async(h,uid,click)=>{
  if(task||!uid||!h.equipment.some(x=>x.uid===uid))return
  const {rows,references:ref}=await similar(h,uid)
  if(ref?.warnings?.length)learnToast(ref.warnings[0]+' · 查看依据',click)
  else if(rows.length||ref?.rows?.length)learnToast('找到 '+rows.length+' 处相近设备，'+(ref?.rows?.length||0)+' 条经验 · 逐项核对',click)
 }
 const similar=(h,uid)=>api('similar16',{key:h.key,mirror:h.mirror,revision:h.revision_id,uid})
 const details=x=>'<pre>'+safe(JSON.stringify(x,null,2))+'</pre>'
 function drawing(x){
  let pts=x?.facts?.event?.native||x?.facts?.symbol?.projections?.map(y=>y[2])||[]
  if(!Array.isArray(pts)||!pts.length||pts.some(p=>!p||!Number.isFinite(p[0])||!Number.isFinite(p[1])))return ''
  const lo=[0,1].map(i=>Math.min(...pts.map(p=>p[i]))),span=Math.max(1,...pts.flatMap(p=>lo.map((l,i)=>p[i]-l)))
  const xy=pts.map(p=>[16+(p[0]-lo[0])*110/span,128-(p[1]-lo[1])*110/span])
  return `<svg width=152 height=145><polyline points="${xy.join(' ')}" fill="none" stroke="#4dd5b4"/>${xy.map(p=>`<circle cx="${p[0]}" cy="${p[1]}" r="4" fill="#eca94d"/>`).join('')}</svg><small>原线片段或图示投影，非实体位置</small>`
 }
 window.tools16=(root,h)=>{
  const b=document.createElement('button');b.textContent='本项目经验';b.onclick=()=>center16(h);root.append(b)
 }
 window.center16=async(h={},deskCtx={})=>{
  const body=panel('工程经验中心')
  const scope={...(h.scope||h.selection||{}),instance:h.instance,workspace:h.key||h.project,target:deskCtx.uid||''}
  let q='',group='',page=0,current=false,enabled=false,learning=false
  const go=async()=>{
   let x=await post('list',{group,q,page,project:current?scope.project:''})
   enabled=x.writable;learning=x.learning
   body.innerHTML=`<div class=line><input id=exQ placeholder="设备、图例、图号或关键词" value="${safe(q)}"><select id=exType>${['',...x.groups,...Object.keys(x.grades),'本次学习','使用记录','失效'].map(k=>`<option value="${k}" ${k===group?'selected':''}>${x.grades[k]||k||'全部经验'}</option>`).join('')}</select>
   <button id=exSearch class=go>检索</button>${scope.project?`<button id=exProject>${current?'所有项目':'仅本项目'}</button>`:''}
   <button id=exHint>查同类经验</button>${h.equipment?.length?'<button id=exSimilar>同类设备与改高</button>':''}</div>
   <p class=line><small>${x.total} 条 · ${x.learning?'保存后自动学习':'未学习'} · 经验不自动改变旧项目</small>
   ${enabled?`<button id=exToggle>${x.learning?'暂停学习':'开启学习'}</button><button id=exBackup>完整导出</button><button id=exInc>增量备份</button><button id=exRecover>恢复或导入</button>`:'练习或冻结环境 · 只读'}</p>
   <p id=exInfo></p><div id=exList></div>
   <div class=line><button id=exPrev ${page?'':'disabled'}>上页</button><small>第 ${page+1} 页</small><button id=exNext ${(page+1)*24>=x.total?'disabled':''}>下页</button></div>`
   el('exList').innerHTML=x.rows.map((a,i)=>`<div class=card><button data-item="${i}">查看</button>　<span class=tag>${a.grade} · ${x.grades[a.grade]}</span>　${safe(a.title)}　<small>v${a.version} · ${a.enabled&&a.active?'可查':'停用或撤回'} · 采纳 ${a.uses} / 纠错 ${a.corrections}</small><br>${safe(a.text.slice(0,108))}</div>`).join('')
   body.querySelectorAll('[data-item]').forEach(b=>b.onclick=()=>detail(x.rows[b.dataset.item]))
   el('exSearch').onclick=()=>{q=el('exQ').value;group=el('exType').value;page=0;go()}
   el('exQ').onkeydown=e=>{if(e.key==='Enter')el('exSearch').click()}
   el('exType').onchange=()=>el('exSearch').click()
   if(el('exProject'))el('exProject').onclick=()=>{current=!current;el('exSearch').click()}
   el('exPrev').onclick=()=>{page--;go()};el('exNext').onclick=()=>{page++;go()}
   el('exHint').onclick=()=>hints(el('exQ').value)
   if(el('exSimilar'))el('exSimilar').onclick=()=>matches()
   if(enabled){
    el('exToggle').onclick=async()=>{await post('toggle',{on:!x.learning});go()}
    const backup=async incremental=>{const a=await post('backup',{incremental});await go();el('exInfo').textContent='已保存 '+a.changes+' 条变更　'+a.path}
    el('exBackup').onclick=()=>backup(false);el('exInc').onclick=()=>backup(true)
    el('exRecover').onclick=()=>{
     el('exInfo').innerHTML='本版独立保存。迁移旧版或恢复备份时，将您自己导出的 .case16 与完整前序复制到下列目录，重新打开中心后选择备份。切换为另一个库，不合并当前个人记录。恢复的自动学习记录须重新核对。<br>'+safe(x.root)+'<p><select id=exFile>'+x.backups.map(b=>'<option>'+safe(b)+'</option>').join('')+'</select><button id=exRestore>恢复为新库并切换</button>'
     el('exRestore').onclick=async()=>{if(!el('exFile').value||!confirm('切换后保留当前库，已保存工程维持原状。继续？'))return
       const y=await post('restore',{name:el('exFile').value});await go();el('exInfo').textContent='已恢复至 '+y.root}
    }
   }
  }
  const back=()=>{el('exBack').onclick=go}
  const detail=async a=>{
   const {rows}=await post('history',{id:a.id})
   body.innerHTML=`<button id=exBack>返回</button><h3>${safe(a.title)}</h3><p>原始来源　${safe(a.source.origin||a.source.key||a.source.rule||'个人记录')} · ${safe(a.scope.project||'项目待核')} · ${safe(a.source.entity||a.source.target||'范围见下方记录')}</p><p>${safe(a.text)}</p>${drawing(a)}<p>${safe(a.conditions)} · ${safe(a.exceptions)}</p>
    <small>调整只影响今后提示。需要重新计量时请返回项目预览并保存。</small>
    <p><input id=exNote value="${safe(a.note)}" placeholder="个人注释" maxlength=1500>${enabled?`<button id=exSave>保存注释</button><button id=exSwitch>${a.enabled?'停用':'启用'}</button>`:''}</p>
    ${rows.map(r=>`<details ${r===rows[0]?'open':''}><summary>v${r.version} · ${safe(r.change)}　${new Date(r.when/1000000).toLocaleString()}</summary>${enabled&&r.version<a.version?`<button data-restore="${r.version}">恢复这版注释及启停</button>`:''}${details(r)}</details>`).join('')}`
   back();if(!enabled)return
   const act=async(mode,value)=>detail(await post(mode,{id:a.id,v:a.version,value}))
   el('exSave').onclick=()=>act('note',el('exNote').value);el('exSwitch').onclick=()=>act('enable',!a.enabled)
   body.querySelectorAll('[data-restore]').forEach(b=>b.onclick=()=>act('revert',Number(b.dataset.restore)))
  }
  async function hints(query){
   const {rows}=await post('find',{q:query,scope})
   body.innerHTML='<button id=exBack>返回</button>　按原文与属性检索，当前图纸仍须独立核实。数量影响待预览。'+(rows.map((x,i)=>`<div class=card><b>${safe(x.item.title)}</b> · ${safe(x.status)}<p>${safe(x.item.text)}</p><small>${safe(x.why)} · 不同或缺少 ${safe(x.unverified.join('、'))}</small>
    <details><summary>来源、相同点与范围</summary>${details(x)}</details>${learning&&scope.workspace&&scope.target?`<input id=why${i} placeholder="本对象理由">${!x.caution&&(x.item.grade==='D'||(['B','C'].includes(x.item.grade)&&!x.unverified.length))?`<button data-yes=1 data-hint=${i}>采纳提示，不自动计量</button>`:''}<button data-yes=0 data-hint=${i}>拒绝本处建议</button>`:''}</div>`).join('')||'<p>没有匹配的有效经验</p>')
   back();body.querySelectorAll('[data-hint]').forEach(b=>b.onclick=async()=>{const i=b.dataset.hint,a=rows[i].item;await post('feedback',{id:a.id,v:a.version,scope,accept:b.dataset.yes==='1',reason:el('why'+i).value});hints(query)})
  }

  async function matches(){
   let uid=deskCtx.uid||h.equipment.find(d=>d.conditional)?.uid||h.equipment[0].uid
   let target=h
   const label=d=>safe([d.category,d.id,d.room].filter(Boolean).join(' · '))
   body.innerHTML=`<button id=exBack>返回</button>　<select id=exUnit>${deskCtx.homes.map((m,i)=>`<option value=${i} ${m===h?'selected':''}>${safe(m.instance)}</option>`).join('')}</select>
    <select id=exEquip></select>
    <select id=exScope>${['仅本设备','同一房间','同一户型','同一楼层','同一楼栋','当前项目'].map(v=>'<option>'+v+'</option>').join('')}</select>
    <p>范围限已打开的楼层。跨户可以比较，须逐户确认保存。设备位置与局部标高不会批量复制。按本户预览材料增减，确认后可整批撤销或单设备恢复。</p>
    <div id=exRows></div>`
   back()
   let pending=0
   const load=async()=>{
    const serial=++pending
    el('exRows').textContent='正在核对本次选择…'
    uid=el('exEquip').value
    let range=el('exScope').selectedIndex,all=[],ref
    for(let m of (range>=3?deskCtx.homes.filter(y=>!y.mirror):[target])){
     if(m===target){
      const {sample,rows,references}=await similar(m,uid)
      if(serial!==pending||!el('exRows'))return
      ref=references
      all.push({item:sample,state:'当前设备',different:[],eligible:!m.mirror,m})
      for(let row of rows)if(range!==1||sample.room&&sample.room===row.item.room)all.push({...row,m,eligible:range>0&&row.eligible})
     }else for(let d of m.equipment){
       const src=target.equipment.find(d=>d.uid===uid)
       if(d.category===src.category)all.push({m,item:{...d,handle:d.id},state:'跨户另核',different:['住户'],eligible:false})
     }
    }
    const context=ref?.rows?.length?`<div class=card><b>相同型号及图例 · ${ref.rows.length} 条历史线索</b>
      ${ref.category?'　类别提示 '+safe(ref.category):''}${ref.height?'　同图曾用 '+safe(ref.height)+' m <button id=exUse>填入此高度</button>':''}
      ${ref.warnings.map(w=>'<p style="color:#ffcd88">'+safe(w)+'</p>').join('')}
      <details><summary>核对来源与条件</summary>${ref.rows.map(r=>'<h3>'+safe(r.title)+'</h3>'+details(r)).join('')}</details></div>`:''
    el('exRows').innerHTML=context+`<div class=line><b>另有 ${all.length-1} 个相似位置</b><button id=exAll>选本户适用项</button><button id=exOne>仅本设备</button><button id=exSkip>暂不处理</button></div><p>建议底边距完成面 <input id=exHeight style="width:90px" placeholder="米" value="${safe(target.mount_sheet?.[uid]?.rule?.height_m||'')}"> m <input id=exWhy placeholder="请输入本图依据"><button class=go id=exApply>预览影响对象及材料增减</button></p>`+
     all.map((x,i)=>`<div class=card><input type=checkbox data-select=${i} ${x.eligible?'':'disabled'} ${x.eligible&&x.item.uid===uid?'checked':''}> ${safe(x.m.instance)} · ${safe(x.item.handle)} · ${safe(x.item.category)}　${safe(x.state)}　原高 ${safe(x.item.installation?.height_m??'待核')}　<button data-locate=${i}>图上位置</button><details><summary>差异 · ${safe(x.different.map(k=>fields[k]||k).join('、')||'未发现明确差异')}</summary>${details({...x,m:undefined})}</details></div>`).join('')
    if(el('exUse'))el('exUse').onclick=()=>{el('exHeight').value=ref.height;el('exWhy').focus()}
    const checks=()=>[...body.querySelectorAll('[data-select]:enabled')]
    el('exAll').onclick=()=>checks().forEach(c=>c.checked=true)
    el('exOne').onclick=()=>checks().forEach(c=>c.checked=all[c.dataset.select].m===target&&all[c.dataset.select].item.uid===uid)
    el('exSkip').onclick=()=>el('exp16').close()
    body.querySelectorAll('[data-locate]').forEach(b=>b.onclick=()=>{let x=all[b.dataset.locate];el('exp16').close();deskCtx.device(deskCtx.homes.indexOf(x.m),x.m.equipment.findIndex(d=>d.uid===x.item.uid))})
    el('exApply').onclick=()=>{
     const ids=checks().filter(x=>x.checked).map(x=>all[x.dataset.select].item.uid)
     if(!ids.length||!el('exWhy').value.trim()||!el('exHeight').value.trim()){el('exWhy').placeholder='请选择设备并填写高度与依据';el('exWhy').focus();return}
     const edit={op:'batch_mount',id:uid,ids,confirmed:true,height:el('exHeight').value,reason:el('exWhy').value,point:'底边',datum:'完成面'}
     el('exp16').close();deskCtx.stage(target,edit)
    }
   }
   const fill=()=>{
    target=deskCtx.homes[el('exUnit').value]
    el('exEquip').innerHTML=target.equipment.map(d=>`<option value="${safe(d.uid)}" ${uid===d.uid?'selected':''}>${label(d)}</option>`).join('')
    load()
   }
   el('exUnit').onchange=fill;el('exEquip').onchange=load;el('exScope').onchange=load;fill()
  }
  await go()
 }
 window.blind16=()=>{
  panel('陌生项目 · 冻结准备').innerHTML='<h3>正式盲测尚未开放 · 34 项均未运行</h3><p>本页不读取实际图纸。请先锁定源码、规则、输入范围与计分版本。正式开始前请单独批准。</p><p>K0 不载入经验，K1 只读冻结经验。两名操作人分别使用独立目录。禁止继承对方的选择、缓存或独立复算答案。</p><p>整套图纸 → 选一个标准层 → 一个完整户型。分别记录零决定、中文确认、逐项审核、人工补绘。单列照明、插座、厨房、卫生间、空调、箱体。</p><p>独立复核使用原图坐标和系统行。普通插座、厨房、照明各抽一回路。未知项不纳入准确率分母。</p><button id=freeze16>打开冻结说明和演练入口</button>'
  el('freeze16').onclick=()=>api('freeze16')
 }
})()
