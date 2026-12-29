"""Shared status labels and Excel exports."""
import io

import openpyxl

RESULT_LABELS={'Đạt':'PASS','Lỗi':'FAIL','Chưa chạy':'NOT RUN','Đang chạy':'RUNNING','Đã dừng':'STOPPED','Bỏ qua':'SKIPPED'}

def result_label(value):
    parts=(value or '').split(' · ')
    for i,part in enumerate(parts):
        for status,label in RESULT_LABELS.items():
            if part==status or part.startswith(status+' '):
                parts[i]=label+part[len(status):]
                break
    return ' · '.join(parts)

def workbook(kind, records):
    b=openpyxl.Workbook()
    w=b.active
    if kind=='runs':
        w.append(['Ngày','Kịch bản','Môi trường','Tài khoản','Kết quả','Giây','Chi tiết','Ảnh','Luồng','Thứ tự','Kết quả luồng','Mã lần chạy','Nhóm lỗi','Bước lỗi','Mong đợi','Thực tế'])
        for r in records:
            n=r.get('failedStep') or 0
            metrics=r.get('metrics',[])
            failed=metrics[n-1] if 0<n<=len(metrics) else {}
            row=dict(r,status=result_label(r.get('status')),flowResult=result_label(r.get('flowResult')),error=r.get('error') or r.get('reason',''))
            w.append([row.get(k,'') for k in 'date name env account status seconds error shot flowName position flowResult batch failureGroup failedStep'.split()]
                     +[failed.get('expected',''),failed.get('actual','')])
    elif kind=='sources':
        w.append(['Khóa','Giá trị'])
        w.append(['DH01','Đã thanh toán'])
    else:
        w.append(['Kịch bản','Thao tác','Đối tượng','Giá trị','Timeout (giây)','Phạm vi lưu'])
        for r in records if kind=='cases' else [dict(name='Tìm kiếm',steps=[['Nhập','hint=Tìm kiếm','Hà Nội'],['Bấm','Tìm',''],['Thấy','Hà Nội','']])]:
            lines=list(r['steps'])
            for note in reversed(r.get('notes',[])):
                lines.insert(note['at'],['Ghi chú',note['text']])
            for s in lines: w.append([r['name'],*s])
    for row in w:
        for cell in row:
            if isinstance(cell.value,str): cell.data_type='s'
    for col in 'ABCDEFGHIJKLMNOP': w.column_dimensions[col].width=34
    w.freeze_panes='A2'
    out=io.BytesIO()
    b.save(out)
    return out.getvalue()
