"""Run with python -m tests.url_smoke. All page requests are intercepted locally."""
from playwright.sync_api import sync_playwright, TimeoutError
from app import url_wait_target


def main():
    base='https://staging.example/'
    path='/vi/tiep-nhan-phan-anh'
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page()
        page.route('**/*',lambda route: route.fulfill(
            content_type='text/html',body=f'<a href="{path}">Open</a>'))
        page.goto(base)
        link=page.locator('a')
        link.wait_for(state='visible')
        _,matcher=url_wait_target(base,path)
        try:
            page.wait_for_url(matcher,wait_until='commit',timeout=250)
        except TimeoutError:
            assert page.url==base
        else:
            raise AssertionError('Visibility alone should not navigate')
        link.click()
        page.wait_for_url(matcher,wait_until='commit',timeout=1500)
        page.goto(base)
        page.evaluate("setTimeout(() => history.pushState({}, '', '/vi/tiep-nhan-phan-anh/?page=1'), 150)")
        page.wait_for_url(matcher,wait_until='commit',timeout=1500)
        _,details=url_wait_target(base,'/orders/*')
        for path in ('/orders/','/orders/?page=2','/orders/123/edit'):
            page.goto(base.rstrip('/')+path)
            try:
                page.wait_for_url(details,wait_until='commit',timeout=150)
            except TimeoutError:
                continue
            raise AssertionError('Expected a single non-empty ID in '+path)
        page.goto(base+'orders/INV-2345')
        page.wait_for_url(details,wait_until='commit',timeout=1000)
        browser.close()
    print('URL smoke OK')


if __name__=='__main__':
    main()
