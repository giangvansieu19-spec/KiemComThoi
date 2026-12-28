import app, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
import sqlite3, io, openpyxl
def test():
    with tempfile.TemporaryDirectory() as t:
        app.DATA=Path(t)
        con=app.db()
        con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        con.close()
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        app.HOST=f'127.0.0.1:{server.server_port}'
        app.URL='http://'+app.HOST
        env=app.put('env',dict(name='Demo',url=app.URL+'/demo'))
        for text in ['Sai','Đã tạo đơn cho Minh Anh']:
            app.put('cases',dict(envId=env['id'],name=text,steps=[['Nhập','label=Khách hàng','Minh Anh'],['Bấm','Tạo đơn',''],['Thấy',text,'','3']]))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as p:
            b=p.chromium.launch(channel='chrome',headless=True)
            page=b.new_page()
            page.set_default_timeout(8000)
            page.on('pageerror',lambda e: print('JS',ascii(e)))
            page.on('dialog',lambda d:(print(ascii(d.message)),d.dismiss()))
            page.goto(app.URL)
            def click(s): page.get_by_role('button',name=s,exact=True).first.click(timeout=6000)
            click('Thực thi')
            page.get_by_label('Chọn tất cả kịch bản hiển thị').check()
            page.locator('#caseSearch').fill('Sai')
            assert '1 mục đã chọn đang ẩn' in page.locator('.batch-bar').inner_text()
            assert page.locator('#caseTable .primary').inner_text()=='▶ Chạy đã chọn (1)'
            page.locator('#caseSearch').fill('')
            page.evaluate('config.hidden=true;watch=false')
            click('▶ Chạy đã chọn (2)')
            page.wait_for_function("S.runs.length===2&&!S.job.busy",timeout=50000)
            print(ascii([(r['status'],r['error'][:100]) for r in app.rows('runs')]))
            assert {r['status'] for r in app.rows('runs')}=={'Đạt','Lỗi'}
            page.locator('#caseStatusFilter').select_option('FAIL')
            assert page.locator('#caseTable .case-state').all_text_contents()==['FAIL']
            assert '1 mục đã chọn đang ẩn' in page.locator('#caseTable .batch-bar').inner_text()
            click('Kịch bản kiểm thử')
            page.locator('#caseStatusFilter').select_option('PASS')
            assert page.locator('.case-state').all_text_contents()==['PASS']
            assert app.rows('runs')[1]['date'] in page.locator('.case-state').get_attribute('title')
            page.locator('.case-state').click()
            page.locator('#modal .run-meta .ok').wait_for()
            page.locator('#modal .popup-head button').click()
            page.locator('#caseStatusFilter').select_option('FAIL')
            page.locator('#caseSearch').fill('Sai')
            page.locator('.case-state').click()
            page.locator('#modal .run-meta .red').wait_for()
            page.locator('#modal summary').filter(has_text='Lịch sử chuyển trang').click()
            page.locator('#modal .route-log li.failed').wait_for()
            assert page.locator('#modal .route-log').evaluate('el=>el.scrollWidth<=el.clientWidth+1')
            click('Tạo phiếu lỗi')
            click('Lưu')
            page.wait_for_function('S.bugs.length===1')
            assert app.rows('runs')[0]['shot']
            click('Thực thi')
            assert page.locator('.log-choice').count()==0
            click('Xem tất cả →')
            assert page.locator('.log-choice').count()==1
            page.locator('#logSearch').fill('Sai')
            with page.expect_download() as download:
                click('Xuất Excel (1)')
            book=openpyxl.load_workbook(io.BytesIO(download.value.path().read_bytes()))
            assert book.active.max_row==2 and book.active['B2'].value=='Sai'
            click('Bỏ lọc')
            page.locator('.log-menu summary').click()
            click('Xóa tất cả (1) · Mọi trang')
            click('Hủy')
            assert len(app.rows('runs'))==2
            click('Lịch sử & báo cáo')
            page.locator('#logAll').check()
            page.locator('.log-menu summary').click()
            click('Xóa đã chọn (1)')
            page.locator('[name=backup]').check()
            click('Xác nhận xóa')
            page.wait_for_function('S.runs.length===1',timeout=5000)
            event=app.rows('audit')[0]
            assert openpyxl.load_workbook(io.BytesIO((app.DATA/event['backup']).read_bytes())).active.max_row==2
            assert (app.DATA/app.rows('runs')[0]['shot']).exists()
            assert len(app.rows('cases'))==2
            click('Kịch bản kiểm thử')
            page.locator('#caseSearch').fill('Sai')
            assert page.get_by_role('button',name='Sửa',exact=True).count()==1
            click('Sửa')
            page.locator('.step .more').first.select_option('copy')
            assert page.locator('.step').count()==4
            page.locator('.step .more').first.select_option('delete')
            assert page.locator('.step').count()==3
            page.locator('.step input').first.fill("//button")
            click('Kiểm tra')
            page.locator('#match0').get_by_text('Khớp duy nhất').wait_for(timeout=12000)
            click('Lưu')
            page.wait_for_selector('dialog',state='hidden')
            page.evaluate('endEditor()')
            page.goto(app.URL+'/demo')
            steps=[]
            page.expose_function('qaCapture',lambda s:steps.append(s))
            page.evaluate((app.WEB/'record.js').read_text(encoding='utf8'))
            page.locator('input').fill('An')
            click('Tạo đơn')
            page.wait_for_timeout(300)
            print(ascii(steps))
            assert len(steps)==2
            login=b.new_page()
            login.route('**/login',lambda route:route.fulfill(content_type='text/html; charset=utf-8',
                body='<h1 id="kc-page-title">ĐĂNG NHẬP</h1><input id="kc-login" type="submit" value="ĐĂNG NHẬP">'))
            login.add_init_script(script=app.picker_script())
            login.goto(app.URL+'/login')
            login.evaluate('window.__qaPicker(true)')
            login.locator('#kc-login').click()
            options=app.pick_element(login)['options']
            assert options[0]=='css=#kc-login' and "xpath=//input[@id='kc-login']" in options
            assert app.target(login,'ĐĂNG NHẬP').count()==2
            assert app.target(login,'role=heading|ĐĂNG NHẬP').count()==1
            assert app.target(login,'//input[@id="kc-login"]').count()==1
            login.evaluate("document.querySelector('h1').textContent='Sau đăng nhập'")
            login.evaluate('window.__qaPicker(true)')
            login.locator('h1').click()
            titles=app.pick_element(login)['options']
            assert 'css=#kc-page-title' in titles
            assert app.target(login,titles[0]).get_attribute('id')=='kc-page-title'
            assert app.inspect_page(login,env,dict(op='check',query='Sau đăng nhập'),False)['visible']
            page.goto(app.URL)
            first=app.put('cases',dict(envId=env['id'],name='Tạo',steps=[
                ['Nhập','label=Khách hàng','An'],['Bấm','Tạo đơn','']]))
            second=app.put('cases',dict(envId=env['id'],name='Kiểm tra',steps=[
                ['Thấy','Đã tạo đơn cho An','']]))
            page.reload()
            click('Thực thi')
            click('Chạy theo luồng')
            page.evaluate('config.hidden=true;watch=false')
            click('＋ Tạo luồng')
            page.locator('#flowName').fill('Giữ trang')
            for case in (first,second):
                page.get_by_label('Thêm kịch bản',exact=True).select_option(case['id'])
            click('Lưu luồng')
            page.locator('.flowTitle').wait_for()
            page.get_by_label('Chạy Giữ trang',exact=True).click()
            page.wait_for_function("S.runs.filter(r=>r.batch).length===2&&!S.job.busy",timeout=50000)
            assert all('Đạt 2/2' in r['flowResult'] for r in app.rows('runs') if r.get('batch'))
            b.close()
        assert openpyxl.load_workbook(io.BytesIO(app.excel('runs'))).active.max_row==4
        old=dict(app.rows('runs')[0],id=app.uid(),date='2020-01-01 00:00:00',shot=app.uid()+'.png')
        app.put('runs',old)
        shot=app.DATA/old['shot']
        shot.write_bytes(b'test')
        app.clear_runs({},True)
        assert shot.exists()
        app.api(dict(op='policy',auto=True,days=90,photos=30))
        app.clear_runs({},True)
        assert not shot.exists() and len(app.rows('runs'))==3
        server.shutdown()
        server.server_close()
        print('OK')
if __name__=='__main__': test()
