"""Headless, intercepted HTML only. All run history goes to a temporary database."""
import tempfile
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import app


def main():
    with tempfile.TemporaryDirectory() as tmp, patch.object(app,'DATA',Path(tmp)), sync_playwright() as pw:
        with app.closing(app.db()) as con:
            con.execute('CREATE TABLE items(id TEXT PRIMARY KEY,k TEXT,v TEXT)')
        env=dict(id='local',name='Test',url='https://local.example/')
        app.put('settings',dict(id='timeouts',element=2,url=2,load=2))
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        html="""<meta charset=utf-8><div id=code>PA-42</div><input id=query>
          <input type=checkbox id=chk><input type=file hidden id=file>
          <button disabled id=locked>Locked</button>
          <button id=save onclick="this.disabled=true;setTimeout(()=>document.querySelector('#status').textContent='Đã lưu',450)">Save</button>
          <div id=status>Loading</div><div class=row>A</div><div class=row hidden>B</div>
          <select id=sel><option value="0">Chọn</option><option value="1">Cây xanh</option></select>"""
        page.route('**/*',lambda route:route.fulfill(content_type='text/html; charset=utf-8',body=html))
        variables={}
        def run(steps,position=1):
            return app.run_case(browser,dict(id='case',name='Demo',steps=app.validate(steps)),
                (env,{},{}),shared_page=page,flow=dict(position=position),variables=variables,
                files=app.steps_api.attachments([dict(key='demo',name='a.txt',content='YWJj')]))
        first=run([['Lưu biến','css=#code','id'],['Chọn','css=#sel','Cây xanh'],
                   ['Bằng','css=#sel','1'],['Tích','css=#chk',''],['Tích','css=#chk',''],
                   ['Đã tích chọn','css=#chk',''],['Bỏ tích','css=#chk',''],
                   ['Tải tệp lên','css=#file','demo'],['Số lượng','css=.row','1'],
                   ['Được bật','css=#save',''],['Bị vô hiệu hóa','css=#locked',''],
                   ['Di chuột','css=#save',''],['Bấm','css=#save',''],['Chứa','css=#status','lưu']])
        assert first['status']=='Đạt',first['error']
        assert page.locator('#file').evaluate('e=>e.files[0].name')=='a.txt'
        env=app.put('env',env)
        key=app.api(dict(op='save',kind='cases',name='Fixed',env=env['id'],
                         steps=[['Tải tệp lên','css=#file','fixed.txt']],
                         fixedFiles={'0':{'content':'Zml4ZWQ='}}))['id']
        for _ in range(2):
            page.locator('#file').set_input_files([])
            fixed=app.run_case(browser,app.get('cases',key),(env,{},{}),
                               shared_page=page,flow=dict(position=2))
            assert fixed['status']=='Đạt',fixed['error']
            assert page.locator('#file').evaluate('e=>e.files[0].name')=='fixed.txt'
            assert page.locator('#file').evaluate('e=>e.files[0].text()')=='fixed'
        assert not app.run_summaries()[0]['changed']
        app.api(dict(op='save',kind='cases',id=key,name='Fixed',env=env['id'],
                     steps=app.get('cases',key)['steps'],fixedFiles={'0':{'content':'YWJj'}}))
        assert app.run_summaries()[0]['changed']
        assert not page.locator('#chk').is_checked()
        second=run([['Nhập','css=#query','{{id}}'],['Không rỗng','css=#query',''],
                    ['Bằng','css=#query','PA-42']],2)
        assert second['status']=='Đạt',second['error']
        failed=run([['Bằng','css=#status','Sai','1']],2)
        assert failed['failureGroup']=='Sai kết quả' and failed['metrics'][0]['actual']=='Đã lưu',ascii(failed)
        assert run([['Bấm','css=button','']],2)['failureGroup']=='Lỗi thao tác'
        page.locator('#query').blur()
        recorded=[]
        page.expose_function('qaCapture',lambda step:recorded.append(step))
        page.evaluate((app.WEB/'record.js').read_text(encoding='utf8'))
        page.locator('#chk').check()
        page.locator('#chk').uncheck()
        page.wait_for_timeout(150)
        assert recorded==[['Tích','css=#chk',''],['Bỏ tích','css=#chk','']],recorded
        browser.close()
    print('Step checks OK')


if __name__=='__main__':
    main()
