"""Maintainer only. Run python -m launcher.release to build the signed asset."""
import hashlib
import json
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from .updates import ROOT, REQUIRED, __version__

# Explicit list so a stray local file can never enter a release.
FILES = REQUIRED | set("""
core/backup.py core/environments.py core/evidence.py core/projects.py core/reports.py
core/steps.py core/telegram.py core/variables.py core/wait.py launcher/__init__.py
web/Inter-LICENSE.txt web/demo.html web/inter-latin-600.woff2 web/locator-risk.js
web/picker.js web/qa-studio.ico web/qa-studio.svg web/record.js web/telegram.js
""".split())


def build(path,key,version,files):
    manifest = json.dumps(dict(app='QA Studio',version=version,
        files={name:hashlib.sha256(b).hexdigest() for name,b in files.items()}),sort_keys=True).encode()
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.json',manifest)
        archive.writestr('signature',key.sign(manifest))
        for name,data in files.items():
            archive.writestr(name,data)


if __name__=='__main__':
    from app import secret
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(secret((ROOT/'.signing/release.dpapi').read_text(),True)))
    if key.public_key().public_bytes_raw().hex()!=(ROOT/'launcher/release.pub').read_text().strip():
        raise SystemExit('Khóa ký không phù hợp.')
    (ROOT/'dist').mkdir(exist_ok=True)
    path = ROOT/'dist'/f'QA-Studio-{__version__}.zip'
    build(path,key,__version__,{name:(ROOT/name).read_bytes() for name in sorted(FILES)})
    print(path)
