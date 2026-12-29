const studioUpdates=(()=>{
 let state={},pending=false,message=''
 function isCurrent(){
  return !state.warning&&!!state.current&&state.current===state.latest
 }
 function statusText(){
  if(pending)return 'Đang kiểm tra phiên bản mới…'
  if(state.warning)return state.warning
  if(!state.latest)return 'Chưa kiểm tra phiên bản.'
  if(isCurrent())return 'Bạn đang dùng phiên bản mới nhất.'
  if(!state.available)return 'Bản đang dùng mới hơn bản phát hành v'+state.latest+'.'
  return state.package?'Có thể cập nhật lên v'+state.latest:'Đã có v'+state.latest+' nhưng chưa có gói cài đặt.'
 }
 function panel(){
  const tone=pending?'':state.warning?'update-warning':isCurrent()?'update-ok':''
  return '<section class="box update-card" id=updatePanel><h2>Cập nhật phần mềm</h2>'+
   '<p role=status>QA Studio v'+esc(state.current||S.version)+' · <span class="'+tone+'">'+esc(statusText())+'</span></p>'+
   (state.result?'<p class=update-result>'+esc(state.result)+'</p>':'')+
   (state.available&&state.notes?'<details open><summary>Thay đổi trong bản mới</summary><div class=release-notes>'+esc(state.notes)+'</div></details>':'')+
   '<fieldset '+(pending?'disabled':'')+'><label><input type=checkbox '+(state.auto!==false?'checked':'')+' onchange="studioUpdates.check(this.checked?\'on\':\'off\')"> Tự kiểm tra khi mở ứng dụng, tối đa mỗi 24 giờ</label>'+
   '<div class=row>'+(state.available&&state.package?btn('Cập nhật ngay','studioUpdates.install()','primary'):'')+
   btn('Kiểm tra cập nhật','studioUpdates.check()')+
   btn('Chọn gói ZIP đã ký',"$('releaseZip').click()")+
   '<input hidden id=releaseZip type=file accept=".zip" onchange="studioUpdates.install(this.files[0]);this.value=\x27\x27"></div></fieldset>'+
   '<small role=status>'+esc(message||(state.checked?'Lần kiểm tra gần nhất · '+new Date(state.checked*1000).toLocaleString('vi-VN'):''))+'</small></section>'
 }
 function draw(){
  const badge=$('updateBadge')
  badge.hidden=!(state.available&&state.package)
  badge.textContent=badge.hidden?'':'Có bản cập nhật v'+state.latest
  if($('updatePanel'))$('updatePanel').outerHTML=panel()
 }
 async function request(action,options={}){
  const res=await fetch('/update/'+action,{method:'POST',...options})
  if(!res.headers.get('content-type')?.includes('application/json'))throw Error('Không kết nối được dịch vụ cập nhật.')
  const data=await res.json()
  if(data.error||!res.ok)throw Error(data.error||'Không kiểm tra được bản cập nhật.')
  return data
 }
 async function check(action='check'){
  if(pending)return
  pending=true;message='';draw()
  try{
   state=await request(action)
   if(action==='check'&&isCurrent()&&$('updatePanel')&&!$('modal').open){
    $('currentRelease').textContent='v'+state.current
    $('updateCurrent').showModal()
   }
   if(sessionStorage.getItem('qaUpdating')&&state.result){
    sessionStorage.removeItem('qaUpdating');notify(state.result)
   }
  }catch(e){
   state={auto:state.auto,current:state.current,warning:'Không thể kiểm tra phiên bản. Vui lòng thử lại sau.'}
  }
  finally{pending=false;draw()}
 }
 async function install(file){
  if(pending||dirtyEditor()||$('modal').open)return
  if(file&&file.size>32*1024*1024)return alert('Gói ZIP vượt 32 MB.')
  const name=file?file.name:'v'+state.latest
  if(!confirm('Cập nhật QA Studio bằng '+name+'? Hãy lưu thay đổi và đóng các tab QA Studio khác. Ứng dụng sẽ sao lưu dữ liệu rồi tự khởi động lại.'))return
  const dialog=$('updateProgress'),note=dialog.querySelector('p')
  pending=true
  dialog.oncancel=e=>e.preventDefault()
  note.textContent='Đang xác minh gói cập nhật…'
  dialog.showModal()
  try{
   const headers={'X-Studio-Tab':studioSession.id}
   if(!file)headers['X-Release']=state.latest
   const {target}=await request('install',{headers,body:file||''})
   studioSession.pause();clearTimeout(timer)
   sessionStorage.setItem('qaUpdating',target)
   note.textContent='Đang sao lưu và cài đặt v'+target+'. Vui lòng giữ máy hoạt động.'
   for(let i=0;i<540;i++){
    await new Promise(resolve=>setTimeout(resolve,1000))
    try{
     const res=await fetch('/update/status',{method:'POST',signal:AbortSignal.timeout(2500)})
     if(res.ok&&(await res.json()).current)return location.reload()
    }catch{}
   }
   note.textContent='Chưa kết nối lại được. Hãy mở QA Studio.bat để kiểm tra và khôi phục nếu cần.'
  }catch(e){dialog.close();message=e.message;pending=false;draw()}
 }
 return {panel,check,install}
})()
