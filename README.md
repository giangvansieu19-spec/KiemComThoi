# QA Studio trên Windows

Xem [lịch sử cập nhật](CHANGELOG.md) và lưu ý trước khi nâng cấp.

Khi phát hành, cập nhật `__version__` trong `core/__init__.py`, ghi thay đổi vào `CHANGELOG.md` và tạo Git tag có tiền tố `v` cho cùng phiên bản. Footer đọc phiên bản từ máy chủ. Các lần push thông thường giữ nguyên số phiên bản.

### Cập nhật phần mềm từ v1.2.0

Mở **Cài đặt chung → Cập nhật phần mềm** để kiểm tra hoặc tắt kiểm tra tự động. QA Studio chỉ hỏi GitHub về Release chính thức tối đa mỗi 24 giờ khi mở ứng dụng. Có thể bấm **Kiểm tra cập nhật** bất cứ lúc nào. Với kho riêng tư hoặc máy không truy cập được GitHub, dùng **Chọn gói ZIP đã ký**. Cần Internet để cài thư viện nếu requirements.txt thay đổi và thư viện chưa có sẵn.

Lưu công việc, đóng các tab QA Studio khác, kết thúc phiên Chrome và chờ các tác vụ hoàn tất. Bấm **Cập nhật ngay**, xác nhận và đợi trang tự tải lại. Nếu bị gián đoạn, mở lại **QA Studio.bat** để khôi phục. Hãy chờ ít nhất 75 giây nếu bản thử còn giữ cổng. Không xóa thư mục `.updates` vì có thể chứa môi trường Python đang dùng, bản sao dữ liệu nhạy cảm và nhật ký khôi phục. Mỗi lần cập nhật cần đủ chỗ cho một bản sao thư mục data và mã nguồn. Bản sao nằm trong `.updates/<mã lần cập nhật>/old`. Bản sao cục bộ không được mã hóa riêng. Trên máy lập trình, hãy lưu các chỉnh sửa mã nguồn trước khi cài.

**Dành cho người phát hành**. Chạy `.venv\Scripts\python.exe -B -m launcher.release` từ thư mục dự án trên máy ký, sau đó đính kèm `dist/QA-Studio-X.Y.Z.zip` vào GitHub Release chính thức có tag `vX.Y.Z` và ghi nội dung thay đổi. Dùng đúng tên gói. ZIP mã nguồn tự tạo của GitHub không có chữ ký phù hợp. Mọi máy phải cài bản đầu tiên có khóa công khai tin cậy trước khi nhận bản cao hơn. Không đưa `.signing`, `.updates`, `data` hay `.venv` lên GitHub. Khóa ký `.signing/release.dpapi` được bảo vệ bằng Windows DPAPI theo tài khoản Windows. Nếu mất quyền truy cập khóa, cần phân phối lại bản có khóa công khai mới qua kênh tin cậy. Việc sao chép riêng tệp DPAPI sang máy khác không đảm bảo khôi phục được khóa.

**Trước khi cập nhật từ bản từng lưu database trên Git**, hãy sao lưu trong Cài đặt chung và giữ một bản sao thư mục `data` ngoài thư mục dự án khi ứng dụng đã dừng. Git có thể xóa tệp được theo dõi trước đó khi nhận thay đổi. Bản mới lưu `data/qa.db` cục bộ và bỏ qua thư mục `data` khi thêm mã nguồn vào Git.

Khi mở lại shortcut, ứng dụng kiểm tra tab đang hoạt động. Nếu trình duyệt vừa gặp sự cố, có thể cần đợi tối đa 75 giây hoặc mở địa chỉ localhost trực tiếp. Khi thoát, các tab cùng trình duyệt được thông báo. Hãy lưu thay đổi ở mọi tab trước khi thoát. Nếu còn báo cáo Telegram trong hàng đợi, hãy đợi gửi xong rồi bấm Thoát lại.

Cài Python 3.11 trở lên và Google Chrome trên Windows. Tải đầy đủ dự án, giải nén vào thư mục có quyền ghi rồi nhấp đúp `QA Studio.bat`. Lần đầu cần Internet để cài thư viện. Tệp khởi động tự tạo `.venv`, kiểm tra `requirements.txt` và chỉ chạy cài đặt khi cần. Không cần sao chép `.venv` từ máy khác hay kích hoạt môi trường thủ công.

Lần đầu chạy, ứng dụng tạo lối tắt **QA Studio** có logo trên Desktop và ngay cạnh `QA Studio.bat`. Cửa sổ lệnh tự đóng sau khi máy chủ sẵn sàng. Mở lại lối tắt sẽ dùng máy chủ đang chạy. Nếu trình duyệt không tự mở, vào http://127.0.0.1:8765.

Đóng tab vẫn giữ máy chủ chạy. Để dừng máy chủ cho tất cả các tab, lưu thay đổi, kết thúc các phiên kiểm thử và chọn **Thoát ứng dụng → Thoát** ở cuối menu. Bạn cũng có thể chạy `& ".\QA Studio.bat" stop` trong PowerShell tại thư mục dự án. Nếu đang chạy bản cũ, nhấn Ctrl+C trong cửa sổ cũ trước khi mở bản mới. Nếu môi trường Python bị lỗi sau khi đổi máy hoặc nâng cấp Python, đổi tên `.venv` thành `.venv-old` rồi mở lại `QA Studio.bat`. Giữ nguyên thư mục `data`.

## Chuyển dữ liệu sang máy khác

1. Trên máy cũ, dừng chạy kiểm thử và mở **Cài đặt chung → Xuất bản sao ZIP**. Tìm tệp QA_Backup trong mục Tải xuống. Chuyển tệp qua kênh được phép.
2. Trên máy mới, mở cùng phiên bản QA Studio, vào **Cài đặt chung**, chọn ZIP và bấm **Kiểm tra dữ liệu**. Kiểm tra ngày, số lượng bản ghi và tệp thiếu. Nếu thiếu tệp, kiểm tra lại máy nguồn trước khi tiếp tục.
3. Chỉ xác nhận **Khôi phục toàn bộ** nếu muốn thay thế tất cả dự án, kể cả dự án lưu trữ. Ứng dụng tạo ZIP dự phòng trong data/QA_before_restore_*.zip trước khi thay thế. Nếu cần quay lại, chọn ZIP dự phòng và thực hiện các bước trên.
4. Kiểm tra địa chỉ môi trường, SSO và chính sách tự dọn lịch sử. Vào **Tài khoản → Sửa** để nhập lại mật khẩu. Nếu dùng AI, nhập lại khóa trong Cài đặt chung → Trợ lý AI trên máy mới.

Bản sao gồm các bản ghi SQLite, tài liệu, nguồn Excel và ảnh còn liên kết. Không kèm mật khẩu đã lưu trong Tài khoản, khóa API từ biến môi trường, tệp rời hoặc các bản sao cũ. ZIP không mã hóa. Nội dung kịch bản, ảnh và tài liệu có thể chứa thông tin nhạy cảm. Chỉ dùng ZIP tin cậy, không đưa lên GitHub. Giới hạn 256 MB cho tệp nén và tổng dữ liệu giải nén. Bước kiểm tra có hiệu lực 10 phút. ZIP của chức năng xóa riêng một dự án không dùng được ở đây. Chưa hỗ trợ nhập bổ sung hay đồng bộ tự động.

## Thử trong 2 phút

1. Vào Thực thi, chọn Thử nghiệm nội bộ rồi bấm Chạy riêng cạnh Tạo đơn hàng mẫu. Xem Tổng quan và Lịch sử & báo cáo.
2. Vào Kịch bản kiểm thử → Ghi thao tác, bấm Bắt đầu ghi. Trong Chrome mới, nhập Lan rồi bấm Tạo đơn. Quay về ứng dụng, bấm Dừng, đợi ghi xong rồi bấm Dùng 2 bước.
3. Đặt tên, thêm bước Thấy với đối tượng Đã tạo đơn cho Lan rồi lưu. Chạy lại. Nếu muốn thử luồng báo lỗi, đổi Lan trong bước Thấy thành tên khác. Mở Chi tiết của lần lỗi rồi chọn Tạo phiếu lỗi.
4. Trước khi chạy hệ thống thật, tạo môi trường thử nghiệm riêng. Chỉ chạy kịch bản đã xem xét trên hệ thống được phép. Các thao tác có thể thay đổi dữ liệu. Mỗi ca mở phiên mới, nút Dừng khi chạy loạt có hiệu lực giữa các ca.

## Thống kê theo dự án

Chọn Quản lý dự án để tạo, đổi tên, lưu trữ, khôi phục hoặc xóa dự án. Bộ chọn dự án ở đầu trang vẫn dùng được khi làm việc ở các màn hình khác.

Chọn dự án ở đầu màn hình. Dữ liệu cũ thuộc Dự án mặc định. Bạn có thể đổi tên dự án này, tạo thêm dự án rồi quay lại Kịch bản kiểm thử → ⋮ → Chuyển dự án để phân loại kịch bản cũ cùng lịch sử và phiếu lỗi liên kết. Kịch bản tạo mới và nhập Excel thuộc dự án đang chọn. Chạy theo nhóm, lịch sử, phiếu lỗi và xuất Excel chỉ áp dụng cho dự án đó.

Tổng quan tính mỗi kịch bản hiện có một lần theo kết quả gần nhất còn lưu trên các môi trường. Tỷ lệ đạt bằng số kịch bản đạt chia cho số kịch bản có kết quả. Chưa chạy gồm cả kịch bản đã bị xóa hết lịch sử. Biểu đồ 7 ngày tính mọi lượt chạy, kể cả chạy lại.

## Tách Site Staging và Site Prod

Thanh đầu trang dùng chung bộ chọn dự án và môi trường. Chọn môi trường cụ thể trước khi chạy hoặc ghi. Khi đang xem tất cả môi trường, hãy kiểm tra lại môi trường thực thi trước khi chạy. Cảnh báo Production yêu cầu xác nhận kể cả khi chạy lại.

Trong Kịch bản kiểm thử, tìm theo tên rồi chọn Sửa. Dùng ◎ để chọn đối tượng trên trang, ⌕ để kiểm tra định vị và ⋮ để chèn, nhân bản hoặc xóa bước. Khi đóng trình soạn với nội dung chưa lưu, ứng dụng sẽ hỏi xác nhận. Kịch bản có các bước khác với lần chạy gần nhất sẽ hiện Đã sửa · Cần chạy lại. Các lượt cũ vẫn nằm trong lịch sử, nhưng chưa được tính là kết quả của phiên bản mới.

Mỗi môi trường thuộc một dự án. Tài khoản, kịch bản, luồng và nguồn Excel chỉ dùng trong dự án và môi trường tương ứng. Tài liệu dùng chung giữa các môi trường trong cùng dự án. Chính sách dọn lịch sử áp dụng toàn ứng dụng.

Khi mở v1.1.1 lần đầu với dữ liệu cũ, QA Studio tạo bản sao SQLite trong `data/QA_before_env_*.db` trước khi chuyển đổi. Bản sao chứa dữ liệu cục bộ, cần được bảo quản như `qa.db`. Môi trường dùng chung được tách theo các dự án đã sử dụng. Nếu chưa đủ thông tin, hãy chọn dự án ở đầu trang rồi vào **Môi trường → Chưa gán dự án → Gán dự án**. Kiểm tra kỹ URL trước khi xác nhận.

Khi chuyển kịch bản, hãy chọn môi trường ở dự án đích. Lịch sử đi cùng kịch bản và giữ tên môi trường cũ trong nhóm Chưa gán. Hãy cấu hình lại tài khoản và biến phù hợp ở dự án đích.

1. Trong Kịch bản kiểm thử, chọn Chưa gán → Sửa → chọn môi trường → Lưu. Làm tương tự tại Nguồn dữ liệu bằng nút Gán môi trường. Các bản ghi cũ chưa gán không chạy được.
2. Muốn giữ bản Staging, chọn ⋮ → Nhân bản rồi chọn Prod và xem lại bản sao. Mặc định giữ biến tài khoản, định vị, thao tác và Timeout. Giá trị nhập, lựa chọn, kết quả so sánh và chữ hiển thị cần kiểm tra được để trống. Kiểm tra lại cả URL, XPath, khóa Excel và dữ liệu trước khi lưu. Khi nhập Excel phải chọn một môi trường cho toàn bộ tệp.
3. Mở Môi trường → Sửa và bật Production cho hệ thống thật. Tên có từ riêng Pro, Prod hoặc Production luôn yêu cầu xác nhận. Chọn môi trường trong Thực thi để lọc kịch bản, tài khoản, nguồn, kết quả gần nhất và lịch sử. Đổi môi trường xóa lựa chọn tạm thời. Chọn Đã chọn hoặc Tất cả đang hiển thị rồi bấm Chạy. Tìm kiếm thu hẹp danh sách và bỏ chọn kịch bản bị ẩn.
4. Tổng quan và Lịch sử & báo cáo cho phép chọn tất cả hoặc một môi trường. Lịch sử giữ môi trường gốc kể cả khi gán lại kịch bản. Bản ghi cũ thiếu mã môi trường có thể xem ở Chưa gán.

## Lưu trữ và xóa dự án

Giữ ít nhất một dự án hoạt động. Khi chỉ còn một dự án, hãy tạo thêm hoặc khôi phục một dự án khác để có thể lưu trữ hoặc xóa dự án hiện tại. Các thao tác này bị khóa khi công cụ đang chạy.

- Lưu trữ ẩn dự án và tạm ngừng tự dọn lịch sử của dự án đó. Chọn Đã lưu trữ → Khôi phục để sử dụng lại. Sau khi khôi phục, chính sách dọn lịch sử lại áp dụng nếu đang bật.
- Xóa dự án yêu cầu nhập đúng tên. Thao tác này xóa vĩnh viễn môi trường, tài khoản, nguồn Excel, biến, tài liệu, kịch bản, luồng, lịch sử, phiếu lỗi và các tệp chỉ thuộc dự án đó. Tệp còn được dự án khác sử dụng, ảnh đã tách khỏi log và bản sao lưu trước đây vẫn còn. Nhật ký xóa được lưu trong SQLite.
- Tùy chọn sao lưu mặc định bật. Tệp project-*.zip nằm trong data chứa project.json và các ảnh còn liên kết, không mã hóa và chưa có chức năng nhập lại tự động. Giữ tệp ở nơi được bảo vệ. Nếu sao lưu thất bại, ứng dụng dừng trước khi xóa.

## Đăng nhập qua SSO

Nếu trang đăng nhập chuyển sang máy chủ khác, công cụ sẽ chặn tự điền và ghi địa chỉ máy chủ bị chặn trong kết quả mới. Xác minh địa chỉ với quản trị viên trước khi vào Môi trường → Sửa → Địa chỉ đăng nhập SSO tin cậy. Chỉ nhập dạng https://sso.example.com, kèm cổng nếu cần. Không dùng đường dẫn hoặc tham số phiên đăng nhập. Cấu hình áp dụng cho tất cả tài khoản thuộc môi trường này. Xóa nội dung ô và lưu để thu hồi quyền tự điền tại máy chủ SSO.

## Quan sát từng bước

Trong Thực thi → Chế độ chạy, chọn Xem chậm trước khi chạy. Mặc định Chrome nghỉ 2 giây trước mỗi bước và giữ trang cuối 15 giây sau mỗi kịch bản, kể cả khi lỗi. Có thể chọn từ 0,5 đến 10 giây trước mỗi bước và giữ trang tối đa 300 giây. Khi đang giữ trang, bấm Dừng ở QA Studio để kết thúc sớm và bỏ các kịch bản còn lại trong loạt.

Trình duyệt ghi nhớ tùy chọn này. Tắt Xem chậm để chạy bình thường hoặc chạy ẩn. Thời gian xem thêm không tính vào thời gian thực thi trong báo cáo. Xem chậm không thay đổi Timeout và không mô phỏng gõ từng ký tự.

## Chờ trang chậm

Vào Cài đặt chung → Thời gian chờ → Đổi thời gian chờ để đổi mặc định dùng chung cho mọi dự án. Mặc định đối tượng 30 giây, mở và tải trang 60 giây, chuyển trang 60 giây. Trong Soạn kịch bản, để trống Timeout (s) để dùng mặc định hoặc nhập số nguyên 1–300. Excel hỗ trợ cột thứ năm Timeout (giây), tệp mẫu cũ bốn cột vẫn dùng được.

| Thao tác | Đối tượng | Giá trị | Khi nào tiếp tục |
|---|---|---|---|
| Thấy | Trang chủ | | Khi chữ hoặc phần tử xuất hiện |
| Chờ biến mất | css=.loading | | Khi đối tượng ẩn hoặc không tồn tại, kể cả ngay từ đầu |
| Chờ tải trang | | | Khi trang hiện tại phát sự kiện load, có thể trước khi dữ liệu tải xong |
| Chờ chuyển trang | `**/home**` | | Khi URL khớp mẫu hoặc URL đầy đủ đã nhập |
| Chờ có thể bấm | Lưu | | Khi có thể bấm, không thực hiện cú bấm |
| Chờ cố định | | 5 | Sau đúng thời lượng đã đặt tính bằng giây |

Ví dụ sau khi bấm ĐĂNG NHẬP, thêm Thấy với đối tượng là dòng chữ duy nhất trên trang đã đăng nhập và Timeout 60. Nếu dòng chữ xuất hiện sau 3 giây, bước tiếp theo chạy ngay. Kịch bản cũ có bước Chờ hiển thị vẫn chạy được. Với trang hiển thị dữ liệu muộn, ưu tiên chờ phần tử xác nhận dữ liệu đã sẵn sàng.

## Chọn đối tượng và dùng XPath

Trong Soạn kịch bản, chọn môi trường và thêm bước Thấy hoặc Bấm. Bấm Chọn trên website. Trong Chrome, di chuột để xem viền xanh rồi bấm đối tượng. Dùng F2 để tạm tắt chế độ chọn khi cần chuyển trang, sau đó nhấn F2 lần nữa. Phiên chọn giới hạn 5 phút và chỉ hỗ trợ trang chính. Khi thao tác bình thường, các thay đổi trên website có hiệu lực thật.

Ô Đối tượng tự điền lựa chọn đầu tiên. Danh sách bên dưới cho phép đổi sang XPath nếu có. Ưu tiên ID ổn định hoặc XPath ngắn. Có thể dán trực tiếp `//h1[@id='kc-page-title']` cho tiêu đề hoặc `//input[@id='kc-login']` cho nút. Các ID này chỉ là ví dụ. Không lưu thông tin nhạy cảm trong định vị.

Kiểm tra đếm số phần tử trên phiên mới tại URL môi trường, không chạy các bước trước và không đăng nhập. Với trang cần đăng nhập, dùng F2 trong phiên chọn để tự điều hướng. Kiểm tra lại môi trường ở màn hình Thực thi khi chạy.

## Làm việc với dữ liệu

Chọn Nhập Excel để tải tệp mẫu hoặc nhập dữ liệu. Nếu đã lọc một môi trường cụ thể, hộp thoại sẽ hiển thị môi trường đó làm đích. Muốn đổi đích, đóng hộp thoại và chọn lại bộ lọc.

- Tạo tài khoản theo môi trường. Chức vụ và quyền mô tả quyền được cấp ở hệ thống đích. Dùng giá trị {{user}} và {{pass}} trong bước Nhập. Nếu ghi đăng nhập, thay tên người dùng đã ghi bằng {{user}}.
- Trong Kịch bản kiểm thử, tải mẫu .xlsx. Mỗi bước một dòng, lặp tên cho các bước cùng ca. Nhập lại tạo bản mới. Định dạng ô Text để giữ số 0 đầu.
- Trong Nguồn dữ liệu, tải mẫu .xlsx và nhập bản được phép sử dụng. Khi chạy chọn nguồn tương ứng. Bước Dữ liệu với đối tượng DH01 và giá trị Đã thanh toán kiểm tra dòng đầu tiên khớp khóa. Tệp là ảnh chụp dữ liệu tại thời điểm nhập, cần nhập lại khi dữ liệu thay đổi.
- Tài liệu đặc tả lưu tệp gốc để tải lại. Không tự phân tích Word hay PDF.
- Ghi thao tác hỗ trợ trường nhập, danh sách chọn và nút phổ biến trên trang chính cùng nguồn. Kiểm tra lại các bước, nhất là khi đổi trang. Với giao diện phức tạp, iframe, cửa sổ mới hoặc kéo thả, có thể cần bổ sung hỗ trợ.
- Vào **Cài đặt chung → Trợ lý AI** hoặc chọn **Đi đến cài đặt AI** trong Soạn kịch bản. Dán khóa OpenAI và chọn **Lưu cấu hình**. Ứng dụng kiểm tra quyền đọc thông tin mô hình trước khi lưu. Khóa dùng chung cho mọi dự án, mã hóa bằng Windows DPAPI tại `.secrets/openai.dpapi`. Không chia sẻ thư mục này. Khóa đã lưu có hiệu lực ngay và được ưu tiên hơn biến Windows OPENAI_API_KEY. Xóa kết nối sẽ dùng lại biến Windows nếu có. QA_MODEL vẫn được hỗ trợ (mặc định gpt-4o-mini). Trong trình soạn, nhập yêu cầu hoặc mô tả phần giao diện thay đổi. Chỉ gửi dữ liệu được phép chia sẻ với OpenAI. Duyệt đề xuất trước khi thay bước và lưu. Có thể phát sinh phí API.

## Đọc kết quả và chạy lại

Thực thi hiển thị 5 kết quả gần nhất của môi trường đang chọn. Chọn Xem tất cả để tìm kiếm và xuất Excel tại Lịch sử & báo cáo. Mỗi trang hiển thị 20 kết quả. Ô chọn tất cả chỉ chọn các dòng trên trang hiện tại. Xóa theo bộ lọc áp dụng trên tất cả các trang khớp bộ lọc.

Mở Chi tiết để xem bước lỗi, thời gian từng bước và so sánh mong đợi với thực tế. Bấm ảnh lỗi để phóng to. Trạng thái Đạt của thao tác Bấm chỉ xác nhận thao tác thành công. Thêm bước Thấy hoặc Bằng để xác nhận kết quả nghiệp vụ. Log cũ không có thời gian từng bước.

Chạy lại dùng phiên bản hiện tại của kịch bản và cấu hình được liên kết với lần chạy trước. Kiểm tra địa chỉ và tài khoản trong hộp xác nhận. Nếu thiếu thông tin, ứng dụng đưa bạn về Thực thi để tự chọn. Phiếu lỗi mới chỉ liệt kê các bước đến bước bị lỗi.

## Xóa lịch sử thực thi

Trong Lịch sử & báo cáo, lọc theo trạng thái, ngày hoặc tuổi kết quả. Chọn Xóa từng dòng, Xóa đã chọn hoặc Xóa theo bộ lọc. Khi bỏ lọc, Xóa tất cả áp dụng cho mọi kết quả có thể xóa. Biểu tượng khóa đánh dấu kết quả có phiếu lỗi, kể cả phiếu đã đóng. Trong lúc chạy hoặc ghi, ứng dụng khóa chức năng xóa.

Xóa là vĩnh viễn và cập nhật số liệu Tổng quan. Hộp xác nhận cho phép lưu Excel của các dòng sắp xóa vào data và chọn giữ ảnh. Excel chỉ chứa tên tệp ảnh. Ảnh giữ lại sau khi xóa log và bản Excel phải được quản lý thủ công trong data. Xuất Excel lịch sử áp dụng theo dự án và môi trường, không giới hạn theo phân trang hay bộ lọc ngày.

Trong Cài đặt chung → Lưu lịch sử → Thời gian lưu, tự động dọn mặc định tắt. Nếu bật, ứng dụng kiểm tra khi khởi động và mỗi giờ khi rảnh. Mặc định lưu kết quả 90 ngày và ảnh 30 ngày. Các lần dọn có bản ghi audit riêng trong SQLite. Ứng dụng chưa xác thực danh tính người xóa.

## Lưu trữ

Ứng dụng cá nhân trên máy tin cậy. Bảo vệ thư mục data gồm cơ sở dữ liệu, ảnh và tệp nhập. Mật khẩu tài khoản được mã hóa bằng Windows DPAPI theo người dùng Windows. Nội dung bước, báo cáo và ảnh có thể chứa dữ liệu rõ. Chỉ dùng dữ liệu thử. Sao lưu thư mục khi đã tắt ứng dụng. Không chia sẻ cổng ứng dụng qua mạng.

## Cấu trúc thư mục

- `QA Studio.bat` gọi `launcher/desktop.ps1` và `launcher/launcher.py` để quản lý khởi động, shortcut và phiên trình duyệt.
- `app.py` điều phối ứng dụng. Thư mục `core/` chứa các mô-đun quản lý dự án, kiểm thử, báo cáo, sao lưu và thông báo Telegram.
- `.vscode/settings.json` ẩn các tệp kỹ thuật, môi trường Python, bản dựng và bản sao lưu trong Explorer của VS Code. Có thể chỉnh mục `files.exclude` trong cài đặt Workspace để hiện lại.
- `web/studio.css`, `web/studio.js` và `web/telegram.js` chứa giao diện chung, đồng bộ tab và cài đặt Telegram.
- `web/` chứa giao diện, trang mẫu và mã JavaScript phục vụ chọn đối tượng và ghi thao tác. Luôn giữ nguyên thư mục này khi chuyển máy.
- `tests/` chứa các bài kiểm thử của công cụ. Kịch bản của Tester nằm trong cơ sở dữ liệu tại `data/`.
- `backups/` chứa các bản sao mã nguồn cũ. Các bản này chỉ lưu một số tệp theo cấu trúc trước đây.
- `dist/` chứa bộ cài ZIP được tạo tại máy. Tệp này không có dữ liệu cá nhân, tài khoản, bài kiểm thử hay môi trường Python.

Từ thư mục gốc, chạy các lệnh sau để kiểm tra sau khi cài thư viện. Bài kiểm thử JavaScript cần Node.js. Lệnh cuối cần Chrome.

```powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_backup tests.test_history
node tests/test_history.js
.\.venv\Scripts\python.exe -B -m tests.test_flow
```
#   K i e m C o m T h o i 
 
 
