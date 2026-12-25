"""Test saved flows against the local demo and a disposable database."""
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
        ids=[app.put('cases',dict(name=name,envId=env['id'],steps=[['Thấy','css=body','']]))['id']
             for name in ('First','Second')]
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport=dict(width=1280,height=840))
        page.set_default_timeout(5000)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
        try:
            page.goto(app.URL)
            page.wait_for_function('!!S')
            for width in (390, 1024, 1366):
                page.set_viewport_size(dict(width=width,height=840))
                for section in page.evaluate('Object.keys(pages)'):
                    page.evaluate('section=>go(section)',section)
                    assert page.locator('#heading').inner_text().strip(),section
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(section,width)
            page.evaluate("go('run')")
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
            page.set_viewport_size(dict(width=390,height=800))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert not errors,errors
            print('Suite checks OK')
        finally:
            if errors: print(ascii(errors))
            browser.close()
            server.shutdown()
            server.server_close()


if __name__=='__main__':
    main()
