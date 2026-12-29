"""Check annotated screenshots in headless Chrome using only a local test page."""
from pathlib import Path
import tempfile
from PIL import Image
from playwright.sync_api import sync_playwright
from core.evidence import PreviousControl, capture


def check():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder=Path(tmp)
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':800,'height':500},device_scale_factor=2)
        page.route('**/*',lambda route:route.abort())
        page.set_content('''<style>
            body {font:18px Arial;background:white}
            button,input,div {position:absolute;left:80px;width:180px;height:42px}
            </style><input type=password style="top:30px" value="sample">
            <button style="top:140px">Thêm mới</button>
            <button style="top:220px">Thêm mới</button>
            <div style="top:320px" role="listbox">Lĩnh vực</div>
            <div style="top:920px" id="far">Nội dung sai</div>''')
        def snap(selector,action='Bấm',query='css=button'):
            return capture(page,folder,page.locator(selector),action,query,9)
        result=snap('button')
        assert result['markKind']=='target'
        with Image.open(folder/result['shot']) as marked, Image.open(folder/result['originalShot']) as original:
            assert marked.size==original.size==(800,500)
            for y in (140,220):
                assert marked.getpixel((76,y))[:3]==(220,24,46)
                assert marked.getpixel((79,y))[:3]!= (220,24,46)
                assert original.getpixel((76,y))[:3]==(255,255,255)
            for image in (marked,original):
                assert image.getpixel((90,40))[:3]==(255,0,255)
        assert snap('mat-option','Chọn','role=option|Cây xanh')['markKind']=='dropdown'
        missing=snap('#missing','Thấy','css=#missing')
        assert missing['markKind']=='note'
        with Image.open(folder/missing['shot']) as marked, Image.open(folder/missing['originalShot']) as original:
            assert marked.height>original.height
            assert marked.getpixel((90,40+marked.height-original.height))[:3]==(255,0,255)
        far=snap('#far','Bằng','css=#far')
        with Image.open(folder/far['shot']) as photo:
            assert photo.getpixel((76,930))[:3]==(220,24,46)
        previous=PreviousControl()
        button=page.locator('button').first
        previous.remember(page,button,'Bấm',8)
        button.click()
        def url_failure():
            return capture(page,folder,None,'Chờ chuyển trang','**/done',9,previous=previous,timeout=30)
        result=url_failure()
        assert result['markKind']=='previous'
        with Image.open(folder/result['shot']) as marked:
            assert marked.getpixel((76,140+marked.height-500))[:3]==(196,81,8)
        previous.remember(page,button,'Thấy',8)
        assert capture(page,folder,page.locator('form img.processImage'),'Thấy',
                       'css=form img.processImage',9,previous=previous)['markKind']=='control'
        button.evaluate('node=>node.replaceWith(node.cloneNode(true))')
        assert url_failure()['markKind']=='note'
        previous.clear()
        page.set_content('<section id="dialog">Test</section><table><tr><td>ok</td></tr></table>')
        assert snap('#dialog img','Thấy','css=#dialog img')['markKind']=='parent'
        assert snap('#missing','Thấy','role=gridcell|missing')['markKind']=='table'
        page.evaluate('document.body.innerHTML += document.body.innerHTML')
        assert snap('#missing','Thấy','role=gridcell|missing')['markKind']=='note'
        browser.close()
        print('Screenshot checks OK')


if __name__=='__main__':
    check()
