"""Exercise dialogs against local HTML and a stub API, without project data."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def test_dialogs():
    html=(Path(__file__).parents[1]/'web'/'index.html').read_text(encoding='utf8')
    state=dict(project='default',projects=[dict(id='default',name='Hệ thống 1022')],
               job=dict(busy=False,steps=[],message=''),timeouts=dict(load=30,element=10,url=30),
               env=[],archived=[],accounts=[],bugs=[],cases=[],docs=[],sources=[],runs=[],suites=[],policy=dict(auto=False))
    saved=[]
    selection={}
    release=dict(current='1.2.0',available=True,latest='1.2.1',package=True,notes='Release notes')
    checks=[]
    def respond(route):
        asset=route.request.url.removeprefix('http://localhost/')
        if asset in ('locator-risk.js','studio.js','updates.js','telegram.js','studio.css'):
            mime='text/css' if asset.endswith('.css') else 'text/javascript'
            return route.fulfill(content_type=mime+'; charset=utf-8',path=Path(__file__).parents[1]/'web'/asset)
        if asset.startswith('update/'):
            checks.append(asset)
            return route.fulfill(json=release)
        if asset.startswith('launcher/'):
            return route.fulfill(json=dict(focus=False))
        if route.request.url=='http://localhost/':
            return route.fulfill(content_type='text/html; charset=utf-8',body=html)
        if route.request.url=='http://localhost/api':
            data=route.request.post_data_json
            if data['op'] in ('testAI','saveAI'):
                assert data['key']=='fake-test'
                return route.fulfill(json=dict(ai=True,aiSaved=True,aiEnv=False))
            if data['op']=='ai': return route.fulfill(json=[['Bấm','Lưu đơn','']])
            if data['op']=='state': return route.fulfill(json=state)
            if data['op']=='environmentCatalog':
                return route.fulfill(json=dict(items=[dict(id='demo',name='Demo',project='default'),
                    dict(id='prod',name='Prod',project='default'),dict(id='extra',name='Demo',project='second')]))
            if data['op']=='telegramChats': return route.fulfill(json=dict(chats=[dict(id='-123',name='QA')]))
            if data['op']=='testTelegram': return route.fulfill(json={})
            if data['op'] in ('pick','check'):
                selection.clear()
                if data['action']=='Lưu biến':
                    if data['op']=='pick':
                        selection.update(capture=True,options=[],row='xpath=//tr[td=__QA_ROW_KEY__]//a',preview='DH-567')
                    else:
                        assert data['preview'] and data['query']=='xpath=//tr[td="{{ma_pa}}"]//a'
                        selection.update(preview='DH-567')
                return route.fulfill(json=dict(token='test',editorKey='demo'))
            if data['op']=='inspectStatus':
                if selection:return route.fulfill(json=dict(busy=False,message='OK',result=selection))
                return route.fulfill(json=dict(busy=False,message='OK',result=dict(
                    options=['role=link|INV-000421','css=[data-testid=invoice]'],risks=['id','code'])))
            if data['op']=='editorStatus': return route.fulfill(json=dict(active=True))
            if data['op']=='endEditor': return route.fulfill(json={})
            saved.append(data)
            return route.fulfill(json={})
        route.abort()

    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1200,height=720))
        page.route('**/*',respond)
        page.set_default_timeout(3000)
        errors=[]
        page.on('pageerror',lambda err:errors.append(str(err)))
        page.goto('http://localhost/')
        page.wait_for_function('!!S')
        page.locator('#updateBadge').click()
        assert page.locator('#updatePanel').get_by_text('Release notes').is_visible()
        install=page.get_by_role('button',name='Cập nhật ngay')
        assert install.is_visible()
        release.update(available=False,latest='1.2.0')
        page.evaluate("studioUpdates.check('auto')")
        assert not page.locator('#updateCurrent').is_visible() and not install.count()
        page.evaluate("Promise.all([studioUpdates.check(),studioUpdates.check()])")
        assert checks.count('update/check')==1
        assert page.locator('#currentRelease').inner_text()=='v1.2.0'
        page.get_by_role('button',name='Đã hiểu').click()
        release.update(warning='Không thể kiểm tra phiên bản.')
        page.evaluate("studioUpdates.check()")
        assert page.locator('#updatePanel .update-warning').is_visible()
        assert not page.locator('#updateCurrent').is_visible()
        release.update(warning='',latest='1.1.0')
        page.evaluate("studioUpdates.check()")
        assert 'mới hơn bản phát hành' in page.locator('#updatePanel').inner_text()
        assert not page.locator('#updateCurrent').is_visible()
        page.evaluate("S.env=[{id:'demo',name:'Demo'},{id:'prod',name:'Prod'}];go('settings')")
        page.get_by_role('button',name='Trợ lý AI',exact=True).click()
        panel=page.locator('#view .ai-settings')
        panel.locator('input').fill('fake-test')
        panel.get_by_role('button',name='Kiểm tra kết nối').click()
        panel.get_by_text('Kết nối thành công.').wait_for()
        panel.get_by_role('button',name='Lưu cấu hình').click()
        panel.get_by_text('Thay đổi',exact=True).wait_for()
        assert not panel.locator('input').count()
        page.get_by_role('button',name='Telegram',exact=True).click()
        page.evaluate("S.projects.push({id:'second',name:'Dự án thứ hai'})")
        page.get_by_text('Thiết lập Telegram',exact=True).click()
        tg=page.locator('.tg-form')
        tg.wait_for()
        for width in (375,1200):
            page.set_viewport_size(dict(width=width,height=720))
            assert tg.evaluate('el=>el.scrollWidth<=el.clientWidth+1')
        assert not tg.locator('input[name=photo]').is_checked()
        assert not tg.locator('input[name=excel]').is_checked()
        tg.locator('[name=botToken]').fill('fake')
        tg.get_by_text('Tìm Chat ID',exact=True).click()
        tg.locator('#tgChats').select_option('-123')
        tg.get_by_text('Gửi thử',exact=True).click()
        tg.get_by_text('Đã gửi tin thử.',exact=False).wait_for()
        for master,list_id in [('tgAllProjects','tgProjects'),('tgAll','tgEnvs')]:
            box=tg.locator('#'+master)
            items=tg.locator('#'+list_id)
            arrow=tg.locator(f'button[aria-controls="{list_id}"]')
            hidden=items.is_hidden()
            box.check()
            assert items.is_hidden()==hidden
            if not hidden: arrow.click()
            arrow.click()
            assert box.is_checked() and items.is_visible()
            assert items.locator('input:checked:enabled').count()==2
            items.locator('input:enabled').last.uncheck()
            assert not box.is_checked()
            arrow.click()
            assert items.is_hidden() and arrow.get_attribute('aria-expanded')=='false'
            assert items.locator('input:checked:enabled').count()==1
        tg.locator('button[aria-controls=tgProjects]').click()
        tg.locator('[name=projectIds][value=second]').check()
        assert tg.locator('[name=envs][value=extra]').is_enabled()
        tg.locator('button[aria-controls=tgEnvs]').click()
        tg.locator('[name=envs][value=extra]').uncheck()
        tg.locator('[name=enabled]').check()
        page.get_by_role('button',name='Lưu cấu hình',exact=True).click()
        page.locator('#modal').wait_for(state='hidden')
        assert saved[-1]['chat']=='-123' and saved[-1]['envs']==['demo']
        assert saved[-1]['projectIds']==['default','second'] and not saved[-1]['allProjects']
        assert saved[-1]['enabled'] and not saved[-1]['photo']
        page.reload()
        page.wait_for_function('!!S')
        page.evaluate("""() => {
            S.cases=['Tạo phản ánh','Login 1022'].map((name,i)=>({name,id:String(i),steps:[]}))
            go('cases')
        }""")
        for width in (1200,375):
            page.set_viewport_size(dict(width=width,height=720))
            groups=page.locator('.case-actions')
            assert groups.count()==2
            for group in groups.all():
                edit=group.locator('button').bounding_box()
                menu=group.locator('select').bounding_box()
                assert edit['y']==menu['y'] and edit['height']==menu['height']==34
                assert menu['x']-edit['x']-edit['width']==6
        page.set_viewport_size(dict(width=1200,height=720))
        page.evaluate("go('docs');documentForm()")
        modal=page.locator('#modal')
        assert modal.evaluate('d=>d.scrollHeight<=d.clientHeight+1')
        modal.locator('[type=submit]').click()
        assert modal.locator('.field-error').count()==2
        page.locator('#docName').fill('Quy trình')
        page.locator('#docLink').fill('https://docs.google.com/document/d/demo')
        assert 'Google Docs' in page.locator('#docHint').inner_text()
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['op']=='save' and saved[-1]['name']=='Quy trình'
        page.evaluate('documentForm()')
        page.locator('[data-mode=file]').click()
        assert modal.evaluate('d=>d.scrollHeight<=d.clientHeight+1')
        def drop(filename):
            page.locator('.file-drop').evaluate("""(node,name)=>{
                const dt=new DataTransfer()
                dt.items.add(new File(['sample'],name))
                node.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}))
            }""",filename)
        drop('invalid.txt')
        assert modal.locator('.field-error').count()==1
        drop('Mẫu.docx')
        assert page.locator('#docName').input_value()=='Mẫu'
        page.locator('#docFile').set_input_files(dict(name='Quy trình.pdf',mimeType='application/pdf',buffer=b'example'))
        assert page.locator('#docName').input_value()=='Quy trình'
        page.locator('#docName').fill('Tên tự nhập')
        drop('Tên khác.pdf')
        assert page.locator('#docName').input_value()=='Tên tự nhập'
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['op']=='upload' and 'url' not in saved[-1]
        assert saved[-1]['filename']=='Tên khác.pdf' and saved[-1]['name']=='Tên tự nhập'
        page.set_viewport_size(dict(width=375,height=600))
        for ready in (False,True):
            page.evaluate('ready=>{S.ai=ready;edit()}',ready)
            ai=modal.locator('.assistant-help')
            assert ai.locator('.pill').inner_text()==('Đã cấu hình' if ready else 'Chưa cấu hình')
            ai.locator('summary').first.click()
            if ready:
                ai.locator('#promptText').fill('Sửa nút lưu')
                ai.get_by_role('button',name='Gửi và đề xuất').click()
                ai.get_by_text('Lưu đơn',exact=True).wait_for()
            else:
                assert not ai.locator('#promptText').count()
                modal.locator('[name=name]').fill('Bản nháp')
                ai.get_by_text('Đi đến cài đặt AI').click()
                settings=page.locator('#aiDialog')
                assert settings.evaluate('d=>d.scrollWidth<=d.clientWidth+1')
                settings.locator('input').fill('fake-test')
                settings.get_by_role('button',name='Lưu cấu hình').click()
                settings.wait_for(state='hidden')
                assert modal.locator('[name=name]').input_value()=='Bản nháp'
                assert ai.locator('#promptText').is_visible()
                modal.locator('[name=name]').fill('')
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1')
            modal.locator('.popup-actions .cancel').click()
        for action in ["documentForm()", "projectForm(false)", "timeoutDialog()", "openImport('cases')",
                       "page='accounts';manage()", "page='env';manage()", "page='bugs';manage()", "edit()"]:
            page.evaluate(action)
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1'),action
            assert modal.locator('.popup-actions .cancel').count()==1
            modal.locator('.popup-actions .cancel').click()
            modal.wait_for(state='hidden')
        page.evaluate("""() => {
            S.env=[{id:'staging',name:'Staging',url:'http://localhost/demo'},{id:'prod',name:'Prod'}]
            S.variables=[
              {envId:'staging',name:'ma_pa',value:'PA001'},
              {envId:'staging',name:'hidden',sensitive:true,value:'never show'},
              {envId:'prod',name:'prod_only',value:'PA002'},
              {project:'other',envId:'staging',name:'other_project',value:'PA003'}]
            S.cases=[{id:'sample',name:'Kiểm tra',envId:'staging',steps:[
              ['Lưu biến','css=#value','code'],['Nhập','css=#query','{{code}}'],
              ['Bằng','css=#status','OK'],['Thấy','Home',''],['Chờ cố định','','1'],
              ['Tải tệp lên','css=#file','Ảnh'],['Tích','css=#check','']]}]
            edit('sample')
        }""")
        for width in (375,820,980,1024,1366):
            page.set_viewport_size(dict(width=width,height=780))
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1'),width
            assert page.locator('.step').evaluate_all(
                'steps=>steps.every(e=>e.scrollWidth<=e.clientWidth+2)'),width
            assert page.locator('.step-heading').is_visible()==(width>=980)
            if width>=980:
                assert page.locator('.step').nth(1).bounding_box()['height']<=48
                assert page.locator('.step .target-field').nth(1).evaluate(
                    'e=>e.clientWidth-parseFloat(getComputedStyle(e.querySelector("input")).paddingRight)>100')
        ref=page.locator('#valueSource1')
        assert not page.locator('.capture-extra input').is_visible()
        page.locator('.capture-pick').click()
        review=page.locator('#match0')
        review.locator('output').wait_for()
        assert review.locator('output').inner_text()=='DH-567'
        assert page.evaluate('draft[0][1]')=='css=#value'
        review.locator('select').select_option('{{ma_pa}}')
        review.get_by_text('Xem thử dòng',exact=True).click()
        review.get_by_text('Áp dụng',exact=True).click()
        assert page.evaluate('draft[0][1]')=='xpath=//tr[td="{{ma_pa}}"]//a'
        page.evaluate("""() => {
            draft[0][1]='xpath=//tr[./*[self::td or @role="rowheader"][normalize-space(.)="{{ma_pa}}"]]//a'
            draw()
        }""")
        assert 'Dòng có ô bằng {{ma_pa}}' in page.locator('#locatorNote0').inner_text()
        page.evaluate("reviewCapture(0,$('match0'),{options:['css=#value'],preview:'NEW-456'})")
        review.get_by_text('Áp dụng',exact=True).click()
        assert page.evaluate('draft[0][1]')=='css=#value'
        page.evaluate('endEditor()')
        target=page.locator('.target-field input').nth(1)
        page.locator('.step').nth(1).get_by_title('Chọn trên website').click()
        page.locator('#match1 .locator-alert.avoided').wait_for()
        assert target.input_value()=='css=[data-testid=invoice]'
        assert 'ID' in page.locator('#match1 .locator-alert').inner_text()
        page.locator('#match1 summary').click()
        page.locator('#match1 select').select_option('1')
        assert target.input_value()=='role=link|INV-000421'
        assert 'mã bản ghi' in page.locator('#match1 .locator-alert').inner_text()
        page.evaluate('endEditor()')
        target.fill('role=link|{{ma_pa}}')
        assert page.locator('#match1 .locator-alert').count()==0
        target.fill('css=#mat-input-25')
        assert 'ID' in page.locator('#match1 .locator-alert').inner_text()
        target.fill('css=button[data-code=PA001]')
        page.locator('#locatorNote1').get_by_text('Dùng biến',exact=True).click()
        assert target.input_value()=='css=button[data-code="{{ma_pa}}"]'
        target.fill('role=link|PA001')
        page.locator('#locatorNote1').get_by_text('Dùng biến',exact=True).click()
        assert target.input_value()=='role=link|{{ma_pa}}'
        target.fill('role=link|Đơn PA001')
        target.evaluate("el=>el.setSelectionRange(el.value.length-5,el.value.length)")
        page.get_by_label('Biến đối tượng bước 2').click()
        refs=page.locator('#refPicker')
        for word in ('hidden','user','pass','prod_only','other_project'):
            assert word not in refs.inner_text(),word
        refs.get_by_text('code',exact=True).click()
        assert target.input_value()=='role=link|Đơn {{code}}'
        target.fill('css=#query')
        assert ref.locator('select').input_value()=='dynamic'
        assert ref.locator('.ref-trigger span').inner_text()=='code'
        ref.locator('button').click()
        picker=page.locator('#refPicker')
        picker.wait_for()
        assert 'code' in picker.inner_text() and 'ma_pa' not in picker.inner_text()
        page.keyboard.press('Escape')
        ref.locator('select').select_option('ref')
        text=picker.inner_text()
        assert 'code' not in text
        for word in ('user','pass','ma_pa','PA001','hidden','••••••'):
            assert word in text,word
        for word in ('prod_only','other_project','never show'):
            assert word not in text,word
        picker.locator('input').fill('ma_')
        assert picker.locator('button').count()==1
        picker.locator('input').press('Enter')
        assert page.evaluate('draft[1][2]')=='{{ma_pa}}'
        page.locator('#inspectEnv').select_option('prod')
        assert ref.locator('.missing-ref').count()==1
        ref.locator('button').click()
        assert 'prod_only' in picker.inner_text() and 'ma_pa' not in picker.inner_text()
        page.keyboard.press('Escape')
        assert modal.is_visible()
        page.locator('#inspectEnv').select_option('staging')
        assert ref.locator('.missing-ref').count()==0
        check=page.locator('.step').nth(2)
        assert check.locator('select').first.input_value()=='Kiểm tra'
        check.locator('select').nth(1).select_option('Chứa')
        assert check.locator('.step-value input').input_value()=='OK'
        mode=check.locator('.step-value select')
        mode.select_option('ref')
        assert 'Tài khoản' not in picker.inner_text()
        page.keyboard.press('Escape')
        modal.locator('[type=submit]').click()
        assert 'Hãy chọn biến' in modal.locator('.popup-error').inner_text()
        check.locator('.ref-trigger').click()
        picker.get_by_text('ma_pa',exact=True).click()
        assert not modal.locator('.popup-error').text_content()
        mode.select_option('manual')
        assert check.locator('.step-value input').input_value()=='OK'
        mode.select_option('ref')
        assert page.evaluate('draft[2][2]')=='{{ma_pa}}'
        page.keyboard.press('Escape')
        mode.select_option('manual')
        assert not page.locator('#checkWarning').is_visible()
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['steps'][2]==['Chứa','css=#status','OK']
        assert saved[-1]['steps'][1]==['Nhập','css=#query','{{ma_pa}}']
        page.evaluate("""()=>{
            S.env=[{id:'staging',name:'Stage'}]
            S.variables=['order_id','alternate'].map(name=>({name,value:'PA001',envId:'staging'}))
            S.job.recordEnv='staging'
            S.job.steps=[['Thấy','role=gridcell|PA001',''],['Bấm','role=link|PA001','']]
            edit(null,true)
        }""")
        assert page.locator('#locatorNote1 option').count()==2
        page.locator('#locatorNote1 select').select_option('1')
        page.locator('#locatorNote1').get_by_text('Dùng biến',exact=True).click()
        page.locator('#locatorNote0').get_by_text('Giữ cố định',exact=True).click()
        assert page.evaluate('draft.map(s=>s[1])')==['role=gridcell|PA001','role=link|{{alternate}}']
        modal.locator('[name=name]').fill('Recorded')
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        page.evaluate("config.env='staging'; S.env=[{id:'staging',name:'Staging',url:'http://localhost/demo'}]; S.cases=[{id:'sample',envId:'staging',steps:[['Tải tệp lên','css=#file','Ảnh']]}]; start('run',['sample'])")
        modal.locator('input[type=file]').set_input_files(dict(name='demo.txt',mimeType='text/plain',buffer=b'abc'))
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['files']==[dict(key='Ảnh',name='demo.txt',content='YWJj')]
        page.evaluate("""() => {
            S.env=[{id:'s',name:'Staging',url:'http://localhost/demo'}]
            S.cases=[{id:'c',name:'Upload',envId:'s',steps:[['Bấm','css=#file',''],['Thấy','OK','']]}]
            edit('c')
        }""")
        row=page.locator('.step').first
        row.locator('select').first.select_option('Tải tệp lên')
        assert row.locator('select').nth(1).input_value()=='fixed'
        row.locator('select').nth(1).select_option('ask')
        assert row.locator('.step-value input').get_attribute('type')!='file'
        row.locator('select').nth(1).select_option('fixed')
        row.locator('input[type=file]').set_input_files(dict(name='abc.txt',mimeType='text/plain',buffer=b'abc'))
        page.evaluate('moveStep(0,1)')
        assert page.locator('.fixed-picker span').inner_text()=='abc.txt'
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['fixedFiles']=={'1':{'content':'YWJj'}},saved[-1]
        assert saved[-1]['steps'][1]==['Tải tệp lên','css=#file','abc.txt']
        page.evaluate("""() => {
            config.env='s'
            S.env=[{id:'s',name:'Staging',url:'http://localhost/demo'}]
            S.cases=[{id:'c',envId:'s',steps:[['Tải tệp lên','css=#file','abc.txt']],fixedFiles:{0:'saved'}}]
            return start('run',['c'])
        }""")
        assert saved[-1]['op']=='run' and 'files' not in saved[-1]
        page.evaluate("""()=>{
            S.env=[{id:'s',name:'Demo',url:'https://shop.example/'}]
            edit('',false,{envId:'s',name:'URL',steps:[['Chờ chuyển trang','/items/123456','']]})
        }""")
        field=modal.locator('.target-field input').first
        notice=modal.locator('.url-advice')
        assert notice.locator('code').inner_text()=='/items/*'
        notice.get_by_text('Giữ nguyên',exact=True).click()
        assert field.input_value()=='/items/123456' and not notice.count()
        page.evaluate('draw()')
        assert not notice.count()
        field.fill('https://shop.example/vi/chi-tiet/6b2dd60a3e6d01606f676e00')
        assert notice.locator('code').inner_text()=='/vi/chi-tiet/*',ascii(notice.inner_text())
        for width in (375,820,1366):
            page.set_viewport_size(dict(width=width,height=780))
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1'),width
        field.fill('/orders/550e8400-e29b-41d4-a716-446655440000/edit?view=private#tab')
        assert 'private' not in notice.inner_text()
        notice.get_by_text('Áp dụng',exact=True).click()
        assert field.input_value()=='/orders/*/edit?view=private#tab'
        assert not notice.count()
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['steps'][0][1]=='/orders/*/edit?view=private#tab'
        page.evaluate("""() => {
            S.env=[{id:'s',name:'Demo',url:'https://shop.example/'}]
            edit('',false,{envId:'s',name:'Notes',steps:[['Thấy','Home',''],['Bấm','OK','']]})
        }""")
        modal.get_by_text('＋ Ghi chú',exact=True).click()
        modal.get_by_label('Ghi chú 1',exact=True).fill('Đăng nhập')
        grip=modal.locator('.editor-note .step-grip')
        grip.drag_to(modal.locator('.step').first)
        assert page.evaluate('caseNotes[0].at')==0
        modal.locator('.note-toggle').click()
        assert modal.locator('.step:visible').count()==0
        modal.locator('.note-toggle').click()
        modal.get_by_label('Tùy chọn bước 2').select_option('note')
        modal.get_by_label('Ghi chú 2',exact=True).fill('Kiểm tra')
        modal.get_by_text('Thu gọn tất cả',exact=True).click()
        assert modal.locator('.step:visible').count()==0
        modal.get_by_text('Mở rộng tất cả',exact=True).click()
        assert modal.locator('.step:visible').count()==2
        modal.locator('.note-toggle').first.click()
        assert modal.locator('.step:visible').count()==1
        for width in (375,1366):
            page.set_viewport_size(dict(width=width,height=780))
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1'),width
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['notes']==[dict(at=0,text='Đăng nhập'),dict(at=1,text='Kiểm tra')]
        assert saved[-1]['steps']==[['Thấy','Home',''],['Bấm','OK','']]
        page.evaluate("""copy=>{
            S.env=[{id:'s',name:'Demo',url:'https://shop.example/'}]
            edit('',false,{...copy,envId:'s'})
        }""",saved[-1])
        assert modal.get_by_label('Ghi chú 2',exact=True).input_value()=='Kiểm tra'
        modal.locator('.editor-note .step-grip').last.press('ArrowDown')
        assert page.evaluate('caseNotes[1].at')==2
        modal.get_by_label('Ghi chú 1',exact=True).fill('Đã sửa')
        page.once('dialog',lambda dialog:dialog.accept())
        modal.get_by_label('Xóa ghi chú 2',exact=True).click()
        modal.locator('[type=submit]').click()
        modal.wait_for(state='hidden')
        assert saved[-1]['notes']==[dict(at=0,text='Đã sửa')]
        assert saved[-1]['steps']==saved[-2]['steps']
        page.evaluate("edit('',false,{name:'Chưa kiểm tra',steps:[['Bấm','OK','']]})")
        assert page.locator('#checkWarning').is_visible()
        page.locator('#checkWarning button').click()
        assert not page.locator('#checkWarning').is_visible()
        assert page.locator('.step').last.locator('select').first.input_value()=='Kiểm tra'
        assert not errors,errors
        browser.close()
        print('Dialog checks OK')


if __name__=='__main__':
    test_dialogs()
