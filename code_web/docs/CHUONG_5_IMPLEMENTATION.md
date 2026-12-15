# CHƯƠNG 5. HIỆN THỰC HỆ THỐNG

> Bản thảo bổ sung cho tiểu luận Clutch. Cần cập nhật ảnh chụp, môi trường thực tế và kết quả kiểm thử sau khi chạy trên máy nộp bài. Không ghi nhận chức năng chưa được kiểm chứng là đã hoàn thành.

## 5.1. Tổng quan nguyên mẫu

Nguyên mẫu Clutch hiện thực một phần thiết kế ở Chương 4 thành ứng dụng web chạy trên máy cá nhân. Người dùng xem danh mục, tìm bằng từ khóa, chọn SKU theo cỡ, thêm giỏ, gửi Order và tra cứu bằng mã đơn cùng số điện thoại. Staff đăng nhập để sửa mô tả, giá và số lượng; hệ thống ghi lại người thực hiện, thời điểm, giá trị trước và sau cùng lý do. Sản phẩm, giá và số lượng ban đầu là dữ liệu minh họa, không phải dữ liệu khảo sát của cửa hàng thực tế.

Ứng dụng gồm giao diện HTML/CSS/JavaScript, máy chủ Python standard library và cơ sở dữ liệu SQLite. `server.py` tiếp nhận HTTP, xử lý nghiệp vụ và đọc/ghi SQLite; các tệp trong `static/` hiển thị và tương tác với người dùng. Cấu trúc này thể hiện ba nhóm trách nhiệm giao diện, xử lý và lưu trữ, nhưng chưa tách chúng thành các package Controller/Service/Repository riêng như mô hình Chương 4.

## 5.2. Môi trường và dữ liệu demo

Cần Python 3.9 trở lên. Chạy `python3 server.py` trong thư mục `code_web` và mở `http://127.0.0.1:8000`. Lần chạy đầu tạo SQLite và sáu mẫu giày minh họa, mỗi mẫu có các cỡ 39–44. Ảnh và phông chữ tải từ Internet; dữ liệu nghiệp vụ được lưu trên máy chạy ứng dụng. Tài khoản Staff demo và hướng dẫn thao tác nằm trong README.

**Hình 5.1 (cần bổ sung):** Trang chủ Clutch khi ứng dụng đang chạy.  
**Hình 5.2 (cần bổ sung):** Danh mục và bộ lọc.

## 5.3. Tìm kiếm và chọn sản phẩm

Tìm chữ so khớp đơn giản với tên, thương hiệu, mô tả và màu. Bộ lọc cỡ và giá chỉ hiển thị sản phẩm có SKU phù hợp còn lượng bán. Chi tiết hiển thị mô tả, màu, giá và các cỡ; khách chọn cỡ, số lượng để thêm vào giỏ.

Giọng nói sử dụng Web Speech API nếu trình duyệt hỗ trợ và người dùng cấp quyền. Văn bản nhận dạng được hiển thị để người dùng kiểm tra, sửa và xác nhận trước khi tìm. Khi không sử dụng được giọng nói, người dùng nhập chữ. Tìm ảnh chưa được tích hợp: nút ảnh thông báo giới hạn và gợi ý tìm chữ, không trả kết quả giả. Do đó các đề xuất về encoder, index và đánh giá trong Chương 3–4 chưa được xác nhận bằng thực nghiệm.

**Hình 5.3 (cần bổ sung):** Tìm kiếm và chi tiết chọn cỡ.  
**Hình 5.4 (cần bổ sung nếu trình duyệt hỗ trợ):** Transcript chờ xác nhận.

## 5.4. Giỏ và ghi nhận Order

Giỏ lưu tại trình duyệt, gộp các dòng cùng SKU và không giữ hàng. Trước khi gửi, khách xem tổng và nhập tên, số điện thoại, địa chỉ nhận. Máy chủ lấy lại giá và số lượng từ SQLite, đối chiếu với tổng được xác nhận; nếu giá đổi hoặc thiếu hàng, đơn bị từ chối để khách kiểm tra lại.

Trong một giao dịch ghi SQLite, hệ thống lưu Order và OrderItem, giảm tồn và ghi biến động. `request_id` duy nhất giúp lần gửi lại cùng yêu cầu nhận lại mã đơn đã tạo, thay vì tiếp tục giảm tồn. OrderItem lưu tên, cỡ và giá tại thời điểm đặt. Sau khi nhận kết quả thành công, trình duyệt xóa giỏ. Đơn được ghi ở trạng thái “Đã ghi nhận”; báo cáo không suy ra đã thanh toán hoặc đã giao.

**Hình 5.5 (cần bổ sung):** Giỏ, xác nhận đặt và mã đơn.  
**Hình 5.6 (cần bổ sung):** Tra cứu đơn bằng mã và số điện thoại.

## 5.5. Tài khoản và chức năng Staff

Khách có thể tạo tài khoản, đăng nhập hoặc đặt hàng không đăng nhập. Mật khẩu được băm PBKDF2 với salt; phiên demo lưu trong bộ nhớ máy chủ. Staff đăng nhập bằng tài khoản mẫu để chọn SKU, cập nhật mô tả sản phẩm, giá và lượng, kèm lý do. Lịch sử ghi tài khoản, thời điểm và nội dung thay đổi. Việc sửa giá không thay đổi giá đã lưu trong OrderItem.

**Hình 5.7 (cần bổ sung):** Màn hình cập nhật SKU và lịch sử.

## 5.6. Kiểm chứng

Các tình huống cần chạy và ghi kết quả thực tế trên máy nộp: (1) tìm tên, lọc cỡ và giá; (2) thêm cùng SKU hai lần và kiểm tra giỏ gộp; (3) đặt hợp lệ, kiểm tra mã và tra cứu đúng/sai số điện thoại; (4) gửi lại cùng request ID, xác nhận không tạo đơn thứ hai; (5) đặt quá lượng tồn, xác nhận không tạo đơn và không giảm tồn; (6) Staff thay đổi giá và xác nhận đơn cũ giữ nguyên giá; (7) người chưa đăng nhập bị từ chối cập nhật Staff; (8) kiểm tra đường nhập chữ khi tìm ảnh/giọng nói không dùng được; (9) thử nhiều yêu cầu cạnh tranh cùng SKU. Với mỗi tình huống ghi đầu vào, bước thực hiện, kết quả kỳ vọng, kết quả thực tế và ảnh hoặc log.

Đã chạy kiểm thử HTTP trên cơ sở dữ liệu tạm trong môi trường phát triển: danh mục, gửi lại cùng request ID, từ chối sai số điện thoại, giá sai, vượt tồn, kiểm tra quyền Staff, lịch sử, snapshot giá và bốn yêu cầu cạnh tranh khi còn một đôi. Kết quả: một yêu cầu cạnh tranh thành công, ba yêu cầu bị từ chối, số lượng còn lại bằng 0. Đây là kiểm thử giới hạn, không thay thế kiểm thử đầy đủ trên môi trường nộp bài.

Chưa có cơ sở để ghi số liệu p95, Hit@5, MRR, WER hay tỷ lệ thành công của AI. Chỉ điền các kết quả sau khi thực hiện với dữ liệu, môi trường và mẫu đo được ghi rõ.

## 5.7. Đối chiếu và giới hạn

Nguyên mẫu có tìm chữ, giỏ, ghi Order, tra cứu, đăng nhập và sửa dữ liệu Staff. Nhận dạng giọng nói phụ thuộc dịch vụ trình duyệt; tìm ảnh chỉ có thông báo chuyển sang chữ. Chưa hiện thực embedding/index, đánh giá AI, quản lý vòng đời dữ liệu ảnh, kiểm tra đồng thời đầy đủ trên nhiều môi trường, cập nhật trạng thái giao vận hay thanh toán. Hệ thống chạy cục bộ và dùng tài khoản Staff demo, chưa đủ điều kiện để triển khai thực tế. Không coi tài khoản demo, URL cục bộ hoặc dữ liệu mẫu là bằng chứng về một cửa hàng vận hành.

## 5.8. Kết luận chương

Nguyên mẫu minh họa cách chuyển một phần các yêu cầu Clutch thành giao diện và xử lý dữ liệu: lựa chọn theo SKU, kiểm tra giá và lượng khi đặt, lưu snapshot đơn và ghi vết cập nhật. Các chức năng AI và mục tiêu chất lượng còn lại cần được phát triển, đo và kiểm chứng trước khi có thể kết luận đáp ứng thiết kế.
