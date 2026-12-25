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
        app.api(dict(op='saveVariable',env=env['id'],name='operation',value='Tạo đơn'))
        case=app.put('cases',dict(name='Test',envId=env['id'],steps=[
            ['Nhập','label=Khách hàng','{{ma_pa}}'],['Bấm','role=button|{{operation}}',''],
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
            page.wait_for_function("S.variables.length===2")
            row=page.locator('#variableRows tr').filter(has_text='ma_pa')
            assert row.locator('.var-value').inner_text()=='PA001'
            assert page.locator('#variableRows').get_by_text('1 kịch bản',exact=True).count()==2
            page.evaluate('id=>edit(id)',case['id'])
            assert page.locator('#valueSource0 .ref-trigger span').inner_text()=='ma_pa'
            assert page.locator('#valueSource2 input').input_value()=='Đã tạo đơn cho {{ma_pa}}'
            page.locator('#valueSource0 button').click()
            page.locator('#refPicker').get_by_text('ma_pa',exact=True).click()
            action=page.locator('.step').first.locator('select').first
            assert action.locator('option[value="Lưu biến"]').inner_text()=='Thu thập dữ liệu'
            original=page.evaluate('JSON.stringify(draft)')
            action.select_option('Lưu biến')
            block=page.locator('.step-block').first
            block.locator('.step-value input').fill('ma_pa')
            block.locator('.step-value input').blur()
            assert 'Trùng tên' in block.locator('.capture-error').inner_text()
            scope=block.get_by_label('Phạm vi lưu bước 1')
            assert scope.input_value()=='run'
            scope.select_option('save')
            assert 'ghi đè' in block.locator('.capture-scope').inner_text()
            assert not block.locator('.capture-error').inner_text()
            assert page.evaluate('draft[0][4]')=='Dữ liệu kiểm thử'
            page.evaluate('draw()')
            assert scope.input_value()=='save'
            scope.select_option('run')
            assert page.evaluate('draft[0].length')==4
            block.get_by_text('Dùng tên mới',exact=True).click()
            assert block.locator('.step-value input').input_value()=='ma_pa_moi'
            block.locator('.step-value input').fill('ma_moi')
            block.locator('.step-value input').blur()
            assert not block.locator('.capture-error').inner_text()
            assert block.locator('.capture-hint code').inner_text()=='{{ma_moi}}'
            block.locator('select').nth(1).select_option('Lấy ID từ URL')
            assert block.locator('.step-value input').input_value()=='ma_moi'
            assert block.locator('.step-tools').count()==0
            assert page.evaluate("referenceOptions(1).some(x=>x.name==='ma_moi'&&x.group.includes('Động'))")
            assert page.evaluate("referenceOptions(1).some(x=>x.name==='ma_pa'&&x.group.includes('Tĩnh'))")
            page.evaluate('s=>{draft=JSON.parse(s);draw()}',original)
            page.locator('#modal .cancel').click()
            row.get_by_text('Sửa',exact=True).click()
            page.locator('#varValue').fill('PA002')
            submit()
            page.wait_for_function("S.variables.some(v=>v.value==='PA002')")
            def execute(n):
                page.evaluate("id=>{config.hidden=true;watch=false;return start('run',[id])}",case['id'])
                page.wait_for_function(f"S.runs.length==={n}&&!S.job.busy",timeout=20000)
                run=app.rows('runs')[0]
                assert run['status']=='Đạt',ascii(run['error'])
                return run
            assert execute(1)['metrics'][2]['actual']=='Đã tạo đơn cho PA002'
            row.get_by_text('Sửa',exact=True).click()
            page.locator('input[name=sensitive]').check()
            page.locator('#varValue').fill('private-demo-test')
            submit()
            page.wait_for_function('S.variables.some(v=>v.sensitive)')
            assert 'private-demo-test' not in page.content()
            assert 'private-demo-test' not in str(app.rows('variables'))
            result=execute(2)
            assert result['protected'] and 'private-demo-test' not in str(result)
            page.evaluate("""id=>{
                edit(id)
                draft=[['Nhập','label=Khách hàng','Demo'],['Bấm','Tạo đơn',''],
                       ['Thấy','css=p',''],['Lưu biến','css=p','last_result']]
                draw()
            }""",case['id'])
            page.get_by_label('Phạm vi lưu bước 4').select_option('save')
            submit()
            page.wait_for_function("S.cases[0].steps[3]?.[4]==='Dữ liệu kiểm thử'")
            assert not page.locator('#variableRows tr').filter(has_text='last_result').count()
            assert 'Đã lưu' in execute(3)['metrics'][3]['actual']
            last=page.locator('#variableRows tr').filter(has_text='last_result')
            assert last.locator('.var-value').inner_text()=='Đã tạo đơn cho Demo'
            page.evaluate('id=>edit(id)',case['id'])
            assert page.get_by_label('Phạm vi lưu bước 4').input_value()=='save'
            page.locator('#modal .cancel').click()
            page.set_viewport_size(dict(width=390,height=760))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.get_by_role('button',name='Đối chiếu Excel',exact=True).click()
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
