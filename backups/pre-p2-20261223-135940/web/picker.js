(()=>{
 if(window!==top)return
 let active=true,frame,banner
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
  banner.textContent=active?'QA Studio · Bấm để chọn · F2 để thao tác bình thường':'QA Studio · F2 để chọn đối tượng'
  frame.style.display='none'
 }
 addEventListener('DOMContentLoaded',overlay)
 addEventListener('keydown',e=>{
  if(e.key==='F2'){e.preventDefault();e.stopImmediatePropagation();overlay();active=!active;status()}
 },true)
 const item=e=>e.target.closest('button,a[href],input,select,textarea,[role=button]')||e.target
 addEventListener('pointermove',e=>{
  if(!active)return
  overlay()
  const r=item(e).getBoundingClientRect()
  Object.assign(frame.style,{display:'block',left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'})
  banner.style.bottom=r.bottom>innerHeight-70?'auto':'12px'
  banner.style.top=r.bottom>innerHeight-70?'12px':'auto'
 },true)
 for(const type of ['pointerdown','mousedown','mouseup','pointerup','click','submit'])addEventListener(type,e=>{
  if(!active)return
  e.preventDefault()
  e.stopImmediatePropagation()
  if(type==='click'&&e.isTrusted&&!window.__qaSelected)window.__qaSelected=item(e)
 },true)
 window.__qaCandidates=e=>{
  const tag=e.localName, out=[], attr=n=>e.getAttribute(n), css=CSS.escape
  const text=e.innerText?.trim().replace(/\s+/g,' ')
  const role=attr('role')||({button:'button',a:'link',h1:'heading',h2:'heading',h3:'heading',h4:'heading',h5:'heading',h6:'heading'})[tag]||(tag==='input'&&['submit','button','reset'].includes(e.type)?'button':'')
  const name=attr('aria-label')||text||(role==='button'&&tag==='input'?e.value:'')
  if(attr('data-testid'))out.push('css=[data-testid='+css(attr('data-testid'))+']')
  if(e.id)out.push('css=#'+css(e.id))
  if(role&&name&&name.length<140)out.push('role='+role+'|'+name)
  if(attr('name'))out.push('css='+tag+'[name='+css(attr('name'))+']')
  if(e.labels?.[0]?.innerText)out.push('label='+e.labels[0].innerText.trim())
  if(e.placeholder)out.push('hint='+e.placeholder)
  if(text&&text.length<100&&!e.isContentEditable)out.push(text)
  const quote=s=>!s.includes("'")?"'"+s+"'":!s.includes('"')?'"'+s+'"':null
  for(const n of ['id','data-testid','name','aria-label']){
   if(attr(n)&&quote(attr(n)))out.push('xpath=//'+tag+'[@'+n+'='+quote(attr(n))+']')
  }
  if(text&&text.length<100&&quote(text)&&!e.isContentEditable)out.push('xpath=//'+tag+'[normalize-space(.)='+quote(text)+']')
  const path=[],xp=[]
  for(let el=e;el;el=el.parentElement){
   let n=1
   for(let p=el.previousElementSibling;p;p=p.previousElementSibling)if(p.localName===el.localName)n++
   path.unshift(el.localName+':nth-of-type('+n+')')
   xp.unshift(el.localName+'['+n+']')
  }
  out.push('css='+path.join(' > '),'xpath=/'+xp.join('/'))
  return out
 }
})()
