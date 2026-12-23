const assert=require('node:assert/strict')
const src=require('fs').readFileSync(require('path').join(__dirname,'..','web','index.html'),'utf8').split('<script>')[1].split('</script>')[0]
new Function(src)
const renderSteps=new Function('document','steps',src.slice(src.indexOf('const $='),src.indexOf('const pages='))+
 src.slice(src.indexOf('const btn='),src.indexOf('const find='))+
 src.slice(src.indexOf('const find='),src.indexOf('let currentProject='))+
 'const draft=steps,S={timeouts:{element:30,load:60,url:60}};'+
 src.slice(src.indexOf('const actions=['),src.indexOf('function clearMatch'))+';draw()')
const panel={}
renderSteps({getElementById:()=>panel},[['Thấy','Home',''],['Chờ cố định','','5'],['Chờ chuyển trang','**/home**','','90'],['Chờ tải trang','','']])
assert(panel.innerHTML.includes('value="90"')&&panel.innerHTML.includes('placeholder="30"'))
assert.equal(panel.innerHTML.match(/Chọn trên website/g).length,1)
renderSteps({getElementById:()=>panel},[['Chờ hiển thị','Trang chủ','','60'],['Bấm','OK','unused']])
assert(!panel.innerHTML.includes('Chờ hiển thị'))
assert(panel.innerHTML.includes('value="Thấy" selected'))
assert(panel.innerHTML.includes('value="60"')&&!panel.innerHTML.includes('unused'))
const mutate=new Function('draft','i','action',src.slice(src.indexOf('function stepAction('),src.indexOf('function draw()'))+
 'function draw(){};function $(){return {children:[]}};stepAction(i,action)')
const sample=[['Nhập','field','text','10']]
mutate(sample,0,'copy')
sample[1][2]='new'
assert.equal(sample[0][2],'text')
mutate(sample,0,'before')
mutate(sample,1,'after')
assert.deepEqual(sample.map(row=>row[0]),['Thấy','Nhập','Thấy','Nhập'])
mutate(sample,2,'delete')
assert.equal(sample[2][2],'new')
const reorder=new Function('draft','document','requestAnimationFrame','cancelAnimationFrame',
 src.slice(src.indexOf('const $='),src.indexOf('const pages='))+
 src.slice(src.indexOf('function moveStep('),src.indexOf('function draw()'))+
 'function draw(){};return dragStep')
const items=[['Thấy','A',''],['Nhập','B','{{user}}','30'],['Bấm','C','']]
const block={classList:{add(){},remove(){}},focus(){},closest(){return this},scrollIntoView(){}}
const blocks=items.map((_,i)=>({...block,getBoundingClientRect:()=>({bottom:100*(i+1)})}))
const mock={...block,querySelectorAll:()=>blocks,append(){},createElement:()=>({style:{},remove(){}}),
 getElementById(){return this},getBoundingClientRect:()=>({top:0,bottom:400,left:0,right:600}),
 addEventListener(){},removeEventListener(){},setPointerCapture(){},hasPointerCapture:()=>false}
const drag=reorder(items,mock,()=>1,()=>{})
function simulate(from,y){
 const e={button:0,isPrimary:true,currentTarget:mock,pointerId:1,clientX:100,clientY:from*100+40}
 drag(e,from)
 mock.onpointerup({...e,clientY:y})
}
simulate(1,40)
assert.deepEqual(items[0],['Nhập','B','{{user}}','30'])
simulate(0,240)
assert.deepEqual(items.map(s=>s[1]),['A','C','B'])
simulate(2,-10)
assert.equal(items[2][1],'B')
global.window={}
global.document={getElementById:()=>({open:false}),querySelector:()=>({querySelector:()=>null})}
const check=new Function('assert','localStorage',src.slice(0,src.indexOf('function edit(id'))+`
return (async ()=>{
 S={job:{},cases:[{id:'c'}],bugs:[{run:'0'}],runs:Array.from({length:41},(_,i)=>({id:String(i),name:i===40?'Login':'Demo',date:'2026-12-22',status:'Đạt'}))}
 assert(logPanel().includes('Trang 1/3'))
 assert.equal(filteredIds.length,40)
 logPage=3
 assert(logPanel().includes('Login'))
 filterLog.name='login'
 assert(logPanel().includes('Trang 1/1'))
 assert.deepEqual(filteredIds,['40'])
 let html
 const r={id:'40',case:'c',status:'Lỗi',steps:[['Bằng','Total','42'],['Bấm','Skipped','']],error:'Bước 1 · Dự kiến 42, thực tế 41',metrics:[{status:'Lỗi',expected:'42',actual:'41',ms:33},{status:'Chưa chạy'}],failedStep:1}
 send=async()=>({run:r})
 popup=(title,body)=>html=body
 await detail('40')
 assert(html.includes('33 ms')&&html.includes('Thực tế — 41')&&html.includes('Chưa chạy 1'))
 assert(!bugText(r).includes('Skipped'))
 delete r.metrics
 delete r.failedStep
 await detail('40')
 assert(html.includes('Log cũ')&&html.includes('Chưa chạy 1'))
 S.cases=[{id:'a'},{id:'b'},{id:'c'}]
 S.runs=['Đạt','Lỗi','Lỗi'].map((status,i)=>({status,case:i===2?'b':'a',date:'2026-12-22'}))
 const dash=dashboard()
 assert(dash.includes('1/2 kịch bản đã chạy')&&dash.includes('50%')&&dash.includes('3 lượt chạy'))
 S.cases=[];S.runs=[]
 assert(dashboard().includes('Chưa có kết quả'))
 S.env=[{id:'p',name:'Prod',production:true},{id:'s',name:'Stage'}]
 S.accounts=[{env:'s',name:'stage account'}]
 S.sources=[{envId:'s',name:'stage data'}]
 S.cases=[{id:'demo',envId:'s'},{id:'live',envId:'p'},{id:'legacy'}]
 S.runs=[{case:'live',status:'Đạt',envId:'s',date:'2026-11-22'}]
 selected.add('demo')
 changeEnv('p')
 assert(!selected.size&&!config.source&&!config.account)
 assert.deepEqual(runCases().map(c=>c.id),['live'])
 assert(!setup().includes('stage account')&&!setup().includes('stage data'))
 scope='p'
 assert(dashboard().includes('0/0 kịch bản đã chạy'))
 const steps=[['Nhập','label=ID','123','10'],['Bằng','css=#status','done'],['Nhập','user','{{user}}']]
 const copy=cloneSteps(steps,false,false)
 assert.deepEqual(copy.map(s=>s[2]),['','','{{user}}'])
 assert.equal(steps[0][2],'123')
 assert.equal(copy[0][3],'10')
 S.runs=Array.from({length:9},(_,i)=>({date:'2026-12-23',case:'live',envId:i===1?'s':'p',name:'log-'+i,status:'Đạt'}))
 const recent=recentRuns()
 assert.equal(recent.match(/Chi tiết/g).length,5)
 assert(recent.includes('log-5')&&!recent.includes('log-1')&&!recent.includes('log-6'))
 assert(!recent.includes('Xóa')&&!recent.includes('Excel'))
 assert(recent.includes('Xem tất cả'))
 let confirms=0,runCount=0
 global.confirm=msg=>{confirms++;assert(msg.includes('PRODUCTION'));return true}
 S.cases.forEach(c=>{c.name=c.id;c.steps=[['Bấm','OK','']]})
 S.env[0].url='https://example.org'
 config.env='p'
 const elements={}
 document.getElementById=id=>elements[id]??={style:{}}
 Object.assign(S,{projects:[{id:'default',name:'Project'}],archived:[],docs:[],bugs:[],policy:{auto:false},timeouts:{element:30,load:60,url:60},job:{steps:[]}})
 for(const k of Object.keys(pages)){
  page=k;render()
  assert(elements.view.innerHTML.length>0,k)
  if(k==='run'){
   assert(elements.view.innerHTML.includes('Chế độ chạy'))
   assert(!elements.view.innerHTML.includes('stage account'))
  }
 }
 S.runs[0].changed=true
 assert(caseStatus(S.cases[1]).includes('Cần chạy lại'))
 assert(dashboard().includes('0/0 kịch bản đã chạy'))
 page='cases'
 S.job={busy:true,mode:'run',project:'default',current:2,completed:1,total:2,step:2,stepCount:2}
 updateProgress()
 assert(elements.runProgress.innerHTML.includes('75%'))
 S.job.busy=false
 elements.modal={open:true}
 elements.form={elements:{namedItem:()=>({value:'Login'})}}
 elements.inspectEnv={value:'p'}
 draftBaseline=draftState()
 assert(!dirtyEditor())
 draft.push(['Thấy','Title',''])
 assert(dirtyEditor())
 scope='s'
 send=async req=>{assert.deepEqual(req.confirmedProd,['p','https://example.org']);runCount++}
 refresh=()=>{}
 await start('run',['live'])
 assert.equal(confirms,1)
 assert.equal(runCount,1)
 activeRun={case:'live',envId:'p',steps:S.cases[1].steps}
 document.getElementById=()=>({close(){}})
 render=()=>{}
 retryRun()
 assert.equal(confirms,2)
 assert.equal(runCount,2)
 console.log('OK')
})()`)
check(assert,{getItem:()=>null}).catch(e=>{console.error(e);process.exitCode=1})
