// Standalone UI regression. Run with Node, Playwright and Edge.
const fs=require('fs'),path=require('path')
const {chromium}=require('playwright')
;(async()=>{
const browser=await chromium.launch({channel:'msedge',headless:true})
try{
const page=await browser.newPage()
await page.setContent(fs.readFileSync(process.argv[2]||path.join(__dirname,'../trial.html'),'utf8').replace(/\nhome\(\)\s*<\/script>/,'\n</script>'))
const results=await page.evaluate(async()=>{
  const checks={}
  const test=(name,v)=>checks[name]=!!v
  const equipment=['A','B','C'].map((sheet,i)=>({id:'X',sheet,no:i+1,point:[100*i,0],category:'插座',mount:[],projections:[],aliases:[],conditional:i===0?1:null,excluded:i===1?1:null}))
  const lines=['A','B','C'].map(sheet=>({sheet,edge:'L',local:[[0,30],[400,30]],layer:'test'}))
  const materials=['A','B'].map((sheet,i)=>({sheet,device:'X',edge:'L',event:sheet,circuit:'WL'+i,spec:'P'+i,kind:i?'竖向':'水平',unit:'管米',m:'1',room:'房'+i,rule:'依据'+i}))
  const report={scope:{sheet:'A'},totals:{},equipment,lines,materials,circuits:materials.map(x=>({code:x.circuit})),issues:[],questions:[],line_scope:[],rooms:[],events:[]}
  const state={name:'测试',files:[],linked:[],selection:{},versions:[{id:'last',time:1,deferred:1}],ready:true}
  api=async action=>action==='open'?state:{report,allowed:[],index:{time:1,counted:1,omit:[]}}
  await openP('project')
  test('两种明确模式',$('app').innerText.includes('沿用最近选择重算')&&$('app').innerText.includes('按原审核基线重算'))
  await restore('last')
  const all=k=>[...document.querySelectorAll(k)]
  $('sheet').value='';refresh();list(1)
  test('三态',$('list').innerText.includes('明确排除')&&$('list').innerText.includes('待核')&&$('list').innerText.includes('已计图示件'))
  test('图线分量颜色',new Set(all('#map polyline').map(x=>x.getAttribute('stroke'))).size===3)
  all('#map polyline')[1].dispatchEvent(new MouseEvent('click',{bubbles:true}))
  test('同号图线',$('detail').innerText.includes('依据1')&&!$('detail').innerText.includes('依据0'))
  for(const [k,v] of Object.entries({sheet:'B',spec:'P1',circuit:'WL1',room:'房1'})){
    $('sheet').value='';$(k).value=v;refresh();list(4)
    test(k+'图线',items.length===1&&all('#map polyline').length===1)
    list(1);test(k+'设备',items.length===1&&all('#map circle').length===1)
    $('list').querySelector('button')?.click()
    test(k+'同号设备',$('detail').innerText.includes('依据1')&&!$('detail').innerText.includes('依据0'))
    $(k).value=''
  }
  equipment[0].projections.push(['B','Z',[360,120]])
  equipment[0].aliases.push(['B','Z'])
  materials[1].device='Z'
  report.issues.push({location:'B',object:'W',code:'WL1',issue:'待核连接'})
  lines.push({sheet:'B',edge:'W',local:[[0,100],[500,100]],layer:'test'})
  refresh();list(0)
  all('#list button')[1].click()
  test('投影点',all('#map circle').some(c=>c.getAttribute('fill')==='#53cfff'&&c.getAttribute('cx')==='360'))
  all('#map circle').find(c=>c.getAttribute('fill')==='#53cfff')?.dispatchEvent(new MouseEvent('click',{bubbles:true}))
  test('再次点投影不换图',all('#map circle').some(c=>c.getAttribute('fill')==='#53cfff'&&c.getAttribute('cx')==='360'))
  $('circuit').value='WL1';refresh();list(1)
  test('投影列表',$('list').innerText.includes('Z')&&$('list').innerText.includes('B'))
  list(3);$('list').querySelector('button')?.click()
  test('待核图线',all('#map polyline').some(l=>l.getAttribute('stroke')==='#53cfff'&&l.getAttribute('points').includes('500,-100')))
  return checks
})
console.log(results)
if(!Object.values(results).every(Boolean))process.exitCode=1
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
