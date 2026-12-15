# CHƯƠNG 5. HIỆN THỰC HỆ THỐNG

> Bản thảo bổ sung cho tiểu luận Clutch. Cần cập nhật ảnh chụp, môi trường thực tế và kết quả kiểm thử sau khi chạy trên máy nộp bài. Không ghi nhận chức năng chưa được kiểm chứng là đã hoàn thành.

## 5.1. Tổng quan nguyên mẫu

Nguyên mẫu Clutch hiện thực một phần thiết kế ở Chương 4–5 thành ứng dụng web chạy trên máy cá nhân. Khách xem danh mục giày và phụ kiện, tìm bằng từ khóa, giọng nói hoặc ảnh, chọn SKU theo màu và cỡ, thêm giỏ, gửi Order và tra cứu bằng mã đơn cùng số điện thoại. Staff đăng nhập để sửa mô tả, giá và số lượng; hệ thống ghi lại người thực hiện, thời điểm, giá trị trước và sau. Sản phẩm, giá và số lượng ban đầu là dữ liệu minh họa, không phải dữ liệu khảo sát của cửa hàng thực tế.

Ứng dụng gồm giao diện HTML/CSS/JavaScript, máy chủ Python standard library và cơ sở dữ liệu SQLite. Mã nguồn được tách theo ba tầng của Hình 5.1 và các nhóm lớp của Bảng 5.4:

| Tầng / nhóm lớp | Tệp | Nội dung |
|---|---|---|
| Presentation (Boundary) | `static/index.html`, `static/app.js`, `static/style.css` | Các màn hình Search, Product Detail, Cart, Checkout, Order Tracking, Account, Staff Administration; chỉ gọi máy chủ qua hàm `api()` |
| Control | `clutch/controller.py` | Định tuyến HTTP, xác thực phiên, kiểm tra quyền Staff (`need_staff`) rồi gọi Service |
| Service | `clutch/service.py` | `SearchService`, `CartService`, `OrderService`, `CatalogInventoryService`, `IndexService`, `AuthService`: luật nghiệp vụ và ranh giới giao dịch |
| Repository | `clutch/repository.py` | `ProductRepository`, `CartRepository`, `OrderRepository`, `InventoryRepository`, `ChangeLogRepository`, `EmbeddingRepository`, `UserRepository`: đọc/ghi 16 bảng, ánh xạ Table per subclass |
| Entity | `clutch/model.py` | `User` → `Customer`, `Staff`; `Product` → `Shoe`, `Accessory`; `SKU` với bất biến giá dương, lượng không âm |
| Data | `clutch/db.py` | Lược đồ 16 bảng của Chương 4 và giao dịch `BEGIN IMMEDIATE … COMMIT/ROLLBACK` |

`server.py` chỉ khởi tạo cơ sở dữ liệu, nạp dữ liệu mẫu và mở máy chủ HTTP. Các thành phần chạy chung một tiến trình nhưng giữ ranh giới gọi giữa các tầng, đúng như mục 5.2 cho phép.

## 5.2. Môi trường và dữ liệu demo

Cần Python 3.9 trở lên. Chạy `python3 server.py` trong thư mục `code_web` và mở `http://127.0.0.1:8000`. Lần chạy đầu tạo `clutch.sqlite3` với 16 bảng và nạp dữ liệu mẫu từ `clutch/seed.py`: 10 mẫu giày (cỡ 39–44) và 5 phụ kiện (tất, lót giày, dây giày, ống tay, túi giày), tổng 89 SKU, cùng hai tài khoản demo `staff`/`clutch123` và `demo`/`demo123`. Phông chữ tải từ Internet; ảnh sản phẩm và dữ liệu nghiệp vụ nằm trên máy chạy ứng dụng.

Khác biệt với thiết kế: Chương 4 chọn MySQL 8, nguyên mẫu dùng SQLite để chạy không cần cài đặt. Cấu trúc 16 bảng, khóa chính, khóa ngoại và cách ánh xạ kế thừa giữ nguyên; riêng cơ chế khóa khác, vì `BEGIN IMMEDIATE` khóa cả cơ sở dữ liệu thay vì khóa từng dòng như `SELECT … FOR UPDATE`.

**Hình 5.1 (cần bổ sung):** Trang chủ Clutch khi ứng dụng đang chạy.  
**Hình 5.2 (cần bổ sung):** Danh mục và bộ lọc.

## 5.3. Kế thừa và ánh xạ dữ liệu

Hai cây kế thừa của Hình 2.8 được hiện thực ở cả lớp và bảng. Trong `model.py`, `Product` là lớp trừu tượng; `Shoe` và `Accessory` ghi đè `get_specification()` để trả thông số riêng (cổ giày, đệm, loại sân hoặc loại phụ kiện, chất liệu, tương thích). Trong `db.py`, bảng `shoe` và `accessory` dùng `product_id` vừa làm khóa chính vừa làm khóa ngoại tới `product`; `customer` và `staff` làm tương tự với `users`. `ProductRepository` đọc `product` kèm `LEFT JOIN shoe` và `LEFT JOIN accessory` (Listing 4.4) và tạo đối tượng `Shoe` hoặc `Accessory` tùy bảng con có dòng. Giỏ, Order và tồn kho chỉ làm việc với SKU, nên giày và phụ kiện đi chung một luồng (BR-09).

## 5.4. Tìm kiếm và chọn sản phẩm

Tìm chữ so khớp tên, thương hiệu, mô tả, màu và thông số, không phân biệt dấu. Bộ lọc loại, cỡ, giá và còn hàng là bộ lọc cứng, đọc từ `product` và `sku` hiện hành. Kết quả trả kèm trạng thái `OK`, `EMPTY`, `LOW_RELEVANCE`, `INVALID_INPUT` hoặc `NEEDS_TEXT` theo Bảng 5.6.

Giọng nói dùng Web Speech API nếu trình duyệt hỗ trợ và người dùng cấp quyền. Văn bản nhận dạng được hiển thị để người dùng sửa và xác nhận trước khi tìm; khi không dùng được giọng nói, người dùng nhập chữ.

Tìm ảnh dùng một bộ mã hóa cơ sở (baseline) thay cho encoder học sâu của Chương 3: trình duyệt kiểm tra loại và dung lượng tệp, rồi tính histogram màu 4×4×4 (64 chiều, chuẩn hóa L2, phiên bản `color-hist-4x4x4-v1`). Ảnh không gửi lên máy chủ; máy chủ chỉ nhận vector. Staff dựng chỉ mục bằng nút *Rebuild image index*, vector được lưu vào bảng `image_embedding` theo `model_version`. Máy chủ từ chối vector khác phiên bản, so sánh cosine với chỉ mục, đọc lại `product` và `sku` trước khi trả kết quả, và gắn nhãn `LOW_RELEVANCE` khi điểm dưới ngưỡng. Bộ mã hóa này chỉ so màu, không nhận ra kiểu dáng, nên chưa đại diện cho chất lượng tìm ảnh mà Chương 3 đặt ra.

**Hình 5.3 (cần bổ sung):** Tìm kiếm và chi tiết chọn cỡ.  
**Hình 5.4 (cần bổ sung nếu trình duyệt hỗ trợ):** Transcript chờ xác nhận.

## 5.5. Giỏ và ghi nhận Order

Giỏ lưu trên máy chủ trong bảng `cart` và `cart_item`: khách vãng lai theo phiên (`session_ref`), khách đăng nhập theo tài khoản. Cùng SKU được gộp một dòng; giỏ không giữ hàng. Trước khi gửi, khách xem tổng và nhập tên, số điện thoại, địa chỉ nhận.

`OrderService.place_order` theo Bảng 5.5: kiểm tra `request_id` và thông tin giao hàng; tìm đơn cũ theo `request_id`; đọc lại giá, trạng thái bán và số lượng của các SKU; nếu thiếu hàng hoặc tổng khác tổng khách đã xác nhận thì từ chối. Trong một giao dịch, hệ thống lưu `orders`, `order_item` (tên, màu, cỡ, giá tại thời điểm đặt), `delivery_info`, giảm `sku.available_quantity` và ghi `inventory_movement`; sau khi commit mới xóa các dòng giỏ. Gửi lại cùng `request_id` nhận lại mã đơn đã tạo, không giảm tồn lần nữa. Đơn được ghi ở trạng thái `RECORDED`; trạng thái này không phải thanh toán hay vận chuyển (BR-07).

**Hình 5.5 (cần bổ sung):** Giỏ, xác nhận đặt và mã đơn.  
**Hình 5.6 (cần bổ sung):** Tra cứu đơn bằng mã và số điện thoại.

## 5.6. Tài khoản và chức năng Staff

Khách có thể tạo tài khoản, đăng nhập hoặc đặt hàng không đăng nhập; khách đăng nhập xem được các đơn của mình ở trang Account. Mật khẩu được băm PBKDF2 với salt; phiên demo lưu trong bộ nhớ máy chủ.

Staff đăng nhập bằng tài khoản mẫu (UC-10), xem danh sách sản phẩm và SKU (UC-11, UC-12), sửa mô tả (UC-13), số lượng kèm lý do (UC-14) và giá (UC-15). Mọi API Staff kiểm tra quyền trước khi đọc hoặc ghi. Mỗi thay đổi chạy trong một giao dịch: đổi mô tả hoặc giá ghi `product_change_log` (đổi mô tả để trống `sku_id`), đổi số lượng ghi `inventory_movement` nguồn `STAFF`. Cột `version` trên `sku` phát hiện hai thay đổi cạnh tranh. Việc sửa giá không thay đổi giá đã lưu trong `order_item`.

**Hình 5.7 (cần bổ sung):** Màn hình cập nhật SKU và lịch sử.

## 5.7. Kiểm chứng

Tệp `tests/check_http.py` chạy máy chủ trên một cơ sở dữ liệu tạm (không đụng `clutch.sqlite3`) và gọi các API qua HTTP. Lần chạy ngày 15/12/2026 trên máy phát triển đạt 36/36 kiểm tra, gồm:

- 16 bảng của Chương 4 tồn tại; mỗi sản phẩm có đúng một dòng ở bảng con; danh mục có 10 giày và 5 phụ kiện; `get_specification()` khác nhau theo lớp con.
- Tìm chữ không phân biệt dấu; lọc loại là bộ lọc cứng; không khớp trả `EMPTY`; tìm ảnh khi chưa có chỉ mục trả `NEEDS_TEXT`; vector khác phiên bản bị từ chối; sau khi dựng chỉ mục, tìm ảnh trả đúng sản phẩm gần nhất.
- Cùng SKU gộp một dòng giỏ; giày và phụ kiện chung giỏ; giỏ không giữ hàng và không vượt tồn.
- Tổng sai bị từ chối; đơn được ghi; gửi lại cùng `request_id` trả đơn cũ; tồn giảm đúng một lần; có `inventory_movement`; dòng đã đặt rời khỏi giỏ.
- Tra cứu đúng mã và số điện thoại; sai số điện thoại không lộ thông tin.
- Khách không dùng được API Staff và không đăng nhập được cổng Staff; giá không dương bị từ chối; version cũ bị phát hiện; đơn cũ giữ giá đã khóa sau khi đổi giá; số lượng không xuống dưới 0; lịch sử có giá, mô tả và biến động kho.
- Bốn yêu cầu đặt cạnh tranh khi còn một đôi: một yêu cầu thành công, ba bị từ chối, tồn còn lại bằng 0.

Đây là kiểm thử giới hạn trên một máy, không thay thế kiểm thử đầy đủ trên môi trường nộp bài. Chưa có cơ sở để ghi số liệu p95, Hit@5, MRR, WER hay tỷ lệ thành công của AI; chỉ điền các kết quả đó sau khi đo với dữ liệu, môi trường và mẫu được ghi rõ.

## 5.8. Đối chiếu và giới hạn

Nguyên mẫu hiện thực đủ 18 use case của Bảng 1.8 ở mức chức năng, với ba tầng và năm nhóm lớp của Chương 5. Các giới hạn còn lại:

- Tìm ảnh dùng histogram màu thay cho encoder học sâu; nhận dạng giọng nói phụ thuộc dịch vụ của trình duyệt. Chưa đánh giá chất lượng AI và chưa quản lý vòng đời dữ liệu ảnh.
- SQLite thay cho MySQL 8; khóa ở mức cơ sở dữ liệu thay vì mức dòng.
- Đơn chỉ có trạng thái `RECORDED`. Xác nhận, hủy đơn, thanh toán và theo dõi vận chuyển nằm ngoài phạm vi (mục 1.6, 2.2, BR-07) và cần use case riêng.
- Dữ liệu mẫu có SKU màu chưa có ảnh riêng (ví dụ CLUTCH AERO 01 màu Black); giao diện ghi chú rõ ảnh đang hiển thị màu khác.
- Hệ thống chạy cục bộ, phiên đăng nhập lưu trong bộ nhớ và dùng tài khoản Staff demo, chưa đủ điều kiện triển khai thực tế. Không coi tài khoản demo, URL cục bộ hoặc dữ liệu mẫu là bằng chứng về một cửa hàng vận hành.

## 5.9. Kết luận chương

Nguyên mẫu cho thấy thiết kế Clutch chuyển được thành mã nguồn có cấu trúc ba tầng: kế thừa `Product`/`User` ánh xạ đúng Table per subclass, lựa chọn theo SKU, kiểm tra giá và lượng khi đặt, ghi Order nguyên tử, lưu snapshot đơn và ghi vết thay đổi của Staff. Các chức năng AI mới ở mức cơ sở; mục tiêu chất lượng của Chương 3 cần được phát triển, đo và kiểm chứng trước khi có thể kết luận hệ thống đáp ứng thiết kế.
