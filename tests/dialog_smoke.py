"""Exercise dialogs against local HTML and a stub API, without project data."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def test_dialogs():
    html=(Path(__file__).parents[1]/'web'/'index.html').read_text(encoding='utf8')
    state=dict(project='default',projects=[dict(id='default',name='Hệ thống 1022')],
               job=dict(busy=False,steps=[],message=''),timeouts=dict(load=30,element=10,url=30),
               env=[],archived=[],accounts=[],bugs=[],cases=[],docs=[],sources=[],runs=[],suites=[])
    saved=[]
    def respond(route):
        if route.request.url=='http://localhost/':
            return route.fulfill(content_type='text/html; charset=utf-8',body=html)
        if route.request.url=='http://localhost/api':
            data=route.request.post_data_json
            if data['op']=='state': return route.fulfill(json=state)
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
        for width in (375,820,1024,1366):
            page.set_viewport_size(dict(width=width,height=780))
            assert modal.evaluate('d=>d.scrollWidth<=d.clientWidth+1'),width
            assert page.locator('.step').evaluate_all(
                'steps=>steps.every(e=>e.scrollWidth<=e.clientWidth+2)'),width
        ref=page.locator('#valueSource1')
        assert ref.locator('select').input_value()=='ref'
        assert ref.locator('.ref-trigger span').inner_text()=='code'
        ref.locator('button').click()
        picker=page.locator('#refPicker')
        picker.wait_for()
        text=picker.inner_text()
        for word in ('code','user','pass','ma_pa','PA001','hidden','••••••'):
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
