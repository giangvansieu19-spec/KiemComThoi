"""Windows launcher test with a disposable app copy and no browser."""
import runpy
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch


def main():
    with tempfile.TemporaryDirectory(prefix='QA Launcher ') as folder:
        root = Path(folder)
        source = Path(__file__).resolve().parents[1]
        shutil.copy(source/'app.py', root)
        for package in ('core', 'launcher'):
            shutil.copytree(source/package, root/package, ignore=shutil.ignore_patterns('__pycache__'))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        path = root/'launcher'/'launcher.py'
        code = path.read_text(encoding='utf8').replace('127.0.0.1:8765', f'127.0.0.1:{port}')
        path.write_text(code, encoding='utf8')
        launcher = runpy.run_path(str(path))
        children = []
        popen = subprocess.Popen

        def launch(*args, **kwargs):
            children.append(popen(*args, **kwargs))
            return children[-1]

        with patch('webbrowser.open', return_value=True) as opened, patch('subprocess.Popen', launch):
            try:
                launcher['main']()
                launcher['main']()
                assert len(children)==1 and launcher['running']()
                opened.assert_called_once()
                tab='a'*36
                launcher['request']('/launcher/tab/'+tab,'POST')
                launcher['main']()
                opened.assert_called_once()
                launcher['request']('/launcher/leave/'+tab,'POST')
                launcher['main']()
                assert opened.call_count==2
                launcher['main'](stop=True)
                assert children[0].wait(timeout=5)==0
                print('Launch, reuse, stop OK')
            finally:
                for child in children:
                    if child.poll() is None:
                        child.terminate()
                        child.wait()


if __name__ == '__main__':
    main()
