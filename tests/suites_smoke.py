"""Test saved flows against the local demo and a disposable database."""
from pathlib import Path
import io
import openpyxl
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
        ids=[app.put('cases',dict(name=name,envId=env['id'],steps=[['Thấy','css=body','']]))['id']
             for name in ('First','Second')]
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome',headless=True)
        context=browser.new_context(viewport=dict(width=1280,height=840))
        page=context.new_page()
        page.set_default_timeout(5000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
        try:
            page.goto(app.URL)
            page.wait_for_function('!!S')
            assert page.locator('.app-footer #appVersion').inner_text()=='v'+app.__version__
            second=app.api(dict(op='project',name='Project B'))['id']
            page.reload()
            page.wait_for_function('S?.projects.length===2')
            page.evaluate("go('env')")
            page.locator('#sharedEnv').select_option(env['id'])
            page.locator('#projectSelect').select_option(second)
            page.wait_for_function("id=>S.project===id",arg=second)
            assert page.locator('#sharedEnv option').count()==1
            assert page.locator('#view').get_by_text('Dự án này chưa có môi trường.').is_visible()
            page.get_by_role('button',name='＋ Thêm môi trường').click()
            page.locator('#form [name=name]').fill('Demo')
            page.locator('#form [name=url]').fill('https://project-b.example')
            page.locator('#form [type=submit]').click()
            page.wait_for_function("S.env.length===1")
            assert page.locator('#view').get_by_text('https://project-b.example').is_visible()
            page.locator('#projectSelect').select_option('default')
            page.wait_for_function("S.project==='default'")
            assert page.locator('#sharedEnv').input_value()==env['id']
            assert not page.locator('#view').get_by_text('https://project-b.example').count()
            page.evaluate('document.fonts.ready')
            assert page.evaluate("""() => [...document.fonts].some(f=>f.family==='Inter' && f.status==='loaded')
                && document.querySelector('.brand img').naturalWidth>0
                && document.querySelector('link[rel=icon]').href===document.querySelector('.brand img').src""")
            for width in (390, 1024, 1366):
                page.set_viewport_size(dict(width=width,height=840))
                assert page.locator('.brand').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
                for section in page.evaluate('Object.keys(pages)'):
                    page.evaluate('section=>go(section)',section)
                    assert page.locator('#heading').inner_text().strip(),section
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(section,width)
            page.evaluate("go('cases')")
            page.locator('#sharedEnv').select_option(env['id'])
            assert 'Môi trường' not in page.locator('.case-list th').all_text_contents()
            page.set_viewport_size(dict(width=390,height=800))
            assert page.locator('.case-list').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            page.locator('.menu-toggle').click()
            page.locator('#menu').get_by_text('Kịch bản kiểm thử',exact=True).click()
            assert not page.locator('#menu').is_visible()
            page.set_viewport_size(dict(width=1366,height=840))
            ranks=page.locator('.listGrip')
            ranks.first.drag_to(ranks.last)
            page.wait_for_function("!savingOrder && caseList(runCases()).items[0].name==='First'")
            page.reload()
            page.wait_for_function('!!S')
            page.evaluate("go('cases')")
            page.locator('#sharedEnv').select_option(env['id'])
            names=page.locator('.case-list td:nth-child(2)')
            assert names.all_inner_texts()==['First','Second']
            page.locator('#caseSort').select_option('za')
            assert names.all_inner_texts()==['Second','First'] and ranks.count()==0
            page.evaluate("go('run')")
            standalone=page.locator('#caseTable td:nth-child(2)')
            assert standalone.all_inner_texts()==['Second','First']
            page.locator('#caseSort').select_option('custom')
            assert standalone.all_inner_texts()==['First','Second']
            page.get_by_text('Chạy theo luồng',exact=True).click()
            page.get_by_text('＋ Tạo luồng',exact=True).click()
            page.locator('#flowName').fill('A')
            page.locator('#flowPriority').select_option('Cao')
            for key in ids:
                page.get_by_label('Thêm kịch bản',exact=True).select_option(key)
            page.locator('.caseGrip').first.drag_to(page.locator('.flowStep').last)
            assert page.evaluate('flowDraft.ids')==ids[::-1]
            page.get_by_text('Lưu luồng',exact=True).click()
            page.locator('.flowTitle').wait_for()
            page.locator('#flowTable .more').select_option('copy')
            page.locator('#flowName').fill('B')
            page.locator('#flowPriority').select_option('Thấp')
            page.get_by_text('Lưu luồng',exact=True).click()
            page.locator('.flowTitle').nth(1).wait_for()
            page.locator('.suiteGrip').last.drag_to(page.locator('#flowTable tbody tr').first)
            page.wait_for_function("!savingOrder && flowList()[0].name==='B'")
            assert [s['name'] for s in app.ordered_suites('default',env['id'])]==['B','A']
            page.get_by_label('Lọc ưu tiên').select_option('Cao')
            assert page.locator('.flowTitle').all_text_contents()==['A']
            page.get_by_label('Lọc ưu tiên').select_option('')
            page.get_by_label('Tìm tên luồng').fill('b')
            assert page.locator('.flowTitle').all_text_contents()==['B']
            page.get_by_label('Tìm tên luồng').fill('')
            page.evaluate("""()=>{
                S.suites.push({id:'broken',envId:config.env,name:'Incomplete',ids:['removed']})
                drawFlowTable()
            }""")
            assert page.get_by_label('Chọn Incomplete',exact=True).is_disabled()
            page.get_by_label('Chọn tất cả luồng hiển thị').check()
            assert page.evaluate('flowSelection.size===2&&!flowSelection.has("broken")')
            page.get_by_label('Chọn tất cả luồng hiển thị').uncheck()
            page.evaluate("S.suites=S.suites.filter(f=>f.id!=='broken');drawFlowTable()")
            page.get_by_label('Chọn A',exact=True).check()
            page.get_by_label('Tìm tên luồng').fill('B')
            assert page.locator('#flowTable .primary').is_disabled()
            assert '1 mục đã chọn đang ẩn' in page.locator('.batch-bar').inner_text()
            page.get_by_label('Tìm tên luồng').fill('')
            assert page.get_by_label('Chọn A',exact=True).is_checked()
            page.get_by_label('Chọn B',exact=True).check()
            page.evaluate('config.hidden=true;watch=false')
            page.locator('#flowTable .primary').click()
            page.wait_for_function('S.runs.length===4&&!S.job.busy',timeout=30000)
            assert [r['flowName'] for r in app.rows('runs')[::-1]]==['B','B','A','A']
            assert page.locator('.flowResult').all_text_contents()==['PASS','PASS']
            page.locator('.flowResult').first.click()
            assert page.locator('#modal .flowScroll tr').count()==2
            page.locator('#modal .popup-head button').click()
            share=page.get_by_label('Chia sẻ biến động giữa các luồng đã chọn')
            assert not share.is_checked()
            for name,steps in [('Create',[['Nhập','label=Khách hàng','DH-129'],['Bấm','Tạo đơn',''],
                                          ['Lấy mã thông báo','css=p','order_code']]),
                               ('Receive',[['Bằng','label=Khách hàng',''],['Nhập','label=Khách hàng','{{order_code}}'],
                                           ['Bằng','label=Khách hàng','DH-129']])]:
                key=app.put('cases',dict(name=name,envId=env['id'],steps=steps))['id']
                app.api(dict(op='saveSuite',name=name,env=env['id'],ids=[key]))
            page.reload()
            page.wait_for_function('!!S')
            page.evaluate("go('run')")
            page.get_by_text('Chạy theo luồng',exact=True).click()
            page.get_by_label('Chọn Create',exact=True).check()
            assert share.is_disabled()
            page.get_by_label('Chọn Receive',exact=True).check()
            assert not share.is_checked()
            page.locator('#flowTable .primary').click()
            page.locator('#runWarning').wait_for()
            assert 'order_code' in page.locator('#runWarning').inner_text()
            share.check()
            search=page.get_by_label('Tìm tên luồng')
            search.fill('Create')
            assert share.is_disabled() and not share.is_checked()
            search.fill('')
            assert share.is_checked()
            assert 'order_code' in page.locator('#flowTable .variable-guide').inner_text()
            page.evaluate('config.hidden=true;watch=false')
            page.locator('#flowTable .primary').click()
            page.wait_for_function('S.runs.length===6&&!S.job.busy',timeout=30000)
            assert [(r['flowName'],r['status']) for r in app.rows('runs')[:2]]==[('Receive','Đạt'),('Create','Đạt')]
            assert app.rows('runs')[0]['received']==['order_code']
            assert not app.rows('variables')
            producer=next(c for c in app.rows('cases') if c['name']=='Create')
            producer['steps'][0][2]='50%'
            producer['steps'][-1].append('1')
            app.put('cases',producer)
            page.locator('#flowTable .primary').click()
            page.wait_for_function('S.runs.length===8&&!S.job.busy',timeout=30000)
            assert page.locator('.flowResult').all_text_contents()[-2:]==['FAIL','SKIPPED']
            assert app.rows('runs')[0]['reason'].endswith('order_code từ luồng trước.')
            producer['steps']=[['Chờ cố định','','30'],['Bấm','Tạo đơn','']]
            app.put('cases',producer)
            page.get_by_label('Chạy Create',exact=True).click()
            page.wait_for_function("S.job.busy && S.job.step===1",timeout=15000)
            exit_button=page.get_by_role('button',name='Thoát ứng dụng')
            exit_button.click()
            assert page.locator('#popupTitle').inner_text()=='Chưa thể thoát'
            page.keyboard.press('Escape')
            page.locator('#halt').click()
            page.wait_for_function('S.runs.length===9&&!S.job.busy',timeout=10000)
            assert page.locator('.flowResult').all_text_contents()[-2:]==['STOPPED','SKIPPED']
            assert app.rows('runs')[0]['metrics'][1]['status']=='Chưa chạy'
            sheet=openpyxl.load_workbook(io.BytesIO(app.excel('runs'))).active
            assert [sheet['E2'].value,sheet['E3'].value]==['STOPPED','SKIPPED']
            exit_button.click()
            page.locator('#modal .cancel').click()
            assert page.locator('#modal').is_hidden()
            page.set_viewport_size(dict(width=390,height=800))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.locator('.menu-toggle').click()
            exit_button.click()
            app.job.update(busy=True,mode='record')
            page.locator('#modal [type=submit]').click()
            page.locator('.popup-error').filter(has_text='ghi thao tác').wait_for()
            app.job.update(busy=False)
            app.qa_telegram._pending.add('test')
            page.locator('#modal [type=submit]').click()
            page.locator('.popup-error').filter(has_text='Telegram').wait_for()
            app.qa_telegram._pending.remove('test')
            other=page.context.new_page()
            other.goto(app.URL)
            other.wait_for_function('!!S')
            page.locator('#modal [type=submit]').click()
            page.locator('#closedStudio').wait_for()
            other.locator('#closedStudio').wait_for(timeout=3000)
            assert page.locator('main').is_hidden()
            assert not errors,errors
            print('Suite checks OK')
        finally:
            if errors: print(ascii(errors))
            browser.close()
            server.shutdown()
            server.server_close()


if __name__=='__main__':
    main()
