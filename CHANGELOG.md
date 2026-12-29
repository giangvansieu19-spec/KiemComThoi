# Lịch sử cập nhật QA Studio

## v1.1.0 — 29/12/2026

### Tính năng mới

- Dùng chung một bot Telegram cho nhiều dự án, chọn môi trường và điều kiện nhận báo cáo.
- Mở QA Studio từ lối tắt Windows, dùng lại phiên đang chạy và thoát từ menu ứng dụng.
- Hiển thị phiên bản ở cuối trang theo mã phiên bản của máy chủ.

### Sửa lỗi và cải tiến

- Hoàn tác thay đổi trong cơ sở dữ liệu nếu cập nhật cấu hình Telegram gặp lỗi khi xóa dự án hoặc khôi phục bản sao lưu.
- Kiểm tra lại kết nối trước khi gửi tệp đính kèm và chặn thoát khi còn báo cáo đang gửi.
- Tách mã nghiệp vụ vào `core/` và mã khởi động vào `launcher/`.

### Lưu ý khi nâng cấp

Trước khi cập nhật từ bản có `data/qa.db` trong Git, hãy dừng ứng dụng và sao chép thư mục `data` ra ngoài dự án. Phiên bản này ngừng theo dõi cơ sở dữ liệu trong Git. Sau khi cập nhật, mở `QA Studio.bat` thay cho `Start.bat`.
