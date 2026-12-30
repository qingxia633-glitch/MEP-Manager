// Inside the workbench closure. Trace is a drawing aid, never the edit selection.
let traceMark15=null, graph15=null
function lit15(h,r){
 return traceMark15?.home===h && traceMark15.rev===h.revision_id &&
        traceMark15.selected===route && traceMark15.ids.has(r.id)
}
async function trace15(i=-1){
 if(!guarded()||draw||linkFrom)return tip('先结束补画或接续，再看回路')
 const h=i>=0?homes[i]:owner()||cur()
 if(!h)return modal('<h2>按户查回路</h2>'+homes.map((x,j)=>btn(x.instance,'trace15('+j+')','pick')).join(''))
 const g=await api('trace_circuit',form(h))
 if(!homes.includes(h)||g.uid!==h.uid)return tip('住户有变化，请重新选择')
 graph15={h,g,rev:h.revision_id}
 const n=homes.indexOf(h),find=id=>h.routes.findIndex(t=>t.id===id)
 function traceBtn(id,mode,label){
   const j=find(id)
   return j<0?'':btn(label||h.routes[j].name,'focus15('+n+','+j+','+mode+')','pick')
 }
 let r=g.routes[route]
 let text='<h2>'+E(h.instance)+' · '+E(h.scope.panel)+'</h2><p>沿有依据的图示路径定位，交叉不接线。候选支路、未知端口和实际供电仍需核查。</p>'
 if(r)text+='<div class=vnote>'+E(r.state)+'<br>'+traceBtn(route,1,'上游 '+r.upstream.length)+traceBtn(route,2,'下游 '+r.downstream.length)+traceBtn(route,0,'仅看本段')+'</div>'
 for(const c of g.circuits){
   text+='<details '+(c.code===code?'open':'')+'><summary>'+E(c.code)+' · '+E(c.purpose||'用途待核')+'　水平 '+c.covered+'/'+c.segments+'　'+c.issues+' 项待查</summary>'+
    '<p>已关联</p>'+c.routes.map(id=>traceBtn(id,0)).join('')+
    (c.candidates.length?'<p>仅建议</p>'+c.candidates.map(id=>traceBtn(id,0)).join(''):'')+'</details>'
 }
 text+='<h3>沿原图查漏 · '+g.issues.length+' 项</h3>'
 const ordered=code?[...g.issues.filter(x=>x.circuit===code),...g.issues.filter(x=>x.circuit!==code)]:g.issues
 for(const x of ordered){
   const key=x.route||x.routes[0],j=h.equipment.findIndex(d=>d.uid===x.device)
   text+='<div class=row><b>'+E(x.circuit||'未归路')+' · '+E(x.kind)+'</b><p>'+E(x.reason)+'</p>'+E(x.action)+
    (x.delta?'　'+E(Object.entries(x.delta).map(([s,v])=>s+' '+n15(v)).join('、')):'　数量待核')+
    (key?traceBtn(key,0,'定位线路'):j>=0?btn('定位设备','device('+n+','+j+')','pick'):'')+'</div>'
 }
 modal(text)
}
function focus15(i,j,mode){
 const h=homes[i],r=h.routes[j]
 if(!graph15||graph15.h!==h||graph15.rev!==h.revision_id)return tip('请重新加载回路')
 const item=graph15.g.routes[r.id]
 if(!item)return
 $('edit').close()
 const ids=new Set([r.id,...(mode===1?item.upstream:mode===2?item.downstream:[])])
 traceMark15={home:h,rev:h.revision_id,selected:r.id,ids}
 who=h.uid;only=false;filter='';multi.clear()
 pick(i,j,true)
 const pts=h.routes.filter(z=>ids.has(z.id)&&z.sheet===r.sheet).flatMap(z=>z.segments.flatMap(s=>s.local.map(p=>point(p,h))))
 if(pts.length)fit(pts,530)
 paint()
 tip('图中高亮 '+ids.size+' 条，编辑仍限当前选择。')
}
