"""Signed QA Studio releases. No repository credentials or test data in requests."""
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from core import __version__

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / '.updates'
REPO = 'giangvansieu19-spec/KiemComThoi'
LIMIT = 32 * 1024 * 1024
REQUIRED = {'app.py','QA Studio.bat','requirements.txt','core/__init__.py','launcher/launcher.py',
            'launcher/updates.py','launcher/worker.py','launcher/release.pub','launcher/desktop.ps1',
            'web/index.html','web/updates.js','web/studio.js','web/studio.css'}
mutex = threading.Lock()


def version(tag):
    if not re.fullmatch(r'(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}',tag,re.ASCII):
        raise ValueError('Số phiên bản không hợp lệ.')
    return tuple(map(int,tag.split('.')))


def checked_files(raw, public, expected=None):
    if not 0 < len(raw) <= LIMIT:
        raise ValueError('Gói cập nhật vượt 32 MB hoặc trống.')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if (len(names)>300 or len(set(n.lower() for n in names))!=len(names)
                or sum(i.file_size for i in z.infolist())>LIMIT
                or not {'manifest.json','signature'} <= set(names)):
            raise ValueError('Cấu trúc ZIP không hợp lệ.')
        meta = z.read('manifest.json')
        try:
            Ed25519PublicKey.from_public_bytes(public).verify(z.read('signature'),meta)
        except InvalidSignature:
            raise ValueError('Chữ ký gói cập nhật không hợp lệ.') from None
        info = json.loads(meta)
        target = info['version']
        if info['app']!='QA Studio' or expected and target!=expected:
            raise ValueError('Gói không đúng ứng dụng hoặc phiên bản đã chọn.')
        if version(target)==version(__version__):
            raise ValueError(f'Bạn đang dùng QA Studio v{target}. Không cần cài lại.')
        if version(target)<version(__version__):
            raise ValueError(f'Gói v{target} cũ hơn bản đang dùng. Không hỗ trợ hạ phiên bản.')
        paths = set(info['files'])
        if not REQUIRED <= paths or paths | {'manifest.json','signature'} != set(names):
            raise ValueError('Gói thiếu tệp bắt buộc hoặc có tệp ngoài danh sách.')
        files = {}
        for name in paths:
            if name not in REQUIRED and not re.fullmatch(r'(?:core|launcher|web)/[\w-]+\.(?:py|js|css|woff2|ico|svg|txt|html|ps1)',name,re.ASCII):
                raise ValueError('Tên tệp cập nhật không hợp lệ.')
            data = z.read(name)
            if hashlib.sha256(data).hexdigest()!=info['files'][name]:
                raise ValueError('Tệp sai mã SHA-256.')
            if name.endswith('.py'):
                compile(data,name,'exec')
            files[name] = data
        if bytes.fromhex(files['launcher/release.pub'].decode())!=public:
            raise ValueError('Gói thay đổi khóa phát hành.')
        return target,files


def fetch(url,limit):
    with requests.get(url,timeout=(5,15),stream=True) as r:
        r.raise_for_status()
        out = bytearray()
        for part in r.iter_content(65536):
            out.extend(part)
            if len(out)>limit:
                raise ValueError('Dữ liệu tải về quá lớn.')
        return bytes(out)


def cache():
    try:
        return json.loads((WORK/'check.json').read_text('utf8'))
    except (OSError,ValueError):
        return {}


def status(action):
    with mutex:
        WORK.mkdir(exist_ok=True)
        data = cache()
        auto = not (WORK/'manual').exists()
        if action=='off':
            (WORK/'manual').touch()
            auto = False
        if action=='on':
            (WORK/'manual').unlink(missing_ok=True)
            auto = True
        if action=='check' or (action in ('auto','on') and auto and time.time()-data.get('checked',0)>=86400):
            data = {'checked':int(time.time())}
            try:
                release = json.loads(fetch(f'https://api.github.com/repos/{REPO}/releases/latest',1024*1024))
                tag = release['tag_name']
                if not tag.startswith('v') or release.get('draft') or release.get('prerelease'):
                    raise ValueError()
                latest = tag[1:]
                version(latest)
                has_zip = any(a['name']==f'QA-Studio-{latest}.zip' for a in release['assets'])
                data.update(latest=latest,notes=(release.get('body') or '')[:2000],package=has_zip)
            except (requests.RequestException,ValueError,KeyError,TypeError,AttributeError):
                data['warning']='Không thể kiểm tra phiên bản trên GitHub. Vui lòng thử lại sau hoặc dùng ZIP đã ký.'
            temp=WORK/'check.tmp'
            temp.write_text(json.dumps(data),'utf8')
            temp.replace(WORK/'check.json')
        available = bool(data.get('latest') and version(data['latest'])>version(__version__))
        result = WORK/'result.txt'
        return dict(data,auto=auto,current=__version__,available=available,
                    result=result.read_text('utf8') if result.exists() else '')


def prepare(raw,expected):
    if expected:
        version(expected)
        if expected!=cache().get('latest'):
            raise ValueError('Hãy kiểm tra lại phiên bản.')
        raw = fetch(f'https://github.com/{REPO}/releases/download/v{expected}/QA-Studio-{expected}.zip',LIMIT)
    target,files = checked_files(raw,bytes.fromhex((ROOT/'launcher/release.pub').read_text()),expected)
    task = WORK/uuid.uuid4().hex
    task.mkdir(parents=True)
    for name,data in files.items():
        path = task/'new'/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
    # Keep the current recovery program independent of the incoming version.
    shutil.copyfile(ROOT/'launcher/worker.py',WORK/'worker.py')
    hashes = {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
    return task,target,hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()


def launch(task,target,digest):
    subprocess.Popen([sys.executable,'-I','-B',str(WORK/'worker.py'),task.name,target,digest],
                     cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
