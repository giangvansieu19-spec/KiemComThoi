"""Standalone Windows updater copied to .updates before switching versions."""
import hashlib
import http.client
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'.updates'
JOURNAL = WORK/'pending.json'
RUNTIME = WORK/'python.txt'
PORT = 8765


def atomic(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp = path.with_name(path.name+'.qa-tmp')
    with tmp.open('wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def result(message):
    atomic(WORK/'result.txt',message.encode())


def safe(path):
    if path.resolve()!=path.absolute() or path.is_symlink():
        raise ValueError('Không cập nhật qua liên kết thư mục.')


def copy_verified(src,dst):
    safe(Path(src))
    shutil.copy2(src,dst)
    def digest(path):
        with open(path,'rb') as f:
            return hashlib.file_digest(f,'sha256').digest()
    if digest(src)!=digest(dst):
        raise OSError('Không xác minh được bản sao.')


def check_db(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        if con.execute('PRAGMA quick_check').fetchone()!=('ok',):
            raise ValueError('Kiểm tra SQLite thất bại.')
        con.execute('SELECT id,k,v FROM items LIMIT 1')


def backup(task):
    old = task/'old'
    old.mkdir()
    safe(ROOT/'data')
    for path in (ROOT/'data').rglob('*'):
        safe(path)
    shutil.copytree(ROOT/'data',old/'data',copy_function=copy_verified)
    check_db(old/'data/qa.db')
    paths = []
    for src in (task/'new').rglob('*'):
        safe(src)
        if src.is_file():
            paths.append(src.relative_to(task/'new').as_posix())
    paths.append('.updates/python.txt')
    for name in paths:
        src = ROOT/name
        safe(src)
        if src.exists():
            dst = old/name
            dst.parent.mkdir(parents=True,exist_ok=True)
            copy_verified(src,dst)
    atomic(JOURNAL,json.dumps(dict(task=task.name,paths=paths)).encode())


def rollback():
    info = json.loads(JOURNAL.read_bytes())
    if not re.fullmatch('[0-9a-f]{32}',info['task']):
        raise ValueError('Nhật ký không hợp lệ.')
    task = WORK/info['task']
    old = task/'old'
    check_db(old/'data/qa.db')
    for name in info['paths']:
        path = ROOT/name
        if not path.resolve().is_relative_to(ROOT) or not ((task/'new'/name).is_file() or path==RUNTIME):
            raise ValueError('Đường dẫn khôi phục không hợp lệ.')
        if (old/name).exists():
            data = (old/name).read_bytes()
            if not path.exists() or data!=path.read_bytes():
                atomic(path,data)
        else:
            path.unlink(missing_ok=True)
    # Keep the failed copy for diagnosis, including any files created by migrations.
    if not (task/'failed-data').exists():
        (ROOT/'data').rename(task/'failed-data')
    shutil.copytree(old/'data',ROOT/'data',dirs_exist_ok=True,copy_function=copy_verified)
    check_db(ROOT/'data/qa.db')
    JOURNAL.unlink()


def runtime(task):
    req = task/'new/requirements.txt'
    if req.read_text('utf8')==(ROOT/'requirements.txt').read_text('utf8'):
        return Path(sys.executable)
    # Never install a new dependency over the working Python environment.
    folder = task/'runtime'
    subprocess.run([sys.executable,'-m','venv',folder],check=True,timeout=120)
    py = folder/'Scripts/python.exe'
    subprocess.run([py,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:',
                    '-r',req],check=True,timeout=300)
    subprocess.run([py,'-m','pip','check'],check=True,timeout=30)
    return py


def start(py,target=None):
    args = [py,'-B','app.py','--background']
    if target:
        args.append('--trial')
    token = secrets.token_hex(16)
    proc = subprocess.Popen(args,cwd=ROOT,env=dict(os.environ,QA_TRIAL_ID=token),creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if not target:
        return
    try:
        deadline = time.monotonic()+45
        while time.monotonic()<deadline and proc.poll() is None:
            try:
                with closing(http.client.HTTPConnection('127.0.0.1',PORT,timeout=2)) as conn:
                    conn.request('GET','/launcher/health')
                    response = conn.getresponse()
                    if response.status==200 and response.read()==f'{token}:{target}'.encode():
                        result('Đã cập nhật thành công lên v'+target+'.')
                        JOURNAL.unlink()
                        return
            except (OSError,http.client.HTTPException):
                pass
            time.sleep(.25)
        raise RuntimeError('Bản mới không khởi động được.')
    finally:
        if JOURNAL.exists() and proc.poll() is None:
            # Windows venv launchers spawn a separate interpreter.
            subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],timeout=10)
            proc.wait(timeout=10)


def verify_staging(task,digest):
    files = {}
    for path in (task/'new').rglob('*'):
        safe(path)
        if path.is_file():
            files[path.relative_to(task/'new').as_posix()] = path.read_bytes()
    hashes = {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
    if hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()!=digest:
        raise ValueError('Gói đã thay đổi sau khi xác minh.')
    return files


def install(task,target,digest):
    stage = 'chuẩn bị thư viện'
    try:
        files = verify_staging(task,digest)
        py = runtime(task)
        stage = 'sao lưu dữ liệu'
        backup(task)
        stage = 'thay tệp'
        verify_staging(task,digest)
        for name,data in files.items():
            atomic(ROOT/name,data)
        if py!=Path(sys.executable):
            atomic(RUNTIME,str(py.relative_to(ROOT)).encode('ascii'))
        stage = 'kiểm tra bản mới'
        start(py,target)
    except Exception:
        if JOURNAL.exists():
            rollback()
        result(f'Cập nhật thất bại khi {stage}. Đã giữ lại phiên bản trước.')
        start(sys.executable)


if __name__=='__main__':
    with (WORK/'worker.lock').open('a+b') as guard:
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        for _ in range(60):
            with socket.socket() as s:
                s.settimeout(.2)
                if s.connect_ex(('127.0.0.1',PORT))!=0:
                    break
            time.sleep(.2)
        else:
            sys.exit('Hãy đóng QA Studio trước khi khôi phục.')
        if sys.argv[1]=='recover':
            (WORK/'active').unlink(missing_ok=True)
            if JOURNAL.exists():
                rollback()
                result('Đã khôi phục bản trước sau khi cập nhật bị gián đoạn.')
        else:
            install(WORK/sys.argv[1],sys.argv[2],sys.argv[3])
            (WORK/'active').unlink(missing_ok=True)
