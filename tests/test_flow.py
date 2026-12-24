import app, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
import sqlite3, io, openpyxl
def test():
    app.HOST='127.0.0.1:18765'
    app.URL='http://'+app.HOST
    with tempfile.TemporaryDirectory() as t:
        app.DATA=Path(t)
        con=app.db()
        con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        con.close()
        env=app.put('env',dict(name='Demo',url=app.URL+'/demo'))
        for text in ['Sai','Đã tạo đơn cho Minh Anh']:
            app.put('cases',dict(envId=env['id'],name=text,steps=[['Nhập','label=Khách hàng','Minh Anh'],['Bấm','Tạo đơn',''],['Thấy',text,'']]))
        server=app.ThreadingHTTPServer(('127.0.0.1',18765),app.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        with sync_playwright() as p:
            b=p.chromium.launch(channel='chrome')
            page=b.new_page()
            page.on('pageerror',lambda e: print('JS',e))
            page.on('dialog',lambda d:(print(d.message),d.dismiss()))
            page.goto(app.URL)
            def click(s): page.get_by_role('button',name=s,exact=True).first.click(timeout=6000)
            click('Thực thi')
            page.locator('#runGroup').select_option('all')
            click('▶ Chạy')
            page.wait_for_function("S.runs.length===2&&!S.job.busy",timeout=50000)
            print([(r['status'],r['error'][:100]) for r in app.rows('runs')])
            assert {r['status'] for r in app.rows('runs')}=={'Đạt','Lỗi'}
            click('Chi tiết')
            click('Tạo phiếu lỗi')
            click('Lưu')
            page.wait_for_function('S.bugs.length===1')
            assert app.rows('runs')[0]['shot']
            click('Thực thi')
            assert page.locator('.log-choice').count()==0
            click('Xem tất cả →')
            assert page.locator('.log-choice').count()==1
            click('Xóa tất cả')
            click('Hủy')
            assert len(app.rows('runs'))==2
            click('Lịch sử & báo cáo')
            page.locator('#logAll').check()
            click('Xóa đã chọn')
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
            page.locator('#match0').get_by_text('1 đối tượng đang hiển thị').wait_for(timeout=12000)
            click('Lưu')
            page.wait_for_selector('dialog',state='hidden')
            page.goto(app.URL+'/demo')
            steps=[]
            page.expose_function('qaCapture',lambda s:steps.append(s))
            page.evaluate((app.WEB/'record.js').read_text(encoding='utf8'))
            page.locator('input').fill('An')
            click('Tạo đơn')
            page.wait_for_timeout(300)
            print(steps)
            assert len(steps)==2
            login=b.new_page()
            login.route('**/login',lambda route:route.fulfill(content_type='text/html; charset=utf-8',
                body='<h1 id="kc-page-title">ĐĂNG NHẬP</h1><input id="kc-login" type="submit" value="ĐĂNG NHẬP">'))
            login.add_init_script(path=app.WEB/'picker.js')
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
            assert app.pick_element(login)['options'][0]=='css=#kc-page-title'
            assert app.inspect_page(login,env,dict(op='check',query='Sau đăng nhập'),False)['visible']
            page.goto(app.URL)
            first=app.put('cases',dict(envId=env['id'],name='Tạo',steps=[
                ['Nhập','label=Khách hàng','An'],['Bấm','Tạo đơn','']]))
            second=app.put('cases',dict(envId=env['id'],name='Kiểm tra',steps=[
                ['Thấy','Đã tạo đơn cho An','']]))
            page.reload()
            click('Thực thi')
            click('Chạy theo luồng')
            page.locator('#flowName').fill('Giữ trang')
            for case in (first,second):
                page.get_by_label('Thêm kịch bản',exact=True).select_option(case['id'])
            click('Lưu luồng')
            page.wait_for_function('!!flowDraft.id')
            click('▶ Chạy luồng (2)')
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
