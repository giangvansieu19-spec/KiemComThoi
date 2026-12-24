(()=>{
function identify(e){
 for(const attr of ['data-testid','data-test','data-cy','id','formcontrolname']){
  const value=e.getAttribute(attr)
  if(!value||/^(mat-|cdk-|ng-).*\d|\d{6,}/i.test(value))continue
  const selector=attr==='id'?'#'+CSS.escape(value):'['+attr+'='+CSS.escape(value)+']'
  if(document.querySelectorAll(selector).length===1)return 'css='+selector
 }
 if(e.labels?.[0]?.innerText.trim())return 'label='+e.labels[0].innerText.trim()
 if(e.placeholder)return 'hint='+e.placeholder
 if(e.innerText?.trim()&&e.innerText.length<100)return e.innerText.trim()
 let path=[]
 while(e&&e.parentElement){
 path.unshift(e.localName+':nth-child('+([...e.parentElement.children].indexOf(e)+1)+')')
 e=e.parentElement
 }
 return 'css='+path.join(' > ')
}
addEventListener('click',ev=>{
 let e=ev.target.closest('button,a,input[type=submit],[role=button],summary')
 if(ev.target.closest('input[type=checkbox],input[type=radio]'))return
 if(ev.isTrusted&&e)qaCapture(['Bấm',identify(e),''])
},true)
addEventListener('change',ev=>{
 let e=ev.target
 if(!ev.isTrusted||!e.matches('input,textarea,select'))return
 if(['checkbox','radio'].includes(e.type))return qaCapture([e.checked?'Tích':'Bỏ tích',identify(e),''])
 if(e.type==='file'){
  if(e.files.length)qaCapture(['Tải tệp lên',identify(e),e.name||e.id||'Tệp đính kèm'])
  return
 }
 qaCapture([e.matches('select')?'Chọn':'Nhập',identify(e),e.type==='password'?'{{pass}}':e.value])
},true)
addEventListener('keyup',ev=>{if(ev.isTrusted&&ev.key==='Enter'&&ev.target.matches('input'))qaCapture(['Phím',identify(ev.target),'Enter'])},true)
})()
