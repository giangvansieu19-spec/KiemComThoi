(()=>{
function identify(e){
 if(e.id)return 'css=#'+CSS.escape(e.id)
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
 let e=ev.target.closest('button,a,input[type=submit],input[type=checkbox],input[type=radio],[role=button],summary')
 if(ev.isTrusted&&e)qaCapture(['Bấm',identify(e),''])
},true)
addEventListener('change',ev=>{
 let e=ev.target
 if(!ev.isTrusted||!e.matches('input,textarea,select')||['checkbox','radio','file'].includes(e.type))return
 qaCapture([e.matches('select')?'Chọn':'Nhập',identify(e),e.type==='password'?'{{pass}}':e.value])
},true)
addEventListener('keyup',ev=>{if(ev.isTrusted&&ev.key==='Enter'&&ev.target.matches('input'))qaCapture(['Phím',identify(ev.target),'Enter'])},true)
})()
