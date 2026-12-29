"""Start the local QA Studio server without retaining a console window."""
import hashlib
import http.client
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
HOST = '127.0.0.1:8765'
URL = 'http://' + HOST
INSTANCE = hashlib.sha256(os.path.normcase(str(ROOT)).encode()).hexdigest()


class BrowserTabs:
    """Keep one launch reservation while the first browser tab loads."""
    def __init__(self):
        self.lock = threading.Lock()
        self.seen = {}
        self.opening_until = 0
        self.focus = None

    def update(self, tab, closed=False):
        with self.lock:
            if closed:
                self.seen.pop(tab, None)
                return False
            self.opening_until = 0
            self.seen[tab] = time.monotonic()
            if self.focus == tab:
                self.focus = None
                return True
            return False

    def other_tabs(self, current):
        with self.lock:
            return any(k!=current and time.monotonic()-t<75 for k,t in self.seen.items())

    def reserve(self):
        with self.lock:
            now = time.monotonic()
            # Background tabs can have timers throttled to once a minute.
            self.seen = {key:t for key,t in self.seen.items() if now-t < 75}
            if self.seen:
                self.focus = max(self.seen, key=self.seen.get)
                return False
            if self.opening_until > now:
                return False
            self.opening_until = now + 10
            return True


def request(path, method='GET'):
    connection = http.client.HTTPConnection(HOST, timeout=3)
    try:
        connection.request(method, path, headers={'Origin': URL})
        response = connection.getresponse()
        return response.status, response.read(256)
    finally:
        connection.close()


def running():
    try:
        result = request('/launcher/status')
    except ConnectionRefusedError:
        return False
    if result != (200, INSTANCE.encode()):
        raise RuntimeError(f'{HOST} đang được sử dụng. Hãy đóng bản QA Studio cũ hoặc ứng dụng đang dùng cổng này.')
    return True


def main(stop=False):
    active = running()
    if stop:
        if active:
            status, body = request('/launcher/stop', 'POST')
            if status != 200:
                import json
                raise RuntimeError(json.loads(body)['error'] if status==409 else 'Không thể dừng QA Studio.')
            for _ in range(20):
                time.sleep(.1)
                try:
                    if not running():
                        break
                except ConnectionResetError:
                    break
            else:
                raise RuntimeError('Máy chủ chưa dừng.')
        return
    if not active:
        child = subprocess.Popen(
            [sys.executable, '-B', 'app.py', '--background'], cwd=ROOT,
            creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if running():
                break
            if child.poll() is not None:
                if running():
                    break
                raise RuntimeError('Không khởi động được máy chủ. Chạy .venv\\Scripts\\python.exe app.py để xem lỗi.')
            time.sleep(.2)
        else:
            raise RuntimeError('Máy chủ chưa sẵn sàng sau 30 giây.')
    if request('/launcher/open','POST')[0] == 204:
        print('QA Studio đang mở trong trình duyệt.')
        return
    if not webbrowser.open(URL):
        raise RuntimeError('Hãy mở trình duyệt và truy cập ' + URL)


if __name__ == '__main__':
    try:
        main(sys.argv[1:] == ['stop'])
    except (OSError, http.client.HTTPException, RuntimeError) as exc:
        sys.exit(str(exc))
