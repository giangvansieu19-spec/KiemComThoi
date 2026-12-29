"""Run two real update handovers against a disposable app on an unused port."""
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
import requests
from launcher.release import FILES, ROOT, build, Ed25519PrivateKey


def main():
    with TemporaryDirectory(prefix='QA update ') as temp:
        root = Path(temp)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port = sock.getsockname()[1]
        url = f'http://127.0.0.1:{port}'
        key = Ed25519PrivateKey.generate()
        files = {name:(ROOT/name).read_bytes() for name in FILES}
        files['launcher/release.pub'] = key.public_key().public_bytes_raw().hex().encode()
        for name in ('launcher/launcher.py','launcher/worker.py'):
            files[name] = files[name].replace(b'8765',str(port).encode())
        for name,data in files.items():
            (root/name).parent.mkdir(parents=True,exist_ok=True)
            (root/name).write_bytes(data)
        (root/'data').mkdir()
        (root/'data/test.txt').write_bytes(b'keep')
        def post(path,body=b''):
            return requests.post(url+path,headers={'Origin':url},data=body,timeout=5)
        def wait(expected=None):
            for _ in range(260):
                try:
                    res = post('/update/status')
                    if res.ok and expected and res.json()['result'] and expected not in res.json()['result']:
                        raise AssertionError(res.json()['result'])
                    if res.ok and (not expected or expected in res.json()['result']):
                        return res.json()
                except requests.RequestException:
                    pass
                time.sleep(.25)
            raise AssertionError(list((root/'.updates').glob('*')))
        proc = subprocess.Popen([sys.executable,'-B','app.py','--background'],cwd=root)
        try:
            wait()
            assert post('/update/install',b'bad').status_code==400
            for version in ('90.0.1','90.0.2'):
                files['core/__init__.py'] = f'__version__ = "{version}"'.encode()
                fail = version.endswith('2')
                if fail:
                    files['app.py'] = b'from pathlib import Path\nPath("data/test.txt").write_bytes(b"broken")\nraise SystemExit(1)'
                path = root/(version+'.zip')
                build(path,key,version,files)
                result = post('/update/install',path.read_bytes())
                assert result.ok,result.text
                state = wait('thất bại' if fail else 'thành công')
                print(state['result'])
                assert state['current']=='90.0.1',state
                assert (root/'data/test.txt').read_bytes()==b'keep'
                assert not (root/'.updates/pending.json').exists()
                time.sleep(.5)
        finally:
            try:
                post('/launcher/stop')
            finally:
                proc.wait(timeout=10)
                time.sleep(1)


if __name__=='__main__':
    main()
