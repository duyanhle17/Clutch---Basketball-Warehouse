# Gợi ý vẽ thêm trong Visual Paradigm

Chương 4 hiện đã có kiến trúc, sơ đồ lớp thiết kế và sequence tìm giọng nói, ảnh và Order. Khi cần bổ sung như bản tham khảo, ưu tiên ERD vật lý theo mã thực tế. Không khẳng định sơ đồ do VP tạo nếu chưa vẽ và xuất hình.

## 1. ERD vật lý của nguyên mẫu

Trong VP tạo **Entity Relationship Diagram**, thêm các entity và quan hệ sau (tên trường giữ theo `server.py`):

- `products`: `id` PK, `name`, `brand`, `description`, `color`, `image`.
- `variants`: `id` PK, `product_id` FK → products.id, `size`, `price`, `stock`. Quan hệ products 1–N variants.
- `users`: `id` PK, `email` unique, `password`, `role`.
- `orders`: `id` PK, `request_id` unique, `user_id` (có thể rỗng), `name`, `phone`, `address`, `total`, `status`, `created`.
- `order_items`: `order_id`, `variant_id`, `title`, `size`, `price`, `quantity`; một orders có nhiều order_items. Trong bản demo các trường `order_id`, `variant_id`, `user_id` là cột liên kết logic, chưa khai báo FK trong SQLite; không gắn nhãn ràng buộc vật lý đã thực thi cho các cột này.
- `audit`: `id` PK, `actor`, `action`, `detail`, `created`; lưu dấu vết cập nhật và giảm kho theo đơn. Đây là nhật ký đơn giản, chưa là bảng InventoryMovement chuẩn hóa như thiết kế.

Giỏ hiện ở localStorage, không có bảng giỏ trong SQLite. Nêu điểm khác biệt này trong chú thích; không thêm bảng vào hình thực tế nếu chưa triển khai.

## 2. Sequence Order thực tế

Tạo **Sequence Diagram** với các lifeline `Customer`, `Browser`, `HTTP Handler`, `SQLite`. Luồng: Customer xác nhận tổng và nhập thông tin → Browser gửi `POST /api/order` kèm requestId, items và acceptedTotal → Handler bắt đầu giao dịch → kiểm tra requestId, SKU, lượng và tổng → lưu orders và order_items, giảm variants.stock, ghi audit → commit → trả mã đơn → Browser xóa giỏ. Nhánh lỗi: giá đổi hoặc thiếu hàng → rollback → thông báo; nhánh requestId đã tồn tại → trả mã đơn cũ. Không vẽ cổng thanh toán hoặc xác nhận giao hàng.

## 3. Phân tách thiết kế và hiện thực

Sơ đồ Chương 4 mô tả cấu trúc đích. Sơ đồ Chương 5 cần chú thích là nguyên mẫu đơn giản: Python `Handler` gộp vai trò điều phối và truy cập dữ liệu, chưa hiện thực các class Service/Repository và AI index như thiết kế. Xuất PNG/SVG từ VP và chèn hình kèm chú thích, số hình và nguồn là nhóm tác giả.
