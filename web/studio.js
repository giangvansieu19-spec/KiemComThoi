// One tab per shortcut launch. Manual tabs still work and share shutdown notices.
const studioSession=(()=>{
 const id=crypto.randomUUID()
 const channel=new BroadcastChannel('qa-studio-lifecycle')
 let interval,failures=0,closed=false

 function showClosed(){
  if(closed)return
  closed=true
  clearInterval(interval)
  clearTimeout(timer)
  clearTimeout(editorPoll)
  editorTab=null
  if($('modal').open)$('modal').close()
  document.body.classList.add('studio-closed')
  $('closedStudio').hidden=false
  document.title='QA Studio đã dừng'
 }
 async function heartbeat(){
  if(closed)return
  try{
   const response=await fetch('/launcher/tab/'+id,{method:'POST',signal:AbortSignal.timeout(4000)})
   if(!response.ok)return
   const {focus}=await response.json()
   failures=0
   if(focus){window.focus();notify('QA Studio đang mở trong tab này.')}
  }catch{
   if(++failures>=2)showClosed()
  }
 }
 function start(){
  if(closed||interval)return
  heartbeat()
  interval=setInterval(heartbeat,8000)
 }
 window.addEventListener('pagehide',()=>{
  clearInterval(interval)
  interval=null
  if(!closed)navigator.sendBeacon('/launcher/leave/'+id)
 })
 window.addEventListener('pageshow',start)
 channel.onmessage=event=>{if(event.data==='stopped')showClosed()}
 return {
  id,pause(){clearInterval(interval)},
  async stop(){
   const response=await fetch('/launcher/stop',{method:'POST'})
   if(response.status===409)throw Error((await response.json()).error)
   if(!response.ok)throw Error('Không thể dừng máy chủ. Hãy thử lại.')
   channel.postMessage('stopped')
   showClosed()
  }
 }
})()

function exitStudio(){
 const activity={record:'ghi thao tác',pick:'chọn phần tử',check:'kiểm tra phần tử'}[S.job.mode]||'chạy kiểm thử'
 if(S.job.busy)return popup('Chưa thể thoát',`Đang ${activity}. Hãy đợi hoàn tất hoặc bấm Dừng trước khi thoát.`)
 if(editorTab)return popup('Phiên Chrome vẫn đang mở','Hãy vào Kịch bản kiểm thử và bấm <b>Kết thúc phiên</b> trước khi thoát.')
 popup('Thoát QA Studio?','Máy chủ nội bộ sẽ dừng cho tất cả các tab. Dữ liệu đã lưu được giữ nguyên.',
  studioSession.stop,{submitLabel:'Thoát',danger:true,refreshAfterSave:false})
}
