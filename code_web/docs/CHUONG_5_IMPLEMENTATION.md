# CHƯƠNG 5. HIỆN THỰC HỆ THỐNG

> Bản thảo bổ sung cho tiểu luận Clutch. Cần cập nhật ảnh chụp, môi trường thực tế và kết quả kiểm thử sau khi chạy trên máy nộp bài. Không ghi nhận chức năng chưa được kiểm chứng là đã hoàn thành.

## 5.1. Tổng quan nguyên mẫu

Nguyên mẫu Clutch hiện thực một phần thiết kế ở Chương 4–5 thành ứng dụng web chạy trên máy cá nhân. Khách xem danh mục giày và phụ kiện, tìm bằng từ khóa, giọng nói hoặc ảnh, chọn SKU theo màu và cỡ, thêm giỏ, gửi Order và tra cứu bằng mã đơn cùng số điện thoại. Staff đăng nhập để sửa mô tả, giá và số lượng; hệ thống ghi lại người thực hiện, thời điểm, giá trị trước và sau. Ngoài 18 use case, nguyên mẫu có thêm trang tư vấn chọn giày dạng chatbot và bảng so sánh giày (mục 5.7). Danh mục được lấy từ trang bán hàng công khai giaybongro.vn (tên, hãng, ảnh, giá niêm yết); số lượng tồn kho là dữ liệu minh họa, không phải tồn kho thực của cửa hàng nào.

Ứng dụng gồm giao diện HTML/CSS/JavaScript, máy chủ HTTP của Python standard library, cơ sở dữ liệu SQLite, và các mô hình AI chạy bằng PyTorch/Transformers (`requirements.txt`). Mã nguồn được tách theo ba tầng của Hình 5.1 và các nhóm lớp của Bảng 5.4:

| Tầng / nhóm lớp | Tệp | Nội dung |
|---|---|---|
| Presentation (Boundary) | `static/index.html`, `static/app.js`, `static/style.css` | Các màn hình Search, Product Detail, Cart, Checkout, Order Tracking, Account, Staff Administration; chỉ gọi máy chủ qua hàm `api()` |
| Control | `clutch/controller.py`, `clutch/controllers/` | `controller.py` đọc yêu cầu HTTP và phiên, rồi chuyển cho đúng Controller. Mỗi Controller một tệp: `SearchController` (UC-03 đến UC-05), `CartController` (UC-06, UC-07), `OrderController` (UC-08, UC-09), `StaffAdminController` (UC-10 đến UC-15, kiểm tra quyền bằng `need_staff`), `AuthController` (UC-01, UC-02), `AdvisorController` (bổ sung). Mỗi hàm xác thực, kiểm tra dữ liệu rồi gọi một thao tác Service |
| Service | `clutch/service.py` | `SearchService`, `CartService`, `OrderService`, `CatalogInventoryService`, `IndexService`, `AuthService`: luật nghiệp vụ và ranh giới giao dịch |
| Service (AI) | `clutch/text_search.py`, `clutch/label_model.py`, `clutch/image_search.py`, `clutch/speech.py` | Đọc nhãn từ câu hỏi, xếp hạng phần chữ, mã hóa ảnh, nhận dạng giọng nói |
| Service (bổ sung) | `clutch/advisor.py` | `AdvisorService`: tư vấn chọn giày và so sánh, ngoài 18 use case |
| Repository | `clutch/repository.py` | `ProductRepository`, `CartRepository`, `OrderRepository`, `InventoryRepository`, `ChangeLogRepository`, `EmbeddingRepository`, `UserRepository`: đọc/ghi 16 bảng, ánh xạ Table per subclass |
| Entity | `clutch/model.py` | `User` → `Customer`, `Staff`; `Product` → `Shoe`, `Accessory`; `SKU` với bất biến giá dương, lượng không âm |
| Data | `clutch/db.py` | Lược đồ 16 bảng của Chương 4 và giao dịch `BEGIN IMMEDIATE … COMMIT/ROLLBACK` |

`server.py` chỉ khởi tạo cơ sở dữ liệu, nạp dữ liệu mẫu và mở máy chủ HTTP. Các thành phần chạy chung một tiến trình nhưng giữ ranh giới gọi giữa các tầng, đúng như mục 5.2 cho phép.

## 5.2. Môi trường và dữ liệu demo

Cần Python 3.9 trở lên và các thư viện trong `requirements.txt` (`pip install -r requirements.txt`). Chạy `python3 server.py` trong thư mục `code_web` và mở `http://127.0.0.1:8000`. Lần chạy đầu tạo `clutch.sqlite3` với 16 bảng và nạp danh mục đã crawl ở `data/giaybongro.json` qua `clutch/catalog_import.py`: 30 mẫu giày và 14 phụ kiện, 720 SKU, 108 ảnh, cùng hai tài khoản demo `staff`/`clutch123` và `demo`/`demo123`. Biến `CLUTCH_SEED=sample` nạp bộ mẫu nhỏ gồm 10 giày và 5 phụ kiện (89 SKU), dùng cho kiểm thử. Phông chữ tải từ Internet. Mô hình AI tải từ Hugging Face ở lần dùng đầu (khoảng 2,8 GB) rồi chạy trên máy. Riêng trang tư vấn gọi LLM qua Internet (mục 5.7).

Khác biệt với thiết kế: Chương 4 chọn MySQL 8, nguyên mẫu dùng SQLite để chạy không cần cài đặt. Cấu trúc 16 bảng, khóa chính, khóa ngoại và cách ánh xạ kế thừa giữ nguyên; riêng cơ chế khóa khác, vì `BEGIN IMMEDIATE` khóa cả cơ sở dữ liệu thay vì khóa từng dòng như `SELECT … FOR UPDATE`.

**Hình 5.1 (cần bổ sung):** Trang chủ Clutch khi ứng dụng đang chạy.  
**Hình 5.2 (cần bổ sung):** Danh mục và bộ lọc.

## 5.3. Kế thừa và ánh xạ dữ liệu

Hai cây kế thừa của Hình 2.8 được hiện thực ở cả lớp và bảng. Trong `model.py`, `Product` là lớp trừu tượng; `Shoe` và `Accessory` ghi đè `get_specification()` để trả thông số riêng (cổ giày, đệm, loại sân hoặc loại phụ kiện, chất liệu, tương thích). Trong `db.py`, bảng `shoe` và `accessory` dùng `product_id` vừa làm khóa chính vừa làm khóa ngoại tới `product`; `customer` và `staff` làm tương tự với `users`. `ProductRepository` đọc `product` kèm `LEFT JOIN shoe` và `LEFT JOIN accessory` (Listing 4.4) và tạo đối tượng `Shoe` hoặc `Accessory` tùy bảng con có dòng. Giỏ, Order và tồn kho chỉ làm việc với SKU, nên giày và phụ kiện đi chung một luồng (BR-09).

## 5.4. Tìm kiếm và chọn sản phẩm

**Tìm chữ (UC-05.1).** Câu hỏi được đọc thành nhãn: loại (giày/phụ kiện), mẫu, hãng, màu, cỡ, giá, cổ giày, loại sân. Bộ đọc nhãn là bge-m3 fine-tune theo kiểu gán nhãn BIO, kết hợp chuẩn hóa trigram về giá trị có trong danh mục (`CLUTCH_TAGGER`). Khi không có trọng số mô hình, hệ thống tự quay về bộ phân tích theo luật. Mỗi cặp sản phẩm–màu được chấm theo luật khớp nhãn: câu có 1–2 nhãn thì phải khớp tất cả; câu từ 3 nhãn trở lên được thiếu một nhãn, nhưng không được thiếu mẫu hoặc giá. Kết quả xếp theo trọng số nhãn (mẫu > giá > hãng > màu = cỡ = cổ giày). Phần chữ không phải nhãn (ví dụ "êm", "nhẹ") được xếp hạng bằng multilingual-e5-base kết hợp TF-IDF. Bộ lọc loại, cỡ, giá và còn hàng là bộ lọc cứng, đọc từ `product` và `sku` hiện hành. Kết quả trả kèm trạng thái `OK`, `EMPTY`, `LOW_RELEVANCE`, `INVALID_INPUT` hoặc `NEEDS_TEXT` theo Bảng 5.6.

**Giọng nói (UC-05.2).** Trình duyệt ghi âm tối đa 10 giây thành WAV 16 kHz và gửi lên máy chủ. Máy chủ nhận dạng bằng whisper-small kèm gợi ý từ vựng của danh mục (`CLUTCH_ASR_MODEL`). Văn bản được hiển thị để khách sửa và xác nhận trước khi tìm. Bản ghi im lặng hoặc tệp không phải WAV bị từ chối, và khách được mời nhập chữ.

**Tìm ảnh (UC-05.3).** Trình duyệt kiểm tra loại và dung lượng tệp rồi gửi ảnh lên máy chủ. Máy chủ kiểm tra lại giới hạn byte và điểm ảnh, rồi mã hóa bằng DINOv2-small có đầu chiếu fine-tune, ghép với histogram màu (`dino-ft+hist`, cấu hình `CLUTCH_IMAGE_MODEL`). Staff dựng chỉ mục bằng nút *Rebuild image index*; vector lưu ở bảng `image_embedding` theo `model_version`, và ảnh truy vấn phải được mã hóa bằng cùng phiên bản đó. Máy chủ so sánh cosine với chỉ mục, đọc lại `product` và `sku` trước khi trả kết quả, và gắn `LOW_RELEVANCE` khi điểm dưới ngưỡng. Kết quả đo của ba cách tìm nằm trong `docs/BAO_CAO_MODEL_TIM_KIEM.md`.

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

## 5.7. Tư vấn chọn giày và so sánh (bổ sung, ngoài 18 use case)

Trang `#/compare` (menu *ADVISOR & COMPARE*) gồm một khung chat tư vấn và một bảng so sánh. Đây là chức năng bổ sung, không thuộc Bảng 1.8. Chức năng này không thêm bảng: thông số lấy từ trang sản phẩm được lưu ở tệp `data/shoe_specs.json`, nên ERD vẫn giữ 16 bảng.

**Luồng tư vấn** (`AdvisorService.advise`, `POST /api/advise`):

1. Khách mô tả cách chơi, ví dụ "tôi đánh C, khá cao, chân size 42". Hai câu trước trong cùng cuộc chat được đọc kèm, nên câu hỏi tiếp "dưới 1 triệu thôi" vẫn giữ vị trí và cỡ.
2. Câu được đưa qua cùng bộ đọc nhãn với ô tìm kiếm (`search_text`, chỉ lấy giày). Các giày qua được luật khớp nhãn ở mục 5.4 là ứng viên.
3. Các cụm từ về lối chơi được so với thuộc tính của `shoe` và ghi chú review để xếp hạng lại. Ví dụ: "ngoài trời" ưu tiên `court_type` BOTH/OUTDOOR; "trung phong", "cổ cao" ưu tiên cổ HIGH/MID; "hậu vệ", "đột phá" ưu tiên cổ LOW; "đệm êm" xếp theo loại đệm; "tầm 2 triệu" trừ điểm theo khoảng cách giá. Khi không giày nào khớp đủ nhãn, hệ thống nới điều kiện, cộng điểm cho nhãn mà mỗi giày còn giữ, và ghi rõ giày đó thiếu điều kiện nào.
4. Lấy 6 ứng viên đầu. Câu của khách và dữ kiện của 6 ứng viên (hãng, cổ, đệm, loại sân, giá, cỡ còn hàng, ghi chú review nếu có) được gửi tới LLM `qwen/qwen4-35b-a3b` qua NVIDIA NIM. Prompt yêu cầu chỉ dùng dữ kiện được cung cấp và trả một đối tượng JSON gồm lời tóm tắt và 1–3 lựa chọn kèm lý do.
5. Máy chủ kiểm tra từng `id` trả về phải thuộc danh sách ứng viên, bỏ id lạ hoặc trùng. Khi không có khóa API, khi NIM lỗi hoặc trả sai định dạng, hệ thống chuyển sang thử mô hình dự phòng `z-ai/glm-5.3-flash`, rồi tới gợi ý theo luật từ chính thứ hạng ở bước 3. Nhờ vậy trang luôn có câu trả lời, và LLM không thể gợi ý sản phẩm ngoài danh mục.

Qwen4 được chọn thay GLM vì nhanh hơn: trên tập test_novel, Qwen4 có p50 khoảng 0,8 s, GLM khoảng 4,6 s (Bảng 3 trong `BAO_CAO_MODEL_TIM_KIEM.md`). Một câu tư vấn mất khoảng 2 s. Khóa API đặt trong `.env.local`; tệp này không đưa vào kho mã.

**Bảng so sánh** (`GET /api/compare?ids=…`, tối đa 4 sản phẩm): khách chọn 2, 3 hoặc 4 cột, mỗi cột có ô chọn giày riêng để đổi ngay tại chỗ. Giày cũng được thêm bằng nút *+ COMPARE* trên thẻ sản phẩm, trang chi tiết, hoặc nút *COMPARE THESE* trong câu trả lời của chatbot. Các dòng gồm giá, hãng, cổ, đệm, loại sân, dòng chữ ký, cỡ còn hàng, màu, và các ghi chú review (độ bám, đệm, thân giày, form/cỡ, hỗ trợ, chơi ngoài trời). Dòng có giá trị khác nhau giữa các giày được tô màu, và có tùy chọn chỉ xem các dòng khác nhau.

**Thu thập thông số.** `tools/crawl_details.py` tải trang chi tiết của 44 sản phẩm, cách nhau 30 giây theo `Crawl-delay` trong robots.txt, và có cache. `tools/build_specs.py` xếp các đoạn review vào sáu trường bằng từ khóa trên tiêu đề, và giữ một hai câu ngắn kèm liên kết nguồn. Chỉ 2/44 trang có bài review riêng (Dame 6, N3XT); các trang khác chỉ có đoạn giới thiệu chung. Vì vậy so sánh chủ yếu dựa vào thuộc tính trong bảng `shoe`, và các trường không có dữ liệu hiển thị "—".

**Hình 5.8 (cần bổ sung):** Khung chat tư vấn và bảng so sánh.

## 5.8. Kiểm chứng

Tệp `tests/check_http.py` chạy máy chủ trên một cơ sở dữ liệu tạm (không đụng `clutch.sqlite3`) và gọi các API qua HTTP. Kiểm thử dùng bộ mẫu nhỏ (`CLUTCH_SEED=sample`), bộ phân tích theo luật và bộ mã hóa ảnh histogram, để chạy nhanh và cho kết quả cố định. Lần chạy ngày 16/12/2026 trên máy phát triển đạt 48/48 kiểm tra, gồm:

- 16 bảng của Chương 4 tồn tại; mỗi sản phẩm có đúng một dòng ở bảng con; danh mục có 10 giày và 5 phụ kiện; `get_specification()` khác nhau theo lớp con.
- Tìm chữ không phân biệt dấu; lọc loại là bộ lọc cứng; không khớp trả `EMPTY`; bản ghi im lặng và tệp không phải WAV bị từ chối; tìm ảnh khi chưa có chỉ mục trả `NEEDS_TEXT`; tệp không phải ảnh bị từ chối trước khi chạy mô hình; sau khi dựng chỉ mục, tìm ảnh trả đúng sản phẩm gần nhất; dựng lại thì chỉ mục cũ được lưu, và Staff khôi phục được chỉ mục trước (AIR-06). Lọc hãng là bộ lọc cứng, kể cả khi tìm theo nhãn. Mỗi lượt tìm ghi một dòng log kỹ thuật không chứa câu hỏi (FAI-08).
- Cùng SKU gộp một dòng giỏ; giày và phụ kiện chung giỏ; giỏ không giữ hàng và không vượt tồn.
- Tổng sai bị từ chối; đơn được ghi; gửi lại cùng `request_id` trả đơn cũ; tồn giảm đúng một lần; có `inventory_movement`; dòng đã đặt rời khỏi giỏ.
- Tra cứu bằng `POST` (mã và số điện thoại nằm trong thân yêu cầu, không ở URL); sai số điện thoại không lộ thông tin; quá 5 lần tra sai trong 10 phút bị từ chối (429).
- Khách không dùng được API Staff và không đăng nhập được cổng Staff; giá không dương bị từ chối; version cũ bị phát hiện; đơn cũ giữ giá đã khóa sau khi đổi giá; số lượng không xuống dưới 0; lịch sử có giá, mô tả và biến động kho.
- Bốn yêu cầu đặt cạnh tranh khi còn một đôi: một yêu cầu thành công, ba bị từ chối, tồn còn lại bằng 0.
- Mô hình ảnh chạy quá giới hạn thời gian thì trả ngay `TEMPORARY_ERROR` thay vì treo (NAI-02); quá 10 lượt gọi tư vấn mỗi phút từ cùng một máy bị từ chối (429).
- Tư vấn (LLM tắt bằng `CLUTCH_LLM=0`) chỉ gợi ý giày nằm trong danh sách ứng viên; so sánh trả đúng các giày đã chọn và từ chối quá 4 sản phẩm.

Đây là kiểm thử giới hạn trên một máy, không thay thế kiểm thử đầy đủ trên môi trường nộp bài. Chất lượng của bộ đọc nhãn, tìm ảnh và giọng nói được đo riêng trên dữ liệu sinh tự động và ghi trong `docs/BAO_CAO_MODEL_TIM_KIEM.md`. Chất lượng lời tư vấn của LLM chưa được đo bằng bộ test, mới chỉ thử bằng tay.

## 5.9. Đối chiếu và giới hạn

Nguyên mẫu hiện thực đủ 18 use case của Bảng 1.8 ở mức chức năng, với ba tầng và năm nhóm lớp của Chương 5. Các giới hạn còn lại:

- Mô hình AI được đánh giá trên câu hỏi, ảnh và giọng đọc sinh tự động, chưa phải dữ liệu của khách thật. Chưa quản lý vòng đời dữ liệu ảnh.
- Trang tư vấn phụ thuộc dịch vụ LLM bên ngoài (NVIDIA NIM). Khi dịch vụ lỗi, câu trả lời theo luật kém tự nhiên hơn. Ghi chú review chỉ có cho 2/30 mẫu giày.
- SQLite thay cho MySQL 8; khóa ở mức cơ sở dữ liệu thay vì mức dòng.
- Đơn chỉ có trạng thái `RECORDED`. Xác nhận, hủy đơn, thanh toán và theo dõi vận chuyển nằm ngoài phạm vi (mục 1.6, 2.2, BR-07) và cần use case riêng.
- Một số màu chưa có ảnh riêng; giao diện ghi chú rõ ảnh đang hiển thị màu khác.
- Hệ thống chạy cục bộ, phiên đăng nhập lưu trong bộ nhớ và dùng tài khoản Staff demo, chưa đủ điều kiện triển khai thực tế. Không coi tài khoản demo, URL cục bộ hoặc dữ liệu mẫu là bằng chứng về một cửa hàng vận hành.

## 5.10. Kết luận chương

Nguyên mẫu cho thấy thiết kế Clutch chuyển được thành mã nguồn có cấu trúc ba tầng: kế thừa `Product`/`User` ánh xạ đúng Table per subclass, lựa chọn theo SKU, kiểm tra giá và lượng khi đặt, ghi Order nguyên tử, lưu snapshot đơn và ghi vết thay đổi của Staff. Các chức năng AI đã chạy được với mô hình fine-tune và có số đo trên dữ liệu sinh tự động. Cần kiểm chứng thêm với truy vấn thật trước khi kết luận hệ thống đáp ứng mục tiêu chất lượng của Chương 3. Trang tư vấn và so sánh là phần mở rộng, cho thấy kết quả đọc nhãn của ô tìm kiếm có thể dùng lại để LLM tư vấn mà không gợi ý ngoài danh mục.
