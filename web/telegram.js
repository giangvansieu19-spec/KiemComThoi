const telegramModes=[
 {id:'fail',name:'Chỉ khi có lỗi'},
 {id:'all',name:'Sau mỗi lượt chạy'},
 {id:'flow',name:'Khi hoàn tất lượt chạy theo luồng'}
]
function telegramPanel(){
 const t=S.telegram||{},names=t.envLabels||[]
 const selected=[...S.projects,...(S.archived||[])].filter(p=>t.projectIds?.includes(p.id))
 const scope=t.allProjects?'Tất cả dự án, kể cả dự án mới':selected.map(p=>p.name).join(', ')||'Chưa chọn dự án'
 return box(`<div class=tg-head>
  <svg viewBox="0 0 40 40" aria-hidden=true><circle cx="20" cy="20" r="20" fill="#208cca"/><path fill="white" d="M8 19 31 9 26 31 18 24 15 27 15 22 26 14 13 21Z"/></svg>
  <h2>Thông báo Telegram</h2><span class="pill ${t.enabled?'ok':'idle'}">${t.enabled?'Đang bật':'Đang tắt'}</span></div>
  <b>${t.saved?'Áp dụng cho · '+esc(scope):'Một bot dùng chung cho nhiều dự án'}</b>
  ${t.saved&&!t.allProjects&&!t.projectIds?.includes(currentProject)?'<p>Dự án hiện tại chưa được chọn.</p>':''}
  <p>${t.saved?esc(telegramModes.find(m=>m.id===t.mode)?.name)+' · '+esc(names.join(', ')||'Tất cả môi trường')+'<br>Chat ID · '+(t.chat?'••••'+esc(t.chat.slice(-4)):'Chưa nhập'):'Nhận một tin tổng hợp sau khi chạy kịch bản hoặc nhiều luồng. Mặc định chỉ báo khi có lỗi.'}</p>
  ${t.status?'<p role=status>'+esc(t.status)+'</p>':''}
  <div class=row>${t.invalid?btn('Đặt lại kết nối','forgetTelegram()','red'):`<button class=primary onclick="editTelegram()" ${S.job.busy?'disabled':''}>${t.saved?'Chỉnh sửa kết nối':'Thiết lập Telegram'}</button>`}
  ${t.saved?'<button class=red onclick="forgetTelegram()">Xóa kết nối</button>':''}</div>
  <details ${t.saved?'':'open'}><summary>Cách tạo bot và lấy Chat ID</summary><ol>
  <li>Mở <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a> trên Telegram. Gửi <code>/newbot</code>, đặt tên và sao chép token vào ô Bot Token.</li>
  <li>Chat riêng · Mở bot vừa tạo và gửi <code>/start</code>. Nhóm · Thêm bot vào nhóm, cấp quyền gửi và gửi <code>/qa_id@ten_bot</code> với tên bot của bạn.</li>
  <li>Bấm <b>Tìm Chat ID</b> và chọn đúng cuộc trò chuyện. Nếu bot đã dùng webhook hoặc không có tin nhắn mới, nhập Chat ID trực tiếp, giữ dấu trừ của nhóm.</li>
  <li>Bấm <b>Gửi thử</b>, kiểm tra tin nhắn ở đúng nơi, sau đó bật thông báo và lưu.</li></ol>
  <small>Chỉ dùng bot bạn quản lý. Token được mã hóa trên máy Windows này và không nằm trong bản sao ZIP.</small></details>`,'tg-card')
}
async function forgetTelegram(){
 if(!confirm(S.telegram.multipleLegacy?'Xóa kết nối riêng của dự án hiện tại?':'Xóa kết nối Telegram trên máy và ngừng thông báo cho tất cả dự án?'))return
 await send({op:'forgetTelegram'});await refresh()
}
function telegramScope(title,unit,master,list,name,items,ids,all){
 const option=item=>`<label><input type=checkbox name="${name}" value="${esc(item.id)}" ${all||ids.includes(item.id)?'checked':''}> ${esc(item.name)}${item.archived?' (đã lưu trữ)':''}</label>`
 const choices=list==='tgEnvs'?items.map(group=>`<div class=tg-group data-project="${esc(group.id)}"><b>${esc(group.name)}</b>${group.items.map(option).join('')}</div>`).join(''):items.map(option).join('')
 return `<fieldset><legend>${title}</legend>
  <div class=tg-scope>
   <label><input id="${master}" type=checkbox ${all?'checked':''}> Tất cả ${unit}, kể cả ${unit} mới</label>
   <button type=button aria-controls="${list}" aria-expanded="${!all}" aria-label="Danh sách ${unit}"></button>
  </div>
  <div id="${list}" class=tg-list ${all?'hidden':''}>${choices||'<small>Chưa có '+unit+'.</small>'}</div>
 </fieldset>`
}
function bindTelegramScope(header){
 const master=header.querySelector('input'),toggle=header.querySelector('button')
 const list=$(toggle.getAttribute('aria-controls'))
 toggle.onclick=()=>{
  list.hidden=!list.hidden
  toggle.setAttribute('aria-expanded',String(!list.hidden))
 }
 master.onchange=()=>{
  for(const item of list.querySelectorAll('input'))item.checked=master.checked
 }
 // Selecting existing items individually never subscribes to future items.
 list.onchange=()=>{master.checked=false}
}
async function editTelegram(){
 const project=currentProject
 const {items}=await send({op:'environmentCatalog'})
 if(project!==currentProject||$('modal').open)return
 const t=S.telegram||{},envs=t.envs||[]
 const ids=t.projectIds||[currentProject],projects=[...S.projects,...(S.archived||[]).filter(p=>ids.includes(p.id))]
 const groups=projects.map(p=>({...p,items:items.filter(e=>e.project===p.id)})).filter(g=>g.items.length)
 const check=(name,label,checked)=>`<label><input type=checkbox name="${name}" ${checked?'checked':''}> ${label}</label>`
 popup('Thông báo Telegram',`<div class=tg-form>
  <div class=tg-enable>${check('enabled','Bật thông báo Telegram',t.enabled)}</div>
  ${t.multipleLegacy?'<strong>Khi lưu, kết nối chung sẽ thay thế các kết nối riêng của từng dự án.</strong>':''}
  <label>Bot Token<input name=botToken type=password autocomplete=new-password spellcheck=false placeholder="${t.saved?'Để trống để giữ token đã lưu':'Dán token từ BotFather'}"></label>
  <div class=tg-chat><label>Chat ID<input name=chat autocomplete=off value="${esc(t.chat||'')}" placeholder="Ví dụ -1001234567890"></label>
   <button type=button onclick="tryTelegram(this,'telegramChats')">Tìm Chat ID</button></div>
  <select hidden id=tgChats aria-label="Chọn cuộc trò chuyện" onchange="this.form.elements.chat.value=this.value"></select>
  <div class=row><button type=button onclick="tryTelegram(this,'testTelegram')">Gửi thử</button><span id=tgStatus class=grow role=status></span></div>
  ${telegramScope('Áp dụng cho dự án','dự án','tgAllProjects','tgProjects','projectIds',projects,ids,t.allProjects)}
  <label>Điều kiện gửi<select name=mode>${opts(telegramModes,t.mode||'fail')}</select></label>
  ${telegramScope('Môi trường','môi trường','tgAll','tgEnvs','envs',groups,envs,!envs.length)}
  <fieldset><legend>Nội dung</legend>${check('details','Hiện bước lỗi và nhóm lỗi',t.details!==false)}
   ${check('photo','Gửi một ảnh lỗi đã đánh dấu',t.photo)}
   ${check('excel','Gửi Excel tóm tắt kết quả',t.excel)}
   <small>Tin nhắn có tên dự án, môi trường và luồng. Chi tiết lỗi và Excel có tên kịch bản. Ảnh có thể chứa dữ liệu trên màn hình. Chỉ bật khi được phép chia sẻ. Lượt chạy nhạy cảm sẽ bỏ qua ảnh.</small>
  </fieldset></div>`,async d=>{
   const form=new FormData($('form')),allProjects=$('tgAllProjects').checked
   const projectIds=allProjects?[]:form.getAll('projectIds')
   if(!allProjects&&!projectIds.length)throw Error('Hãy chọn ít nhất một dự án.')
   const envs=$('tgAll').checked?[]:form.getAll('envs')
   if(!$('tgAll').checked&&!envs.length)throw Error('Hãy chọn ít nhất một môi trường.')
   await send({op:'saveTelegram',botToken:d.botToken,chat:d.chat,mode:d.mode,envs,allProjects,projectIds,
    enabled:!!d.enabled,details:!!d.details,photo:!!d.photo,excel:!!d.excel})
   notify('Đã lưu cấu hình Telegram')
  },{subtitle:'Một kết nối chung cho các dự án được chọn',submitLabel:'Lưu cấu hình'})
 $('form').querySelectorAll('.tg-scope').forEach(bindTelegramScope)
 function filterGroups(){
  const selected=new FormData($('form')).getAll('projectIds')
  for(const group of $('tgEnvs').querySelectorAll('.tg-group')){
   group.hidden=!$('tgAllProjects').checked&&!selected.includes(group.dataset.project)
   for(const item of group.querySelectorAll('input'))item.disabled=group.hidden
  }
 }
 $('tgAllProjects').closest('fieldset').addEventListener('change',filterGroups)
 filterGroups()
 const field=$('form').elements.botToken
 field.oninput=()=>{$('tgChats').hidden=true;$('tgStatus').textContent=''}
 $('modal').addEventListener('close',()=>{field.value=''},{once:true})
}
async function tryTelegram(button,op){
 const form=button.form,status=$('tgStatus'),select=$('tgChats')
 status.classList.remove('failed')
 status.textContent='Đang kết nối…'
 const controls=[...form.querySelectorAll('.tg-form button,button[type=submit]')]
 controls.forEach(b=>b.disabled=true)
 try{
  const result=await send({op,botToken:form.elements.botToken.value,chat:form.elements.chat.value})
  if(!status.isConnected)return
  if(op==='testTelegram'){status.textContent='Đã gửi tin thử. Kiểm tra Telegram.';return}
  select.hidden=!result.chats.length
  select.innerHTML='<option value="">Chọn cuộc trò chuyện</option>'+opts(result.chats.map(c=>({id:c.id,name:c.name+' · '+c.id})),'')
  status.textContent=result.chats.length?'Chọn đúng cuộc trò chuyện ở trên.':'Chưa tìm thấy. Gửi /start hoặc /qa_id@ten_bot rồi thử lại.'
 }catch(e){status.classList.add('failed');status.textContent=e.message}
 finally{controls.forEach(b=>b.disabled=false)}
}
