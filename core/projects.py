"""Project deletion preview and attachment validation."""
import hashlib
import json
import re
import zipfile

from .backup import DOCUMENT_FILE
from .evidence import shot_files
from . import steps as steps_api


def preview(folder,data):
    names=shot_files(data['runs'])
    if any(not re.fullmatch(r'[0-9a-f]{32}\.png',n) or (folder/n).is_symlink() for n in names):
        raise ValueError('Tên tệp ảnh không hợp lệ')
    documents={r['file'] for r in data['docs'] if r.get('file')}
    sources={r['file'] for r in data['sources'] if r.get('file')}
    if any(not re.fullmatch(r'[a-f0-9]{32}\.xlsx',n) or (folder/n).is_symlink() for n in sources):
        raise ValueError('Tên tệp dữ liệu không hợp lệ.')
    if any(not DOCUMENT_FILE.fullmatch(n) or (folder/n).is_symlink() for n in documents):
        raise ValueError('Tên tệp tài liệu không hợp lệ.')
    attachments=set().union(*(steps_api.fixed_refs(c) for c in data['cases']))
    if any((folder/n).is_symlink() for n in attachments): raise ValueError('Tệp cố định không hợp lệ.')
    files=sorted(n for n in names|documents|attachments|sources if (folder/n).is_file())
    counts={k:len(v) for k,v in data.items()}
    counts.update(photos=len(names.intersection(files)),missing=len(names|documents|attachments|sources)-len(files))
    revision=hashlib.sha256(json.dumps([data,files],ensure_ascii=False).encode()).hexdigest()
    return data,files,dict(counts=counts,revision=revision)

def archive(folder,path,project,data,files):
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED) as z:
        z.writestr('project.json',json.dumps(dict(project=project,**data),ensure_ascii=False))
        for name in files:
            section='sources' if name.endswith('.xlsx') else 'attachments' if name.endswith('.qafile') else 'images' if name.endswith('.png') else 'documents'
            z.write(folder/name,section+'/'+name)
    with zipfile.ZipFile(path) as z:
        if z.testzip(): raise ValueError('Sao lưu bị lỗi. Chưa xóa dữ liệu.')
