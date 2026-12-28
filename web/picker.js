(()=>{
 if(window!==top)return
 let active=false,pending=false,frame,banner,revision=0
 let action='',matches=null,layer=null,paint=0
 function clearNumbers(){
  if(paint)cancelAnimationFrame(paint)
  paint=0
  matches=null
  layer?.remove()
  layer=null
 }
 function redraw(){
  if(!matches||paint)return
  paint=requestAnimationFrame(()=>{
   paint=0
   if(!matches)return
   let index=0
   for(const node of matches){
    const mark=layer.shadowRoot.children[index++]
    const r=node.getBoundingClientRect()
    mark.style.display=r.width&&r.height&&r.bottom>0&&r.top<innerHeight?'block':'none'
    Object.assign(mark.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'})
    mark.firstChild.style.top=r.top<24?'0':'-22px'
   }
  })
 }
 addEventListener('scroll',redraw,true)
 addEventListener('resize',redraw)
 window.__qaMarkMatches=(nodes,operation)=>{
  if(!nodes.length)return 0
  window.__qaPicker(true,operation)
  matches=new Set(nodes)
  layer=document.createElement('div')
  layer.style.cssText='pointer-events:none!important;position:fixed;inset:0;z-index:2147483646'
  const root=layer.attachShadow({mode:'open'})
  nodes.forEach((node,i)=>{
   const mark=document.createElement('div'),number=document.createElement('span')
   mark.style.cssText='position:fixed;outline:2px solid #175bda;background:#175bda15;pointer-events:none'
   number.style.cssText='position:absolute;left:0;background:#1556ca;color:white;font:bold 14px/22px system-ui;padding:0 7px;border-radius:5px'
   number.textContent=String(i+1)
   mark.append(number)
   root.append(mark)
  })
  document.documentElement.append(layer)
  status()
  redraw()
  return nodes.length
 }
 function overlay(){
  if(frame?.isConnected)return
  frame=document.createElement('div')
  banner=document.createElement('div')
  const base='position:fixed!important;pointer-events:none!important;z-index:2147483647!important;'
  frame.style.cssText=base+'display:none;outline:3px solid #1267ee;background:#1267ee22'
  banner.style.cssText=base+'bottom:12px;right:12px;background:#142745;color:white;padding:10px 16px;border-radius:10px;font:14px system-ui'
  document.documentElement.append(frame,banner)
  status()
 }
 function status(){
  banner.style.display=pending?'block':'none'
  banner.textContent=matches?'QA Studio · '+matches.size+' kết quả · Bấm vào phần tử được đánh số · Esc để hủy':
   active?'QA Studio · Bấm để chọn · F2 để thao tác':'QA Studio · F2 để chọn phần tử'
  frame.style.display='none'
 }
 window.__qaPicker=(enabled,operation='')=>{
  clearNumbers()
  action=operation
  window.__qaCancelled=false
  revision++
  window.__qaSelected=null
  active=pending=enabled
  overlay()
  status()
 }
 addEventListener('DOMContentLoaded',async()=>{
  if(revision||!window.__qaPickPending)return
  const waiting=await window.__qaPickPending()
  if(!revision&&waiting){action=typeof waiting==='string'?waiting:'';pending=true;overlay()}
 })
 addEventListener('keydown',e=>{
  if(pending&&e.key==='Escape'){
   e.preventDefault();e.stopImmediatePropagation()
   window.__qaPicker(false)
   window.__qaCancelled=true
   return
  }
  if(matches&&e.key==='F2'){e.preventDefault();e.stopImmediatePropagation();return}
  if(pending&&e.key==='F2'&&!e.repeat){e.preventDefault();e.stopImmediatePropagation();overlay();active=!active;status()}
 },true)
 const interactive='button,a,input,select,textarea,summary,[role=button],[role=link],[role=menuitem],[role=tab],[role=option],[role=checkbox],[role=radio],[role=switch],[role=combobox],mat-option,mat-select,mat-list-item,mat-expansion-panel-header,[mat-list-item],[mat-menu-item],[routerlink],[onclick]'
 function item(e){
  const path=e.composedPath?.()||[e.target]
  if(matches)return path.find(node=>matches.has(node))
  const node=path[0]
  if(['Lưu biến','Lấy mã thông báo','Lấy mã số'].includes(action)){
   return node.closest('input,textarea,select')||node.closest('label')?.control||node
  }
  if(['Tích','Bỏ tích','Đã tích chọn','Tải tệp lên'].includes(action)){
   const selector=action==='Tải tệp lên'?'input[type=file]':'input[type=checkbox],input[type=radio]'
   const input=node.closest(selector)||node.closest('label')?.control
   if(input?.matches(selector))return input
   const group=node.closest('mat-checkbox,mat-radio-button,[role=checkbox],[role=radio]')
   const inputs=group?.querySelectorAll(selector)
   if(inputs?.length===1)return inputs[0]
  }
  if(action==='Chọn'){
   const option=node.closest('mat-option,[role=option],mat-select,select,[role=combobox]')
   if(option)return option
  }
  if(action==='Nhập'||action==='Chọn'||action==='Phím'){
   const control=node.closest('input,textarea,select,[contenteditable=true]')||node.closest('label')?.control
   if(control)return control
   const group=node.closest('mat-form-field,[role=combobox]')
   const controls=group?.querySelectorAll('input:not([type=hidden]),textarea,select,[contenteditable=true]')
   if(controls?.length===1)return controls[0]
  }
  return node.closest(interactive)||node
 }
 addEventListener('pointermove',e=>{
  if(!active)return
  overlay()
  const current=item(e)
  if(!current){frame.style.display='none';return}
  const r=current.getBoundingClientRect()
  Object.assign(frame.style,{display:'block',left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'})
  banner.style.bottom=r.bottom>innerHeight-70?'auto':'12px'
  banner.style.top=r.bottom>innerHeight-70?'12px':'auto'
 },true)
 for(const type of ['pointerdown','mousedown','mouseup','pointerup','click','submit'])addEventListener(type,e=>{
  if(!active)return
  e.preventDefault()
  e.stopImmediatePropagation()
  if(type==='click'&&e.isTrusted&&!window.__qaSelected){
   const selected=item(e)
   if(!selected)return
   window.__qaSelected=selected
   clearNumbers()
   active=pending=false
   status()
  }
 },true)
 const component=tag=>/^(app|mat)-[a-z][\w-]*$/.test(tag)&&!['app-root','app-admin-layout','mat-sidenav-container','mat-sidenav-content'].includes(tag)
 const tooltips=['mattooltip','ng-reflect-message','ngbtooltip','data-bs-title','data-original-title','ptooltip','nz-tooltip-title','title']
 const matButtons=['mat-button','mat-raised-button','mat-flat-button','mat-stroked-button','mat-icon-button','mat-fab','mat-mini-fab']
 // Share only the structural attributes used to diagnose the locator, never raw outerHTML.
 window.__qaMarkup=e=>{
  const encode=s=>s.replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;').replaceAll('>','&gt;')
   const attrs=['id','class','role','type','aria-label','data-testid','data-test','data-cy','formcontrolname','svgicon','fonticon','data-icon','color',...tooltips]
  let remaining=18
  function markup(node,depth){
   if(!remaining||depth>4||/^(script|style|iframe|object|embed|template)$/.test(node.localName))return ''
   remaining--
   let html='<'+node.localName
   for(const attr of matButtons)if(node.hasAttribute?.(attr))html+=' '+attr
   for(const key of attrs){
    const v=node.getAttribute(key)
    if(v&&v.length<=160&&!/https?:|[?&]\w+=/i.test(v))html+=' '+key+'="'+encode(v)+'"'
   }
   html+='>'
   if(['img','input','br','hr'].includes(node.localName))return html
   if(node.localName==='mat-icon'&&/^[\w-]{1,50}$/.test(node.textContent))html+=node.textContent
   else if(!node.isContentEditable)for(const child of node.children||[]){
    if(!remaining)break
    html+=markup(child,depth+1)
   }
   return html+'</'+node.localName+'>'
  }
  let html=markup(e,0)
  for(let p=e.parentElement;p;p=p.parentElement){
   if(component(p.localName))return '<'+p.localName+'>'+html+'</'+p.localName+'>'
  }
  return html
 }
 window.__qaRisks=locatorRisk.inspect
 // Capture locators must survive the replacement of all displayed values.
 window.__qaCaptureTargets=e=>{
  const clean=s=>s?.trim().replace(/\s+/g,' ')||''
  const text=clean(e.innerText)
  const stable=v=>v&&v.length<90&&/^[a-z_][\w-]*$/i.test(v)&&
   !locatorRisk.technical(v)&&!locatorRisk.classify('css=.'+v)&&v!==text&&
   !/^(ng-|cdk-|mat-focused|is-|active$|selected$|disabled$)/i.test(v)
  function anchors(node){
   const list=[]
   for(const k of ['data-testid','data-test','data-cy','formcontrolname','name','id','data-field','role']){
    const v=node.getAttribute(k)
    if(stable(v))list.push('['+k+'="'+v+'"]')
   }
   for(const v of node.classList)if(stable(v))list.push('.'+v)
   return list.slice(0,5)
  }
  const tag=e.localName,local=anchors(e).map(k=>tag+k)
  const selectors=new Set(local)
  if(e.matches('input,textarea,select')){
   const label=clean(e.labels?.[0]?.innerText)
   if(label&&label.length<=80&&!locatorRisk.classify(label))selectors.add('label='+label)
  }
  const variants=[...local,tag]
  const parent=e.parentElement
  if(parent?.matches('a,td,mat-cell,[role=gridcell]')){
   for(const k of variants.slice())variants.push(parent.localName+' '+k)
   for(const k of variants.slice(local.length+1))if(local.length)selectors.add(k)
  }
  for(let p=parent;p&&p!==document.body&&selectors.size<32;p=p.parentElement){
   const scopes=anchors(p).slice(0,2).map(k=>p.localName+k)
   if(p.localName.includes('-')||p.matches('dialog,table,form'))scopes.push(p.localName)
   for(const root of scopes)for(const k of variants){
    if(k===tag&&!e.matches('input,textarea,select,output,a,time'))continue
    selectors.add(root+' '+k)
   }
  }
  const candidates=[...selectors].map(q=>q.startsWith('label=')?q:'css='+q)
  const row=e.closest('tr,mat-row,[role=row]'),cell=e.closest('td,th,mat-cell,[role=gridcell],[role=cell]')
  if(!row||!cell||!row.contains(cell))return {candidates}
  const table=row.closest('table,mat-table,[role=table],[role=grid],[role=treegrid]')
  const attr=node=>anchors(node).find(k=>k.startsWith('[')&&!k.startsWith('[role='))?.replace('[','[@')||''
  const root=table?'//'+table.localName+attr(table):''
  const rowPath=root+'//'+row.localName+(row.getAttribute('role')==='row'?'[@role="row"]':'')
  const cellPath='*[self::td or self::th or self::mat-cell or @role="cell" or @role="gridcell" or @role="rowheader"]'
  const filter='[./'+cellPath+'[normalize-space(.)=__QA_ROW_KEY__]]'
  const fragment=n=>{
   const key=anchors(n).find(k=>!k.startsWith('[id=')&&!k.startsWith('[role='))
   if(!key)return n.localName
   return n.localName+(key.startsWith('.')?'[contains(concat(" ",normalize-space(@class)," ")," '+key.slice(1)+' ")]':key.replace('[','[@'))
  }
  const tail=e===cell?'':'//'+fragment(e)
  let column=fragment(cell)
  // Bind plain table cells to their header, never to a fixed column number.
  if(column===cell.localName&&cell.cellIndex>=0&&table?.tHead?.rows.length===1){
   const headers=[...table.tHead.rows[0].cells],title=clean(headers[cell.cellIndex]?.innerText)
   if(title&&title!==text&&title.length<=60&&!/["'{}]/.test(title)&&!locatorRisk.classify(title)&&
      headers.filter(h=>clean(h.innerText)===title).length===1&&headers.every(h=>h.colSpan===1)&&
      [...row.cells].every(c=>c.colSpan===1&&c.rowSpan===1)){
    const head='ancestor::table/thead/tr/*[normalize-space(.)="'+title+'"]'
    column+='[count('+head+')=1 and count(preceding-sibling::*)=count('+head+'/preceding-sibling::*)]'
   }
  }
  return {candidates,row:'xpath='+rowPath+filter+'//'+column+tail,base:'xpath='+rowPath+'//'+column+tail}
 }
 window.__qaCandidates=e=>{
  const tag=e.localName,css=CSS.escape,items=new Map()
  const clean=value=>value?.trim().replace(/\s+/g,' ')||''
  const quote=s=>!s.includes("'")?"'"+s+"'":!s.includes('"')?'"'+s+'"':null
  const add=(rank,q)=>{
   if(q&&!items.has(q))items.set(q,rank)
  }
  const dynamic=locatorRisk.technical
  const attrs=['data-testid','data-test','data-cy','id','formcontrolname','routerlink','href','name','aria-label',...tooltips]
  const route=key=>key==='routerlink'||key==='href'
  function keys(node){
   const list=[]
   for(const key of attrs){
    const v=node.getAttribute(key)
    if(!v||v.length>120||/[\r\n]/.test(v)||dynamic(v))continue
    // Keep literal routes portable across environments. Never include query strings.
    if(route(key)&&(!/^(?:#\/|\.{0,2}\/)?[\w-]+(?:\/[\w-]+)*\/?$/.test(v)||/\/\d+(?:\/|$)/.test(v)))continue
    const selector=key==='id'?'#'+css(v):route(key)?'['+key+'="'+v+'"]':'['+key+'='+css(v)+']'
    list.push({key,selector,predicate:quote(v)?'[@'+key+'='+quote(v)+']':''})
   }
   return list
  }
  const own=keys(e)
  const material=[]
  if(tag==='button'){
   const kind=matButtons.find(attr=>e.hasAttribute?.(attr))
   const style=[...e.classList].find(c=>/^mat-(?:mdc-)?(?:(?:raised|flat|stroked|icon|unelevated|outlined)-button|(?:mini-)?fab)$/.test(c))
   const tone=[...e.classList].find(c=>/^mat-(primary|accent|warn)$/.test(c))
   const color=e.getAttribute('color')
   const variant=kind?'['+kind+']':style?'.'+style:''
   const palette=/^(primary|accent|warn)$/.test(color)?'[color='+color+']':tone?'.'+tone:''
   if(variant&&palette)material.push(variant+palette)
   if(variant)material.push(variant)
   if(palette)material.push(palette)
  }
  for(const {key,selector,predicate} of own){
   const test=key.startsWith('data-'),id=key==='id'
   const stableRoute=route(key)||(id&&tag==='input'&&e.type==='submit')
   add(test?1:stableRoute?2:id?4:key==='formcontrolname'?5:7,'css='+(test||id?'':tag)+selector)
   if(predicate)add(10,'xpath=//'+tag+predicate)
  }
  const role=e.getAttribute('role')||({button:'button',a:'link',h1:'heading',h2:'heading',h3:'heading',h4:'heading',h5:'heading',h6:'heading'})[tag]||
   (tag==='input'&&['submit','button','reset'].includes(e.type)?'button':'')
  const text=e.isContentEditable||['textarea','select'].includes(tag)?'':clean(e.innerText)
  const label=clean(e.labels?.[0]?.innerText)
  const aria=clean(e.getAttribute('aria-label'))
  const labelledBy=clean(e.getAttribute('aria-labelledby'))
  if(role&&labelledBy){
   const title=clean(labelledBy.split(' ').map(id=>document.getElementById(id)?.textContent).join(' '))
   if(title&&title.length<=120)add(3,'role='+role+'|'+title)
  }
  if(role&&!aria&&text&&e.querySelector('[aria-hidden=true],mat-icon')){
   const copy=e.cloneNode(true)
   for(const hidden of copy.querySelectorAll('[aria-hidden=true],mat-icon'))hidden.remove()
   const caption=clean(copy.textContent)
   if(caption&&caption.length<=120)add(3,'role='+role+'|'+caption)
  }
  const name=aria||text||(role==='button'&&tag==='input'?e.value:'')
  if(role&&name&&name.length<=120)add(3,'role='+role+'|'+name)
  if(label&&label.length<=120)add(3.5,'label='+label)
  if(e.placeholder)add(6,'hint='+e.placeholder)
  // A menu caption may be a text node beside an icon and a changing counter.
  const captions=new Set()
  function readCaption(node){
   for(const child of node.childNodes||[]){
    if(captions.size>=4)break
    if(child.nodeType===3){
     const value=clean(child.nodeValue)
     if(value.length<=100&&/\p{L}/u.test(value)&&quote(value))captions.add(value)
    }else if(child.nodeType===1&&!child.matches('svg,i,mat-icon,script,style,[hidden],[aria-hidden=true],[role=status],.badge,.mat-badge-content')){
     readCaption(child)
    }
   }
  }
  if(!e.isContentEditable&&(role||tag==='mat-list-item'))readCaption(e)
  const parts=[...captions]
  const normalize=e.textContent?.includes('\u00a0')?'normalize-space(translate(.,"\u00a0"," "))':'normalize-space(.)'
  const byCaption=parts.length&&parts.join(' ')!==text?
   parts.map(s=>'[.//text()['+normalize+'='+quote(s)+']]').join(''):''
  if(byCaption)add(aria?8:2.5,'xpath=//'+tag+byCaption)
  const predicate=text&&text.length<=120&&quote(text)?'[normalize-space(.)='+quote(text)+']':''
  if(predicate)add(11,'xpath=//'+tag+predicate)
  if(text&&text.length<=100)add(12,text)
  const features=[]
  const icon=e.querySelector('mat-icon')
  const symbol=clean(icon?.textContent)
  if(symbol&&symbol.length<60&&quote(symbol))features.push('xpath=//'+tag+'[.//mat-icon[normalize-space(.)='+quote(symbol)+']]')
  const childAttrs=['svgicon','fonticon','data-icon','aria-label','alt',...tooltips]
  for(const child of e.querySelectorAll?.('mat-icon,i,svg,img,[data-icon],[mattooltip],[title],[aria-label]')||[]){
   if(features.length>=5)break
   for(const key of childAttrs){
    const v=child.getAttribute(key)
    if(v&&v.length<=100&&!dynamic(v)&&!/[?&\r\n]/.test(v))
     features.push('css='+tag+':has(['+key+'='+css(v)+'])')
   }
   for(const c of child.classList||[]){
    if(/^(?:fa-|pi-|bi-|icon-|mdi-|ti-|ri-)[a-z][\w-]*$/i.test(c)&&!dynamic(c)&&!/^fa-(?:solid|regular|brands|lg|sm|fw|spin)$/.test(c))
     features.push('css='+tag+':has(.'+css(c)+')')
   }
  }
  for(const feature of features.slice(0,5))add(12.5,feature)
  const specific=own.filter(a=>a.predicate)
  if(specific.length>=2)add(8,'css='+tag+specific[0].selector+specific[1].selector)
  if(own.length&&predicate&&own[0].predicate)add(10,'xpath=//'+tag+own[0].predicate+predicate)
  const navigation=tag==='a'||role==='menuitem'||role==='link'||tag==='mat-list-item'
  const classes=navigation?[]:[...e.classList].filter(c=>/^[a-z][\w-]+$/i.test(c)&&!dynamic(c)&&!/^(ng-|cdk-|mat-|mdc-|active$|disabled$|selected$|focus|btn$|button$)/.test(c)).slice(0,2)
  const actionClass=classes.find(c=>/^(?:btn|action)-/.test(c)&&!/^btn-(primary|secondary|default|outline|sm|lg|block)$/.test(c))
  const svgIcon=icon?.getAttribute('svgicon')
  const iconFilter=svgIcon&&/^[\w:-]{1,100}$/.test(svgIcon)&&!dynamic(svgIcon)?
   ':has(mat-icon[svgicon="'+svgIcon+'"])':''
  if(classes.length===2)add(17.5,'css='+tag+'.'+classes.map(css).join('.'))
  for(const c of classes)add(17,'css='+tag+'.'+css(c))
  const path=[],xp=[]
  const buttonAreas=[]
  // Combine a local control with its named region, without using sibling order.
  const local=tag+(actionClass?'.'+css(actionClass):own[0]?.selector||'')+iconFilter
  const variants=new Set([local])
  if(predicate&&!iconFilter)variants.add(tag+':text-is('+JSON.stringify(text)+')')
  if(classes.length&&!actionClass)variants.add(tag+'.'+css(classes[0]))
  let regionCount=0
  for(let p=e.parentElement;p&&p.localName!=='body'&&regionCount<6;p=p.parentElement){
   const regions=[]
   const anchor=keys(p)[0]
   if(anchor)regions.push(anchor.selector)
   const role=p.getAttribute('role')
   const regionTag=role&&/^(dialog|region|tabpanel|group|toolbar|navigation)$/.test(role)?
    '[role='+role+']':p.localName
   const area=[...p.classList].find(c=>/^[\w-]*(?:toolbar|header|footer|actions?|filters?|panel|sidebar|dialog|search|controls?)(?:[-_][\w-]+)?$/i.test(c)&&!dynamic(c)&&!/^ng-/.test(c))
   if(area)regions.push('.'+css(area))
   if(regionTag!==p.localName||/^(form|dialog|nav|header|footer|aside|mat-toolbar|mat-dialog-container)$/.test(regionTag))
    regions.push(regionTag)
   const headings=p.querySelectorAll?.(':scope > :is(h1,h2,h3,h4,h5,h6,legend,mat-card-title,[role=heading]),:scope > header > :is(h1,h2,h3,h4,h5,h6)')
   if(headings?.length===1){
    const heading=headings[0],title=clean(heading.innerText)
    if(title&&title.length<=90&&!/\d{5,}/.test(title)&&!heading.contains(e))
     regions.unshift(regionTag+':has('+heading.localName+':text-is('+JSON.stringify(title)+'))')
   }
   for(const region of regions){
    if(++regionCount>6)break
    for(const variant of variants){
     if(variant===tag&&navigation)continue
     const q='css='+region+' '+variant
     add(variant===tag?16:6.5,q)
     for(let root=p.parentElement;root;root=root.parentElement){
      if(component(root.localName)){
       add(variant===tag?16:7.5,'css='+root.localName+' '+region+' '+variant)
       break
      }
     }
    }
   }
  }
  let anchors=0,components=0,innerComponent=''
  for(let el=e;el;el=el.parentElement){
   if(el!==e&&components<3&&component(el.localName)){
    const scope=el.localName
    const base='xpath=//'+scope+'//'+tag
    add(24,'css='+scope+' > '+path.join(' > '))
    if(tag==='button'){
     if(actionClass&&iconFilter){
      add(4,'css='+scope+' button.'+css(actionClass)+iconFilter)
      add(6,base+"[contains(concat(' ',normalize-space(@class),' '),' "+actionClass+" ')][.//mat-icon[@svgicon='"+svgIcon+"']]")
     }
     if(actionClass)add(5,'css='+scope+' button.'+css(actionClass))
     if(iconFilter)add(5,'css='+scope+' button'+iconFilter)
     for(const suffix of material)buttonAreas.push('css='+scope+' button'+suffix)
     for(let p=e.parentElement;p&&p!==el;p=p.parentElement){
      const zone=[...p.classList].find(c=>/^(?:[\w-]+-)?(?:toolbar|header|filters?|actions?|search|controls?)(?:-bar|-group|-container)?$/i.test(c))
      if(zone){
       const inZone='css='+scope+' .'+css(zone)+' button'
       if(material.length)buttonAreas.push(inZone+material[0])
       buttonAreas.push(inZone)
       break
      }
     }
    }
    if(innerComponent){
     const nested=scope+' '+innerComponent+' '+tag
     if(predicate)add(10,'xpath=//'+scope+'//'+innerComponent+'//'+tag+predicate)
     if(!navigation&&tag==='button')add(21,'css='+nested)
    }
    if(!innerComponent)innerComponent=scope
    if(byCaption)add(8,base+byCaption)
    if(predicate)add(9,base+predicate)
    for(const attr of own.slice(0,3))add(10,'css='+scope+' '+tag+attr.selector)
    for(const feature of features.slice(0,5)){
     add(13,feature.startsWith('css=')?'css='+scope+' '+feature.slice(4):'xpath=//'+scope+feature.slice(6))
    }
    for(const c of classes)add(16,'css='+scope+' '+tag+'.'+css(c))
    if(tag==='button'&&e.getAttribute('type')==='submit')add(15,'css='+scope+' button[type=submit]')
    if(!navigation&&/^(button|input|textarea|select|mat-select|mat-checkbox|mat-radio-button|h[1-6])$/.test(tag))
     add(19+components,'css='+scope+' '+tag)
    components++
   }
   if(el!==e&&anchors<3){
    const anchor=keys(el)[0]
    if(anchor){
     anchors++
     const base='xpath=//'+el.localName+anchor.predicate+'//'+tag
     if(anchor.predicate){
      if(predicate)add(9,base+predicate)
      if(byCaption)add(aria?8:2.75,base+byCaption)
     }
     if(anchor.predicate&&own[0]?.predicate)add(14,base+own[0].predicate)
     if(own.length)add(15,'css='+anchor.selector+' '+tag+own[0].selector)
     if(classes.length)add(16,'css='+anchor.selector+' '+tag+'.'+css(classes[0]))
     if(!navigation)add(18,'css='+anchor.selector+' '+tag)
     add(25,'css='+anchor.selector+' > '+path.join(' > '))
    }
   }
   let n=1
   for(let p=el.previousElementSibling;p;p=p.previousElementSibling)if(p.localName===el.localName)n++
   let repeated=n>1
   for(let p=el.nextElementSibling;!repeated&&p;p=p.nextElementSibling)repeated=p.localName===el.localName
   path.unshift(el.localName+(repeated?':nth-of-type('+n+')':''))
   xp.unshift(el.localName+'['+n+']')
  }
  const sorted=[...items].sort((a,b)=>a[1]-b[1]||a[0].length-b[0].length).map(([q])=>q)
  // Reserve room for component fallbacks even on controls rich in attributes.
  const scoped=sorted.filter(q=>/^css=(app|mat)-[\w-]+ [\w-]+$/.test(q))
  const preferred=sorted.filter(q=>!scoped.includes(q)&&items.get(q)<17)
  const rest=sorted.filter(q=>!scoped.includes(q)&&items.get(q)>=17&&items.get(q)<24)
  const paths=sorted.filter(q=>items.get(q)>=24)
  const reserved=buttonAreas.slice(0,8)
  const limit=40-scoped.length-reserved.length
  return [...preferred.slice(0,limit),...reserved,...rest.slice(0,Math.max(0,limit-preferred.length)),...scoped,...paths].slice(0,40).concat('css='+path.join(' > '),'xpath=/'+xp.join('/'))
 }
})()
