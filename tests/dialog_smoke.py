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
        assert not errors,errors
        browser.close()
        print('Dialog checks OK')


if __name__=='__main__':
    test_dialogs()
