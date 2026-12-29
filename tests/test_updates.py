import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from launcher import updates, worker, release


class UpdateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.work = self.root/'.updates'
        self.work.mkdir()
        self.key = release.Ed25519PrivateKey.generate()
        self.public = self.key.public_key().public_bytes_raw()
        self.files = {f:(updates.ROOT/f).read_bytes() for f in release.FILES}
        self.files['launcher/release.pub'] = self.public.hex().encode()
        self.target = '91.0.0'

    def package(self):
        stream = io.BytesIO()
        release.build(stream,self.key,self.target,self.files)
        return stream.getvalue()

    def test_signature_digest_and_version(self):
        raw = self.package()
        self.assertEqual(updates.checked_files(raw,self.public)[1],self.files)
        with self.assertRaises(ValueError):
            updates.checked_files(raw,release.Ed25519PrivateKey.generate().public_key().public_bytes_raw())
        tampered = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as src,zipfile.ZipFile(tampered,'w') as dst:
            for name in src.namelist():
                dst.writestr(name,b'changed' if name=='app.py' else src.read(name))
        with self.assertRaisesRegex(ValueError,'SHA-256'):
            updates.checked_files(tampered.getvalue(),self.public)
        self.target = updates.__version__
        with self.assertRaisesRegex(ValueError,'Không cần cài lại'):
            updates.checked_files(self.package(),self.public)
        self.target = '1.0.0'
        with self.assertRaisesRegex(ValueError,'Không hỗ trợ hạ phiên bản'):
            updates.checked_files(self.package(),self.public)

    def test_invalid_paths_even_if_signed(self):
        for name in ('../outside.py','data/qa.db','web/../app.py','web/INDEX.html'):
            self.files[name] = b''
            with self.assertRaises(ValueError):
                updates.checked_files(self.package(),self.public)
            del self.files[name]

    def test_daily_check_and_offline(self):
        response = dict(tag_name='v91.0.0',assets=[{'name':'QA-Studio-91.0.0.zip'}])
        with patch.object(updates,'WORK',self.work),patch.object(updates,'fetch',return_value=json.dumps(response)) as fetch:
            self.assertTrue(updates.status('auto')['available'])
            updates.status('auto')
            fetch.assert_called_once()
            updates.status('off')
            with patch.object(updates.time,'time',return_value=9999999999):
                updates.status('auto')
                fetch.assert_called_once()
            fetch.side_effect = updates.requests.ConnectionError()
            self.assertIn('warning',updates.status('check'))

    def test_restart_after_interruption(self):
        task = self.work/('a'*32)
        (task/'new').mkdir(parents=True)
        (task/'new/app.py').write_bytes(b'new')
        (self.root/'app.py').write_bytes(b'old')
        (self.root/'data').mkdir()
        db = self.root/'data/qa.db'
        con = sqlite3.connect(db)
        con.execute('create table items(id,k,v)')
        con.close()
        original = db.read_bytes()
        with patch.multiple(worker,ROOT=self.root,WORK=self.work,JOURNAL=self.work/'pending.json',RUNTIME=self.work/'python.txt'):
            worker.backup(task)
            db.write_bytes(b'broken')
            (self.root/'app.py').write_bytes(b'new')
            worker.rollback()
            self.assertFalse(worker.JOURNAL.exists())
            self.assertEqual(db.read_bytes(),original)
            self.assertEqual((self.root/'app.py').read_bytes(),b'old')
