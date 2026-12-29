const assert=require('node:assert/strict')
const riskSource=require('fs').readFileSync(require('path').join(__dirname,'..','web','locator-risk.js'),'utf8')
global.locatorRisk=new Function(riskSource+';return locatorRisk')()
for(const [reason,samples] of Object.entries({
 id:['css=#mat-input-25','css=#cdk-overlay-10','css=#mui-23','css=#headlessui-listbox-button-18',
     'css=#react-select-12-input','css=.css-1ht92d','css=#ember328','//input[@id="input-123"]',
     'css=#550e8400-e29b-41d4-a716-446655440000','css=#6b2dd60a3e6d01606f676e00'],
 code:['role=link|INV-541','role=gridcell|OD20261224-001','PA001','HS-0001'],
 route:['css=a[href="/orders/123"]','//a[@href="/profile?id=45"]'],
 value:['role=tab|Thông báo (2)','label=Hạn 01/12/2026','role=button|Cập nhật 09:50','Tỷ lệ 50%'],
 state:['css=.tab.is-active'],position:['css=div:nth-child(3)','//ul/li[2]'],
 '':['role=link|{{order_id}}','label=Email','role=button|Bước 2','css=#login','css=[data-testid=save]',
     'css=a[href="/orders/{{code}}"]','Trang 1','Hệ thống 1022','role=heading|Báo cáo 2026']
}))for(const q of samples)assert.equal(locatorRisk.classify(q),reason,q)
const pickerSource=require('fs').readFileSync(require('path').join(__dirname,'..','web','picker.js'),'utf8')
async function testPicker(){
 const listeners={},nodes=[]
 const makeNode=()=>({style:{},children:[],append(child){this.children.push(child);this.firstChild=this.children[0]},
  attachShadow(){return this.shadowRoot=makeNode()},remove(){this.isConnected=false}})
 const document={createElement:makeNode,documentElement:{append(...items){nodes.push(...items);for(const node of items)node.isConnected=true}}}
 const tab={__qaPickPending:async()=>true}
 let paint
 new Function('window','top','document','addEventListener','CSS','requestAnimationFrame','cancelAnimationFrame','innerHeight',pickerSource)(
  tab,tab,document,(name,fn)=>listeners[name]=fn,{escape:s=>s},fn=>{paint=fn;return 1},()=>{paint=null},800)
 await listeners.DOMContentLoaded()
 const target={closest(){return this}}
 const event={target,isTrusted:true,preventDefault(){this.blocked=true},stopImmediatePropagation(){}}
 listeners.click(event)
 assert(!event.blocked,'After navigation manual login should work')
 listeners.keydown({...event,key:'F2'})
 listeners.click(event)
 assert.equal(tab.__qaSelected,target)
 assert.equal(nodes[1].style.display,'none')
 tab.__qaPicker(false)
 tab.__qaPicker(true)
 assert.equal(tab.__qaSelected,null)
 const next={...event,blocked:false,target:{...target}}
 listeners.keydown({...event,key:'F2'})
 listeners.click(next)
 assert(!next.blocked)
 listeners.keydown({...event,key:'F2'})
 listeners.click(next)
 assert.equal(tab.__qaSelected,next.target)
 tab.__qaPicker(false)
 assert.equal(nodes.length,2)
 const buttons=[50,150].map(top=>({getBoundingClientRect:()=>({top,bottom:top+30,left:10,width:40,height:30})}))
 assert.equal(tab.__qaMarkMatches(buttons,'Bấm'),2)
 paint()
 const layer=nodes[2]
 assert.deepEqual(layer.shadowRoot.children.map(node=>node.firstChild.textContent),['1','2'])
 assert.equal(layer.shadowRoot.children[1].style.top,'150px')
 listeners.click({...event,composedPath:()=>[target]})
 assert.equal(tab.__qaSelected,null)
 listeners.click({...event,composedPath:()=>[target,buttons[1]]})
 assert.equal(tab.__qaSelected,buttons[1])
 assert(!layer.isConnected)
 tab.__qaMarkMatches(buttons,'Bấm')
 listeners.keydown({...event,key:'Escape'})
 assert(tab.__qaCancelled&&!nodes[3].isConnected)
 tab.__qaPicker(true,'Nhập')
 listeners.click({...event,target:{closest:s=>s==='label'?{control:target}:null}})
 assert.equal(tab.__qaSelected,target)
 tab.__qaPicker(false)
 tab.__qaPicker(true,'Chọn')
 const option={localName:'mat-option'}
 listeners.click({...event,target:{closest:sel=>sel.includes('mat-option')?option:null}})
 assert.equal(tab.__qaSelected,option)
 tab.__qaPicker(false)
 const el=(localName,attrs={},innerText='',parentElement=null)=>({
  localName,innerText,parentElement,classList:[],getAttribute:key=>attrs[key]||null,querySelector:()=>null
 })
 const panel=el('section',{id:'inbox'})
 const button=el('button',{id:'mat-button-17'},'Tiếp nhận',panel)
 const child={closest:selector=>selector.includes('button')?button:null}
 tab.__qaPicker(true)
 listeners.click({...event,target:child})
 assert.equal(tab.__qaSelected,button)
 const options=tab.__qaCandidates(button)
 assert.equal(options[0],'role=button|Tiếp nhận')
 assert(!options.some(q=>q.includes('mat-button-17')))
 assert(options.includes("xpath=//section[@id='inbox']//button[normalize-space(.)='Tiếp nhận']"))
 const input=el('input',{id:'mat-input-155',formcontrolname:'userName'})
 assert.equal(tab.__qaCandidates(input)[0],'css=input[formcontrolname=userName]')
 const submit=el('button',{'data-testid':'save',id:'saveButton'},'Lưu')
 assert.equal(tab.__qaCandidates(submit)[0],'css=[data-testid=save]')
 const login=tab.__qaCandidates(el('input',{id:'kc-login'}))
 assert.equal(login[0],'css=#kc-login')
 assert(login.includes("xpath=//input[@id='kc-login']"))
 const anonymous=el('div',{},'',el('body',{},'',el('html')))
 assert.equal(tab.__qaCandidates(anonymous)[0],'css=html > body > div')
 const area=el('app-list-accept-petition',{},'',el('mat-sidenav-content',{},'',el('app-root')))
 const blank=el('button',{},'',el('div',{},'',el('div',{},'',area)))
 const scoped='css=app-list-accept-petition button'
 assert.equal(tab.__qaCandidates(blank)[0],scoped)
 blank.parentElement=el('section',{},'',area)
 assert.equal(tab.__qaCandidates(blank)[0],scoped)
 const repeat=el('button',{},'Lưu',el('mat-toolbar',{},'',area))
 const scopedOptions=tab.__qaCandidates(repeat)
 assert(scopedOptions.includes("xpath=//app-list-accept-petition//button[normalize-space(.)='Lưu']"))
 assert(scopedOptions.includes('css=app-list-accept-petition mat-toolbar button'))
 const tooltip=el('button',{mattooltip:'Export'},'',area)
 assert(tab.__qaCandidates(tooltip).includes('css=button[mattooltip=Export]'))
 const icon=el('mat-icon',{svgicon:'export'})
 blank.querySelectorAll=()=>[icon]
 assert(tab.__qaCandidates(blank).includes('css=app-list-accept-petition button:has([svgicon=export])'))
 icon.textContent='download'
 blank.querySelector=selector=>selector==='mat-icon'?icon:null
 assert(tab.__qaCandidates(blank).includes("xpath=//app-list-accept-petition//button[.//mat-icon[normalize-space(.)='download']]"))
 const addIcon=el('mat-icon',{svgicon:'icon_vnpt_add_circle_outline','aria-label':'Open-menu'})
 const addButton=el('button',{},'',el('div',{},'',area))
 addButton.classList='mat-focus-indicator btn-add button-primary-hover mat-button mat-button-base ng-star-inserted'.split(' ')
 addButton.querySelector=selector=>selector==='mat-icon'?addIcon:null
 addButton.querySelectorAll=()=>[addIcon]
 const addOptions=tab.__qaCandidates(addButton)
 assert.equal(addOptions[0],'css=app-list-accept-petition button.btn-add:has(mat-icon[svgicon="icon_vnpt_add_circle_outline"])')
 assert(addOptions.includes('css=app-list-accept-petition button.btn-add'))
 assert(addOptions.some(q=>q.startsWith('xpath=//app-list-accept-petition//button[contains(')))
 const region=title=>{
  const section=el('section',{},'',area)
  section.querySelectorAll=()=>[{localName:'h2',innerText:title,contains:()=>false}]
  const button={...addButton,parentElement:section}
  return tab.__qaCandidates(button)
 }
 const inbox=region('Phản ánh'),profiles=region('Hồ sơ')
 const byHeading='css=section:has(h2:text-is("Phản ánh")) button.btn-add:has(mat-icon[svgicon="icon_vnpt_add_circle_outline"])'
 assert(inbox.includes(byHeading)&&!profiles.includes(byHeading))
 const raised=el('button',{color:'primary'},'',area)
 raised.hasAttribute=key=>key==='mat-raised-button'
 assert(tab.__qaCandidates(raised).includes('css=app-list-accept-petition button[mat-raised-button][color=primary]'))
 const password=el('input',{id:'password',type:'password',value:'PRIVATE',onclick:'handler()',style:'background:url(private)'},'',area)
 password.value='PRIVATE'
 assert.equal(tab.__qaMarkup(password),'<app-list-accept-petition><input id="password" type="password"></app-list-accept-petition>')
 const sidebar=el('div',{id:'sidebar_menu'})
 const menu=(index,count,attrs={})=>{
  const wrapper=el('span',{},'',sidebar)
  for(let i=1;i<index;i++)wrapper.previousElementSibling={localName:'span',previousElementSibling:wrapper.previousElementSibling}
  const link=el('a',attrs,'Tiếp nhận phản ánh '+count,wrapper)
  link.childNodes=[{nodeType:1,matches:()=>false,childNodes:[{nodeType:3,nodeValue:'Tiếp nhận phản ánh'}]},
   {nodeType:1,matches:()=>true,childNodes:[{nodeType:3,nodeValue:String(count)}]}]
  return tab.__qaCandidates(link)
 }
 const before=menu(5,10),after=menu(6,27)
 assert.equal(before[0],after[0])
 assert.equal(before[0],"xpath=//a[.//text()[normalize-space(.)='Tiếp nhận phản ánh']]")
 assert.equal(before[1],"xpath=//div[@id='sidebar_menu']//a[.//text()[normalize-space(.)='Tiếp nhận phản ánh']]")
 assert.equal(before[1],after[1])
 assert.equal(menu(5,8,{href:'/inbox/new'})[0],'css=a[href="/inbox/new"]')
 assert.equal(menu(5,8,{routerlink:'/inbox/new'})[0],'css=a[routerlink="/inbox/new"]')
 for(const href of ['#','javascript:void(0)','/inbox?ref=private','/users/123','https://example.org/menu']){
  assert(!menu(1,0,{href}).some(q=>q.includes('href')))
 }
}
testPicker().catch(err=>{console.error(err);process.exitCode=1})
const src=require('fs').readFileSync(require('path').join(__dirname,'..','web','index.html'),'utf8').split('<script>')[1].split('</script>')[0]
const suggestUrl=new Function(src.slice(src.indexOf('function suggestUrl('),src.indexOf('function urlSuggestionForStep'))+';return suggestUrl')()
for(const value of ['/report/2026','/version/1234','/orders/*','/orders/{{code}}','/orders/123/edit/*',
 '/home?id=123456','/page/500','/date/20251225','/api/v2','https://user:pass@example.org/order/1234']){
 assert.equal(suggestUrl(value,'https://shop.example'),null,value)
}
assert.equal(suggestUrl('/tenant/123/orders/456/edit').value,'/tenant/123/orders/*/edit')
assert.equal(suggestUrl('https://other.example/orders/123','https://shop.example').value,'https://other.example/orders/*')
assert.equal(suggestUrl('/orders/INV-00012?tab=open#info').value,'/orders/*?tab=open#info')
new Function(src)
const review=new Function(src.slice(src.indexOf('function locatorQuality'),src.indexOf('function draw()'))+
 'function esc(s){return s};return reviewLocator')()
const buttons=[{},{}],out={querySelectorAll:()=>buttons}
let approved=false
review(out,{options:['css=#sidebar_menu > div > div > span:nth-of-type(5) > a']},()=>approved=true)
assert.equal(approved,false)
assert(out.innerHTML.includes('Dùng đường dẫn này'))
const htmlCheck=new Function(src.slice(src.indexOf('function isPickerMarkup'),src.indexOf('function reviewLocator'))+';return isPickerMarkup')()
assert(htmlCheck('<app-list-accept-petition><button class="btn-add"></button></app-list-accept-petition>'))
assert(!htmlCheck('css=app-list-accept-petition button.btn-add'))
buttons[1].onclick()
assert.equal(approved,true)
const renderSteps=new Function('document','steps',src.slice(src.indexOf('const $='),src.indexOf('const pages='))+
 src.slice(src.indexOf('const btn='),src.indexOf('const find='))+
 src.slice(src.indexOf('const find='),src.indexOf('let currentProject='))+
 'const draft=steps,caseNotes=[],S={timeouts:{element:30,load:60,url:60}};'+
 src.slice(src.indexOf('const actions=['),src.indexOf('function clearMatch'))+';draw()')
const panel={}
for(const action of ['Nhập','Chọn','Bằng','Chứa']){
 renderSteps({getElementById:()=>panel},[[action,'Field','{{ma_phan_anh}}']])
 assert(panel.innerHTML.includes('value="ref" selected'))
 assert(panel.innerHTML.includes('<span>ma_phan_anh</span>'))
 renderSteps({getElementById:()=>panel},[[action,'Field','Hồ sơ {{ma_phan_anh}}']])
 assert(panel.innerHTML.includes('value="manual" selected'))
 assert(panel.innerHTML.includes('value="Hồ sơ {{ma_phan_anh}}"'))
}
renderSteps({getElementById:()=>panel},[['Bấm','OK','']])
assert(!panel.innerHTML.includes('value-controls'))
renderSteps({getElementById:()=>panel},[['Chứa','css=.status','OK'],['Tích','css=#approved',''],['Lưu biến','css=#code','code']])
assert(panel.innerHTML.includes('value="Kiểm tra" selected'))
assert(panel.innerHTML.includes('value="Chứa" selected'))
assert(panel.innerHTML.includes('value="Tích" selected'))
assert(panel.innerHTML.includes('Tên biến'))
assert(panel.innerHTML.includes('label="Nâng cao"'))
for(const action of ['Thấy','Chờ hiển thị','Bấm']){
 renderSteps({getElementById:()=>panel},[[action,'Home',''],['Chờ chuyển trang','/home','']])
 assert.equal(panel.innerHTML.includes('Đổi bước 1 thành Bấm'),action!=='Bấm')
}
renderSteps({getElementById:()=>panel},[['Bấm','css=html:nth-of-type(1) > body:nth-of-type(1)','']])
assert(panel.innerHTML.includes('Phụ thuộc vị trí'))
assert(!panel.innerHTML.includes('Khớp duy nhất'))
renderSteps({getElementById:()=>panel},[['Thấy','Home',''],['Chờ cố định','','5'],['Chờ chuyển trang','**/home**','','90'],['Chờ tải trang','','']])
assert(panel.innerHTML.includes('value="90"')&&panel.innerHTML.includes('placeholder="30"'))
assert.equal(panel.innerHTML.match(/Chọn trên website/g).length,1)
renderSteps({getElementById:()=>panel},[['Chờ hiển thị','Trang chủ','','60'],['Bấm','OK','unused']])
assert(!panel.innerHTML.includes('Chờ hiển thị'))
assert(panel.innerHTML.includes('value="Thấy" selected'))
assert(panel.innerHTML.includes('value="60"')&&!panel.innerHTML.includes('unused'))
const mutate=new Function('draft','i','action',src.slice(src.indexOf('function stepAction('),src.indexOf('function draw()'))+
 'const caseNotes=[];function draw(){};function $(){return {children:[]}};stepAction(i,action)')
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
 src.slice(src.indexOf('function editorRows('),src.indexOf('function draw()'))+
 'const caseNotes=[];function draw(){};return dragStep')
const items=[['Thấy','A',''],['Nhập','B','{{user}}','30'],['Bấm','C','']]
const block={classList:{add(){},remove(){}},focus(){},closest(){return this},scrollIntoView(){}}
const blocks=items.map((_,i)=>({...block,getBoundingClientRect:()=>({bottom:100*(i+1)})}))
const mock={...block,getAttribute:()=>'',querySelectorAll:()=>blocks,append(){},createElement:()=>({style:{},remove(){}}),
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
 assert.equal(reportIds.length,41)
 assert.equal(filteredIds.length,40)
 logPage=3
 assert(logPanel().includes('Login'))
 filterLog.name='login'
 const singlePage=logPanel()
 assert(singlePage.includes('1 kết quả')&&!singlePage.includes('Trang 1/1'))
 assert.equal(logPage,1)
 assert.deepEqual(filteredIds,['40'])
 assert.deepEqual(reportIds,['40'])
 let html
 assert.equal(navigationDetails({metrics:[{}]}),'')
 const navHtml=navigationDetails({steps:[['Bấm']],metrics:[{navigation:{
  before:'A',after:'A',changes:[{ms:42,to:'<B>'},{ms:88,to:'A'}]}}]})
 assert(navHtml.includes('1 bước có điều hướng')&&navHtml.includes('+42 ms')&&navHtml.includes('&lt;B&gt;'))
 const busy=explainRun({protected:true,pageBusy:true,failedStep:1,steps:[['Bấm','private','']]})
 assert(busy.reason.includes('chưa sẵn sàng')&&!JSON.stringify(busy).includes('private'))
 const oldDropdown=explainRun({failedStep:1,steps:[['Chọn','role=option|Cây xanh','Cây xanh']],error:'Bước 1 · Locator.select_option: Error: Element is not a <select> element'})
 assert(oldDropdown.help.includes('Angular Material'))
 const navigation=explainRun({failedStep:2,steps:[['Thấy','Home',''],['Chờ chuyển trang','/home','']],error:'Bước 2 · Page.wait_for_url: Timeout 30000ms exceeded.'})
 assert(navigation.help.includes('Bấm'))
 const evidence={shot:'marked.png',originalShot:'original.png',markKind:'dropdown'}
 assert(failurePhoto(evidence).includes('src="/marked.png?project=default"'))
 assert(failurePhoto(evidence,false).includes('Ảnh đính kèm'))
 assert(failurePhoto(evidence).includes('Ảnh gốc'))
 assert(failurePhoto({...evidence,markKind:'previous'}).includes('Vị trí vừa bấm'))
 assert(failurePhoto({...evidence,markKind:'note'}).includes('Có chú thích'))
 assert(!failurePhoto({shot:'old.png'}).includes('Ảnh gốc'))
 assert.equal(failurePhoto({}),'')
 const r={id:'40',case:'c',status:'Lỗi',steps:[['Bằng','Total','42'],['Bấm','Skipped','']],error:'Bước 1 · Dự kiến 42, thực tế 41',metrics:[{status:'Lỗi',expected:'42',actual:'41',ms:33},{status:'Chưa chạy'}],failedStep:1}
 send=async()=>({run:r})
 popup=(title,body)=>html=body
 await detail('40')
 assert(html.includes('33 ms')&&html.includes('Thực tế — 41')&&html.includes('NOT RUN 1'))
 assert(html.includes('>FAIL<')&&html.includes('>NOT RUN<'))
 assert(badge('Đang chạy').includes('>RUNNING<'))
 assert.strictEqual(flowSummary('Lỗi · Đạt 1/3 · Lỗi 1 · Chưa chạy 1'),'FAIL · PASS 1/3 · FAIL 1 · NOT RUN 1')
 assert(!bugText(r).includes('Skipped'))
 delete r.metrics
 delete r.failedStep
 await detail('40')
 assert(html.includes('Log cũ')&&html.includes('NOT RUN 1'))
 S.cases=[{id:'a'},{id:'b'},{id:'c'}]
 S.runs=['Đạt','Lỗi','Lỗi'].map((status,i)=>({status,case:i===2?'b':'a',date:'2026-12-22'}))
 const dash=dashboard()
 assert(dash.includes('1/2 kịch bản đã chạy')&&dash.includes('50%')&&dash.includes('3 lượt chạy'))
 S.runs.unshift({case:'c',status:'Đã dừng',date:'2026-12-22'})
 assert(dashboard().includes('STOPPED')&&dashboard().includes('1/2 kịch bản đã chạy'))
 S.runs.unshift({case:'c',status:'Bỏ qua',date:'2026-12-22'})
 assert(dashboard().includes('SKIPPED')&&dashboard().includes('1/2 kịch bản đã chạy'))
 S.cases=[];S.runs=[]
 assert(dashboard().includes('Chưa có kết quả'))
 S.env=[{id:'p',name:'Prod',production:true},{id:'s',name:'Stage'}]
 S.accounts=[{env:'s',name:'stage account'}]
 S.sources=[{envId:'s',name:'stage data'}]
 S.cases=[{id:'demo',envId:'s'},{id:'live',envId:'p'},{id:'legacy'}]
 S.runs=[{case:'live',status:'Đạt',envId:'s',date:'2026-11-22'}]
 assert(dashboard().includes('0/0 kịch bản đã chạy'))
 S.suites=[{id:'one',name:'Stage flow',envId:'s',ids:['demo']},{id:'two',name:'Prod flow',envId:'p',ids:['live']}]
 S.cases[0].steps=[];S.cases[1].steps=[]
 changeEnv('s')
 assert(flowPanel().includes('Stage flow')&&!flowPanel().includes('Prod flow'))
 loadFlow('one')
 assert.deepEqual(flowDraft.ids,['demo'])
 changeEnv('p')
 assert(!flowPanel().includes('Stage flow')&&flowPanel().includes('Prod flow'))
 assert.deepEqual(flowDraft.ids,[])
 const previousRender=render
 render=()=>{}
 editFlow({ids:['a','b','c']})
 reorderFlow(2,0)
 assert.deepEqual(flowDraft.ids,['c','a','b'])
 S.suites.push({id:'three',name:'Urgent',envId:'p',ids:['live'],order:2,priority:'Cao'},
               {id:'four',name:'Other',envId:'p',ids:['live'],order:1,priority:'Thấp'})
 assert.deepEqual(flowList().map(f=>f.id),['two','four','three'])
 priorityFilter='Cao'
 assert.deepEqual(visibleFlows().map(f=>f.id),['three'])
 priorityFilter=''
 flowSearch='r'
 assert.deepEqual(visibleFlows().map(f=>f.id),['two','four','three'])
 flowSearch='o'
 assert.deepEqual(orderedFlowIds(0,1),['four','two','three'])
 {
  const rows=[{id:'1',name:'A10',steps:[1]},{id:'2',name:'B',steps:[]},{id:'3',name:'A2',steps:[1,2]}]
  assert.deepEqual(reorderedIds(rows,[rows[0],rows[2]],0,1),['3','2','1'])
  for(const [mode,ids] of Object.entries({az:'312',za:'213',stepsAsc:'213',stepsDesc:'312',custom:'123'})){
   caseSort=mode
   assert.equal(caseList(rows).items.map(c=>c.id).join(''),ids)
  }
 }
 S.runs.push({batch:'old',flowName:'Earlier',envId:'p',flowResult:'Đạt · Đạt 1/1'})
 const renamed={id:'two',name:'Prod flow',legacyName:'Earlier'}
 assert.equal(flowRuns([renamed]).get('two').length,1)
 assert.equal(flowRuns([{id:'new',name:'Earlier',legacyName:''}]).get('new').length,0)
 S.runs.pop()
 flowSearch=''
 flowSelection.add('three')
 render=previousRender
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
 S.docs=[{id:'d1',name:'Quy trình',url:'https://docs.google.com/document/d/sample/edit?a=b&c=d',note:'<b>Ghi chú</b>'},
  {id:'d2',name:'Mẫu',file:'example.pdf'}]
 const docView=documentsPage()
 assert(docView.includes('Google Docs')&&docView.includes('noopener noreferrer'))
 assert(docView.includes('&lt;b&gt;Ghi chú')&&docView.includes('a=b&amp;c=d'))
 assert(docView.includes('/document?project=')&&docView.includes('Tải xuống'))
 assert(!documentList('QUY TRÌNH').includes('Tải xuống'))
 assert(documentList('khác').includes('Không tìm thấy'))
 elements.docLink={parentElement:{}}
 elements.docFile={parentElement:{}}
 const tabs=['url','file'].map(mode=>({dataset:{mode},setAttribute(k,v){this[k]=v}}))
 elements.docModes={querySelectorAll:()=>tabs}
 elements.form={querySelector:()=>({})}
 setDocumentMode('file')
 assert(elements.docLink.disabled&&!elements.docFile.disabled)
 assert.equal(tabs[1]['aria-pressed'],'true')
 assert(elements.docLink.parentElement.hidden)
 setDocumentMode('url')
 assert(!elements.docLink.disabled&&elements.docFile.disabled)
 assert.equal(tabs[1]['aria-pressed'],'false')
 assert(elements.docFile.parentElement.hidden)
 assert(documentLinkInfo('https://docs.google.com/document/d/123').hint.includes('Google Docs'))
 assert(documentLinkInfo('https://docs.google.com/spreadsheets/d/123').hint.includes('Google Sheets'))
 assert(documentLinkInfo('https://drive.google.com/file/d/123').hint.includes('Google Drive'))
 assert(documentLinkInfo('http://example.org').error)
 assert.equal(fileError({name:'sample.PDF',size:400},'.pdf,.docx'),'')
 assert(fileError({name:'file.exe',size:100},'.pdf'))
 assert(fileError({name:'large.xlsx',size:20000001},'.xlsx'))
 S.runs[0].changed=true
 const last=latestCaseRuns(S.cases).get('live')
 assert(caseStatus(last).includes('Cần chạy lại')&&caseStatus(last).includes('>RETEST<'))
 assert(/RETEST<b[^>]*>1</.test(dashboard()))
 assert(/NOT RUN<b[^>]*>0</.test(dashboard()))
 assert(!caseStatus(last).includes('onclick'))
 caseFilter='RETEST'
 assert.deepEqual(caseList(S.cases).items.map(c=>c.id),['live'])
 caseFilter='NOT RUN'
 assert.deepEqual(caseList(S.cases).items.map(c=>c.id),['demo','legacy'])
 resetCaseFilters()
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
