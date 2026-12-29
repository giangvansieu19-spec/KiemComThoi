# Lịch sử cập nhật QA Studio

## v1.2.1

- Cấu hình API Key dùng chung tại Cài đặt chung → Trợ lý AI. Kiểm tra kết nối trước khi lưu và mã hóa khóa bằng Windows DPAPI.
- Mở cài đặt AI ngay trong Soạn kịch bản và tiếp tục với bản nháp sau khi lưu.

## v1.2.0

- Thêm Cài đặt chung → Cập nhật phần mềm. Tự kiểm tra GitHub Releases tối đa một lần mỗi 24 giờ và báo ở chân trang. Người dùng xác nhận trước khi cài.
- Hỗ trợ gói ZIP đã ký Ed25519. Kiểm tra phiên bản, danh sách tệp và SHA-256 trước khi thay tệp.
- Sao lưu dữ liệu và các tệp được thay thế. Kiểm tra máy chủ mới trên localhost và khôi phục nếu khởi động thất bại.

## v1.1.1

- Tách môi trường, tài khoản và nguồn Excel theo dự án. Ghi nhớ lựa chọn môi trường của từng dự án trên trình duyệt.
- Kiểm tra dự án khi lưu kịch bản, ghi thao tác, chọn phần tử, thực thi và tải dữ liệu. Nhóm môi trường theo dự án trong cài đặt Telegram.
- Tạo bản sao SQLite cục bộ trước khi nâng cấp dữ liệu cũ. Vào **Môi trường → Chưa gán dự án** để xử lý dữ liệu chưa xác định được dự án.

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
