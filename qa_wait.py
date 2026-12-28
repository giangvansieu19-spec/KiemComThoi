"""Readiness checks before side effects. Never replay an action."""
import re
import time
from urllib.parse import urlsplit
from playwright.sync_api import Error
from qa_steps import origin


class NavigationLog:
    """Store only known static routes and per-run aliases, never live URLs."""
    def __init__(self, page, base, steps):
        self.page = page
        self.site = origin(base)
        self.routes = {'/'}
        self.aliases = {}
        self.current = None
        for action, query, *_ in steps:
            href = re.search(r'''\[href=["']([^"']+)["']\]''', query)
            if action not in ('Chờ chuyển trang', 'Mở') and not href:
                continue
            try:
                path = urlsplit(href[1] if href else query).path
            except ValueError:
                continue
            if len(path) <= 160 and re.fullmatch(r'(?:/[a-zA-Z_-]{1,40})+/?', path):
                self.routes.add(path)
        self.listener = self.navigated
        page.on('framenavigated', self.listener)

    def label(self, url):
        if not isinstance(url, str) or not url:
            return 'Không xác định'
        if url in self.aliases:
            return self.aliases[url]
        if len(self.aliases) >= 256:
            return 'Đã ẩn'
        name = 'Trang'
        try:
            path = urlsplit(url).path or '/'
            if origin(url) != self.site:
                name = 'Ngoài môi trường'
            elif path in self.routes:
                name = path
        except ValueError:
            pass
        label = f'{name} · #{len(self.aliases)+1}'
        self.aliases[url] = label
        return label

    def begin(self, metric):
        self.started = time.monotonic()
        self.current = metric['navigation'] = {'before': self.label(self.page.url), 'changes': []}

    def navigated(self, frame):
        if self.current is None or frame != self.page.main_frame:
            return
        changes = self.current['changes']
        if len(changes) >= 20:
            self.current['truncated'] = True
            return
        changes.append({'ms': round((time.monotonic()-self.started)*1000),
                        'to': self.label(frame.url)})

    def end(self):
        if self.current is not None:
            self.current['after'] = self.label(self.page.url)
            self.current = None

    def close(self):
        self.end()
        self.page.remove_listener('framenavigated', self.listener)
        self.aliases.clear()

INTERACTIONS = {'Bấm', 'Nhập', 'Chọn', 'Phím', 'Tích', 'Bỏ tích', 'Di chuột',
                'Tải tệp lên', 'Chờ có thể bấm'}

# Observe structural changes only. Ignore clocks, counters and animated styles.
WATCH = """() => {
  const state = {changed: performance.now()}
  state.observer = new MutationObserver(records => {
    if (records.some(r => [...r.addedNodes, ...r.removedNodes].some(n => n.nodeType === 1)))
      state.changed = performance.now()
  })
  state.observer.observe(document, {childList:true, subtree:true})
  return state
}"""

PROBE = """state => {
  if (!document.body || document.readyState === 'loading') return 'loading'
  const selectors = 'html[aria-busy=true],body[aria-busy=true],main[aria-busy=true],'
    + '[role=main][aria-busy=true], [role=dialog][aria-busy=true],'
    + '.loading-overlay,.loading-mask,.blockUI.blockOverlay,.el-loading-mask,'
    + '.ant-spin-spinning,.ngx-spinner-overlay,.v-overlay--active [role=progressbar]'
  for (const el of document.querySelectorAll(selectors)) {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el)
    if (!r.width || !r.height || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth || s.visibility === 'hidden' ||
        s.opacity === '0' || el.closest('[aria-hidden=true]')) continue
    if (el.matches('[aria-busy=true]') || (r.width >= innerWidth*.45 && r.height >= innerHeight*.4))
      return 'loading'
  }
  return state && performance.now() - state.changed < 200 ? 'changing' : 'ready'
}"""


class PageBusy(TimeoutError):
    pass


class Readiness:
    def __init__(self, page):
        self.page = page
        self.last_url = None
        self.pending = set()
        self.listeners = [('request', self.started), ('requestfinished', self.pending.discard),
                          ('requestfailed', self.pending.discard)]
        for event, callback in self.listeners:
            page.on(event, callback)

    def started(self, request):
        if request.resource_type in ('xhr', 'fetch'):
            self.pending.add(request)

    def close(self):
        for event, callback in self.listeners:
            self.page.remove_listener(event, callback)

    def wait(self, started, timeout, check_stop):
        page = self.page
        deadline = started + timeout
        # Long polling and continuously updated dashboards must not consume the
        # entire budget. A visible blocking mask, however, must actually clear.
        quiet_limit = started + min(1.5, timeout * .5)
        watcher = None
        url = page.url
        try:
            while True:
                check_stop()
                if time.monotonic() >= deadline:
                    raise PageBusy('Trang chưa sẵn sàng để thao tác.')
                try:
                    if watcher is None and self.last_url != url:
                        watcher = page.evaluate_handle(WATCH)
                    state = page.evaluate(PROBE, watcher)
                    if page.url != url:
                        url = page.url
                        self.last_url = None
                        if watcher:
                            watcher.evaluate('s => s.changed = performance.now()')
                        continue
                except Error as exc:
                    if 'context was destroyed' not in str(exc) and 'JSHandles can be evaluated' not in str(exc):
                        raise
                    watcher = None
                    self.last_url = None
                    url = page.url
                    continue
                now = time.monotonic()
                settling = watcher and (state == 'changing' or self.pending)
                if state != 'loading' and not (settling and now < quiet_limit):
                    if now >= deadline:
                        raise PageBusy('Trang chưa sẵn sàng để thao tác.')
                    self.last_url = url
                    return
                page.wait_for_timeout(min(65, max(1, (deadline - now) * 1000)))
        finally:
            if watcher:
                try:
                    watcher.evaluate('s => s.observer.disconnect()')
                    watcher.dispose()
                except Error:
                    pass  # Navigation already discarded this document.
