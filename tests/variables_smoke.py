"""Local browser test with synthetic case data, isolated storage and the demo site."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright
import app


def main():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        app.DATA=Path(folder)
        with app.closing(app.db()) as db:
            db.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        app.HOST=f'127.0.0.1:{server.server_port}'
        app.URL='http://'+app.HOST
        env=app.put('env',dict(name='Demo',url=app.URL+'/demo'))
        case=app.put('cases',dict(name='Test',envId=env['id'],steps=[
            ['Nhập','label=Khách hàng','{{ma_pa}}'],['Bấm','Tạo đơn',''],
            ['Bằng','css=p','Đã tạo đơn cho {{ma_pa}}','2']]))
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1240,height=800))
        page.set_default_timeout(5000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
        def submit():
            page.locator('#modal [type=submit]').click()
            page.locator('#modal').wait_for(state='hidden')
        try:
            page.goto(app.URL)
            page.wait_for_function('!!S')
            page.get_by_text('Dữ liệu kiểm thử',exact=True).click()
            page.locator('#sharedEnv').select_option(env['id'])
            page.get_by_text('＋ Thêm biến',exact=True).click()
            page.locator('#varName').fill('ma_pa')
            assert page.locator('#varPreview').inner_text()=='{{ma_pa}}'
            page.locator('#varValue').fill('PA001')
            submit()
            page.wait_for_function("S.variables.length===1")
            assert page.locator('.var-value').inner_text()=='PA001'
            assert page.locator('#variableRows').get_by_text('1 kịch bản',exact=True).count()==1
            page.evaluate('id=>edit(id)',case['id'])
            assert page.locator('#valueSource0 .ref-trigger span').inner_text()=='ma_pa'
            assert page.locator('#valueSource2 input').input_value()=='Đã tạo đơn cho {{ma_pa}}'
            page.locator('#valueSource0 button').click()
            page.locator('#refPicker').get_by_text('ma_pa',exact=True).click()
            assert page.locator('.step').first.locator('optgroup option[value="Lưu biến"]').count()==1
            page.locator('#modal .cancel').click()
            page.locator('#variableRows').get_by_text('Sửa',exact=True).click()
            page.locator('#varValue').fill('PA002')
            submit()
            page.wait_for_function("S.variables[0].value==='PA002'")
            def execute(n):
                page.evaluate("id=>{config.hidden=true;watch=false;return start('run',[id])}",case['id'])
                page.wait_for_function(f"S.runs.length==={n}&&!S.job.busy",timeout=20000)
                run=app.rows('runs')[0]
                assert run['status']=='Đạt',ascii(run['error'])
                return run
            assert execute(1)['metrics'][2]['actual']=='Đã tạo đơn cho PA002'
            page.locator('#variableRows').get_by_text('Sửa',exact=True).click()
            page.locator('input[name=sensitive]').check()
            page.locator('#varValue').fill('private-demo-test')
            submit()
            page.wait_for_function('S.variables[0].sensitive')
            assert 'private-demo-test' not in page.content()
            assert 'private-demo-test' not in str(app.rows('variables'))
            result=execute(2)
            assert result['protected'] and 'private-demo-test' not in str(result)
            page.set_viewport_size(dict(width=390,height=760))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.get_by_text('Đối chiếu Excel',exact=True).click()
            page.get_by_text('Nhập nguồn Excel',exact=True).wait_for()
            assert not errors,errors
            print('Variable checks OK')
        finally:
            if errors: print(ascii(errors))
            browser.close()
            server.shutdown()
            server.server_close()


if __name__=='__main__':
    main()
