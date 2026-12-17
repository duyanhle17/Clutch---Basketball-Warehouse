# Chuẩn bị bảo vệ tiểu luận Clutch

Tài liệu này viết cho bản đầu của báo cáo (đã xóa khỏi thư mục, vẫn còn trong lịch sử git). Số trang ở đây là của bản đầu; bản nộp là `minorThesis_04_04_AnhLD_026_final.pdf`, số trang theo bản final xem `ON_THI_THIET_KE_VA_CODE.md`. Mỗi câu gồm một câu trả lời mẫu ngắn bằng tiếng Anh và phần giải thích bằng tiếng Việt.

## Vị trí cần mở nhanh trong bài

| Nội dung | Vị trí |
|---|---|
| Tổng quan hệ thống, phạm vi | Chương 1, mục 1.1–1.2, trang 5–6 |
| Use case tổng quát | Hình 1.2, trang 11 |
| Class diagram phân tích với hai cây kế thừa | Hình 2.8, trang 30 |
| Ánh xạ ORM | Chương 4, mục 4.1, trang 49 |
| Class diagram đã gắn ORM Persistable | Hình 4.1, trang 51 |
| Cấu hình Table per subclass | Hình 4.2, trang 52 |
| Đồng bộ class diagram sang ERD | Hình 4.3, trang 53 |
| Bổ sung khóa và Reverse DDL | Mục 4.2.1, trang 56 |
| ERD đầy đủ | Hình 4.4, trang 57 |
| Chuẩn hóa và sinh DDL | Mục 4.3–4.4, từ trang 60 |
| Sequence tìm bằng giọng nói, ảnh | Hình 5.2–5.3, trang 73 và 75 |
| Sequence đặt hàng | Hình 5.5, trang 79 |

## 1. Tổng quan và yêu cầu

### Câu 1. Đề tài của em làm về gì?

**Trả lời mẫu:** My thesis analyses and designs an online store for basketball shoes and related accessories. The system supports product search, cart management, order placement and order tracking. Staff can manage product descriptions, prices and stock quantities.

**Giải thích:** Đề tài phân tích và thiết kế cửa hàng Clutch. Giày bóng rổ là sản phẩm chính, ngoài ra có phụ kiện. Khách tìm hàng, thêm giỏ, đặt và tra cứu đơn. Staff quản lý mô tả, giá và lượng tồn.

### Câu 2. Data Model của em nằm ở đâu?

**Trả lời mẫu:** The data model is presented in Chapter 4. Section 4.1 explains the ORM mapping from the class diagram. Section 4.2 presents the ERD, and Figure 4.4 shows the complete data model.

**Giải thích:** Khi thầy yêu cầu xem Data Model, mở **Hình 4.4, trang 57**. Để giải thích nguồn gốc mô hình, mở thêm **Hình 2.8, trang 30** và các bước ORM ở mục 4.1–4.2.

### Câu 3. Bài của em có những tác nhân nào?

**Trả lời mẫu:** The system has two main actors: Customer and Staff. Customers browse products, search, manage their cart, place orders and track orders. Staff manage descriptions, prices and stock quantities.

**Giải thích:** Actor là vai trò tương tác với hệ thống. Customer thực hiện mua hàng, Staff quản lý dữ liệu. Khách vãng lai vẫn có thể đặt hàng. Actor mô tả vai trò tương tác, còn bảng dữ liệu dùng để lưu thông tin.

## 2. Class diagram và kế thừa

### Câu 4. Kế thừa là gì?

**Trả lời mẫu:** Inheritance is a relationship in which a subclass inherits common attributes and operations from a superclass. The subclass can also define its own specific attributes and behaviour.

**Giải thích:** Lớp cha giữ phần chung, lớp con kế thừa phần chung và có thể thêm phần riêng. Ví dụ, Shoe là một loại Product.

### Câu 5. Bài của em có kế thừa chưa? Ở đâu?

**Trả lời mẫu:** Yes. Figure 2.8 contains two inheritance hierarchies. The first is Product with Shoe and Accessory as subclasses. The second is User with Customer and Staff as subclasses.

**Giải thích:** Hình 2.8, trang 30, có hai cây:

```text
Product                 User
├── Shoe                ├── Customer
└── Accessory           └── Staff
```

Cấu hình ánh xạ kế thừa sang database nằm ở mục 4.1.2.

### Câu 6. Vì sao dùng kế thừa giữa Product, Shoe và Accessory?

**Trả lời mẫu:** Shoe and Accessory share common information such as name, brand and description, but they also have different attributes. Inheritance keeps the shared information in Product and the specific information in each subclass.

**Giải thích:** Shoe có kiểu cổ, công nghệ đệm và loại sân. Accessory có loại phụ kiện, chất liệu và thông tin tương thích. Thuộc tính chung đặt ở Product để giảm khai báo trùng.

### Câu 7. Vì sao size và màu nằm ở SKU thay vì tạo lớp con cho từng size?

**Trả lời mẫu:** Size and colour are variant attributes rather than separate product types. Each SKU represents a sellable combination of product, colour and size, with its own price and available quantity.

**Giải thích:** Giày A màu đen size 41 và size 42 là hai SKU của cùng một mẫu, có thể có số lượng hoặc giá riêng. Size không cần là một lớp con.

### Câu 8. Mũi tên kế thừa trên class diagram đọc như thế nào?

**Trả lời mẫu:** In a UML class diagram, inheritance is shown by a solid line with a hollow triangle pointing to the superclass. For example, the triangle points from Shoe to Product.

**Giải thích:** Tam giác rỗng hướng về lớp cha. Nói “Shoe inherits from Product” hoặc “Shoe is a subclass of Product”.

### Câu 9. Abstract class là gì? Vì sao Product và User là abstract?

**Trả lời mẫu:** An abstract class represents a general concept and is not intended to be instantiated directly. Product holds common product information, while actual products are created as Shoe or Accessory.

**Giải thích:** Product và User mô tả phần chung. Trong phạm vi bài, sản phẩm cụ thể thuộc Shoe hoặc Accessory, còn người dùng là Customer hoặc Staff.

## 3. ORM, Hibernate và ERD

### Câu 10. ORM là gì?

**Trả lời mẫu:** ORM stands for Object-Relational Mapping. It maps objects and classes in an object-oriented model to tables and relationships in a relational database.

**Giải thích:** ORM là ánh xạ giữa mô hình đối tượng và database quan hệ. Ví dụ class Product được ánh xạ tới bảng product, thuộc tính product_id thành cột product_id.

### Câu 11. ORM Persistable là gì?

**Trả lời mẫu:** ORM Persistable is a stereotype in Visual Paradigm. It marks a class as a persistent class that should be considered when synchronising the class model to an ERD.

**Giải thích:** Đây là stereotype đánh dấu class cần ánh xạ lưu trữ. Bài gắn stereotype này cho 16 lớp. Nếu thiếu, VP có thể bỏ qua lớp khi đồng bộ. Xem mục 4.1.1 và Hình 4.1.

Nguồn: [Visual Paradigm — Why I cannot generate ERD from class model?](https://knowhow.visual-paradigm.com/database-design/cannot-gene-erd-from-class/)

### Câu 12. Gắn ORM Persistable có nghĩa database đã được tạo chưa?

**Trả lời mẫu:** No. ORM Persistable marks a class for mapping. We still need to configure the mapping, create the ERD and generate or apply the database script.

**Giải thích:** Cần cấu hình định danh và quan hệ, đồng bộ hoặc dựng ERD, kiểm tra PK/FK và kiểu dữ liệu, sinh DDL, sau đó mới chạy DDL khi triển khai database.

### Câu 13. Hibernate là gì và em dùng nó làm gì?

**Trả lời mẫu:** Hibernate is an ORM framework associated with mapping object-oriented classes to relational database structures. In this thesis, I use Visual Paradigm’s Hibernate synchronisation feature to map the class diagram to an ERD.

**Giải thích:** Hibernate là framework ORM thường dùng với Java. Trong bài, thao tác cụ thể là dùng menu **Tools → Hibernate → Synchronize to Entity Relationship Diagram** của VP. Chỉ nói ứng dụng đã chạy Hibernate nếu thực sự đã triển khai và kiểm chứng.

### Câu 14. Em chuyển class diagram sang Data Model bằng cách nào?

**Trả lời mẫu:** First, I marked the persistent classes with ORM Persistable. Then I configured identifiers and chose Table per subclass for the Product and User hierarchies. After that, I used Tools, Hibernate, Synchronize to Entity Relationship Diagram. Finally, I checked the tables, primary keys, foreign keys and data types.

**Giải thích theo bài:**

1. Mở class diagram ở Hình 2.8 và gắn `«ORM Persistable»` cho 16 lớp cần lưu.
2. Xác định thuộc tính định danh như `product_id`, `user_id`, `sku_id`.
3. Tại `Product` và `User`, mở **ORM Class Detail → Subclasses**, chọn **Table per subclass** cho các lớp con.
4. Chọn **Tools → Hibernate → Synchronize to Entity Relationship Diagram**, chọn ERD đích và kiểm tra ánh xạ khóa.
5. Đối chiếu bảng, cột, PK, FK, nullability và kiểu dữ liệu sau đồng bộ.
6. Theo trang 56 của bài, lần đồng bộ đầu chưa tạo đủ 16 khóa ngoại association. Bài bổ sung khóa và cột qua DDL, sau đó dùng **Reverse DDL** để dựng ERD đầy đủ ở Hình 4.4.

Nguồn: [Visual Paradigm — Synchronizing object model and data model](https://circle.visual-paradigm.com/docs/database-design-engineering/database-designers-guide/synchronizing-object-model-and-data-model/)

### Câu 15. Table per subclass là gì?

**Trả lời mẫu:** Table per subclass is an inheritance mapping strategy. The superclass has its own table, and each subclass has a separate table. The subclass table uses the parent identifier as both its primary key and a foreign key to the parent table.

**Giải thích:** Bảng `product` giữ thông tin chung. Bảng `shoe` giữ thuộc tính riêng của giày, dùng `product_id` làm PK đồng thời FK tới `product`. Bài dùng tương tự cho hai cây Product và User.

### Câu 16. Vì sao khóa bảng con vừa là PK vừa là FK?

**Trả lời mẫu:** The subclass table uses the same identifier as the parent. It is a primary key because each subclass record must be unique, and a foreign key because the parent record must exist.

**Giải thích:** `shoe.product_id` là PK để định danh dòng giày và là FK để bảo đảm có dòng `product` cha tương ứng khi ràng buộc được thiết lập và thực thi.

### Câu 17. Synchronize thiếu class hoặc khóa ngoại thì xử lý thế nào?

**Trả lời mẫu:** I would check ORM Persistable, identifiers, associations and the selected source and target diagrams. Then I would inspect the generated ERD and correct missing mappings or constraints.

**Giải thích:** Kiểm tra stereotype, định danh, quan hệ, bội số, class nguồn và ERD đích. Trong project này, bài nêu rõ các FK association chưa ra đủ, nên bổ sung trong DDL và Reverse DDL.

### Câu 18. Reverse DDL là gì? Vì sao dùng thêm?

**Trả lời mẫu:** Reverse DDL reconstructs an ERD from a database definition script. I used it after adding the missing foreign keys and column definitions to the DDL so that the final ERD reflected the intended schema.

**Giải thích:** VP đọc script DDL để dựng lại ERD. Trình tự bài là: class → cấu hình ORM → synchronize ban đầu → bổ sung khóa/cột trong DDL → Reverse DDL → ERD Hình 4.4.

### Câu 19. Data Model và ERD có giống nhau không?

**Trả lời mẫu:** The data model describes the structure, relationships and constraints of data. An ERD is a visual representation of entities and their relationships. Figure 4.4 presents the relational data model in my report.

**Giải thích:** Data Model là khái niệm rộng hơn. ERD là một sơ đồ trình bày thực thể, thuộc tính và quan hệ. Chương 4 còn có bảng mô tả khóa và DDL.

### Câu 20. DDL là gì?

**Trả lời mẫu:** DDL stands for Data Definition Language. It contains SQL statements used to define database structures, such as CREATE TABLE and foreign-key constraints.

**Giải thích:** DDL mô tả cấu trúc database, chẳng hạn `CREATE TABLE product (...)`. Mục 4.4 trình bày DDL, Hình 4.5 là cửa sổ Generate SQL.

## 4. Các bảng và quan hệ

### Câu 21. ERD có bao nhiêu bảng và quan hệ?

**Trả lời mẫu:** The final ERD contains 16 tables and 20 foreign-key relationships. Four relationships represent the two inheritance hierarchies, and the remaining relationships represent associations among the business entities.

**Giải thích:** Bốn quan hệ kế thừa là customer → users, staff → users, shoe → product và accessory → product. Xem Hình 4.4 và Bảng 4.1.

### Câu 22. Product và SKU liên hệ thế nào?

**Trả lời mẫu:** One Product can have multiple SKUs. Each SKU belongs to one Product and represents a specific sellable variant, such as a colour and size combination.

**Giải thích:** Product là mẫu sản phẩm, SKU là quy cách bán. `sku.product_id` tham chiếu `product`; mỗi SKU có giá và lượng tồn riêng.

### Câu 23. Vì sao cần CartItem và OrderItem?

**Trả lời mẫu:** CartItem and OrderItem represent individual lines in a cart and an order. They store information belonging to that selection or transaction, such as quantity and unit price.

**Giải thích:** CartItem lưu SKU và lượng dự định mua. OrderItem lưu SKU, lượng và giá đã chốt của lần đặt. Các thông tin này thuộc từng dòng chứ không chỉ thuộc Cart, Order hay SKU.

### Câu 24. Vì sao OrderItem lưu giá tại thời điểm đặt?

**Trả lời mẫu:** OrderItem stores the unit price at the time of ordering so that the order history remains correct even if the SKU price changes later.

**Giải thích:** Nếu khách đặt giá 2.000.000 đồng và Staff sau đó sửa giá thành 2.200.000 đồng, đơn cũ vẫn phải giữ 2.000.000 đồng. Đây là snapshot giá giao dịch.

### Câu 25. InventoryMovement và ProductChangeLog khác gì?

**Trả lời mẫu:** InventoryMovement records stock quantity changes, while ProductChangeLog records changes to product descriptions or SKU prices.

**Giải thích:** InventoryMovement giải thích vì sao tồn tăng hoặc giảm. ProductChangeLog ghi người, thời điểm và giá trị trước–sau khi sửa giá hoặc mô tả.

### Câu 26. Khách không có tài khoản có đặt được không?

**Trả lời mẫu:** Yes. Guest checkout is allowed. The customer reference in the order can be null, while the order still stores recipient information for delivery and order lookup.

**Giải thích:** `orders.customer_id` có thể NULL. Thông tin nhận vẫn được lưu trong `delivery_info`; khách tra cứu bằng mã đơn và số điện thoại theo phạm vi bài.

## 5. Luồng đặt hàng và tính nhất quán

### Câu 27. Mô tả luồng đặt hàng.

**Trả lời mẫu:** The customer selects SKUs, adds them to the cart, enters recipient information and confirms the order. The system checks current prices and stock, creates the order and order items, decreases stock and records the inventory movement. If a required operation fails, the transaction is rolled back.

**Giải thích:** Chọn SKU → thêm giỏ → nhập thông tin nhận → kiểm tra lại giá/tồn → tạo Order, OrderItem, DeliveryInfo → trừ tồn và ghi InventoryMovement → trả mã đơn khi thành công. Giá đổi cần khách chấp nhận lại.

### Câu 28. Thêm vào giỏ có giữ hàng hay trừ tồn không?

**Trả lời mẫu:** No. Adding a SKU to the cart does not reserve or deduct stock. The system checks stock again when the customer places the order.

**Giải thích:** Giỏ thể hiện ý định mua. Sản phẩm có thể được người khác mua trước lúc khách đặt, nên hệ thống phải kiểm tra tồn lại. Xem BR-02 và UC-06.

### Câu 29. Hai khách cùng mua đôi cuối cùng thì sao?

**Trả lời mẫu:** The order operation must use a transaction and concurrency control, such as a conditional stock update or locking. Only one request should successfully deduct the final available item.

**Giải thích:** Một giao dịch được lấy đôi cuối, giao dịch kia nhận thông báo không đủ hàng. Tồn không được âm. Đây là yêu cầu và tình huống kiểm chứng, chỉ nói đã kiểm thử nếu có kết quả thực tế.

### Câu 30. Khách nhấn đặt hàng hai lần thì sao?

**Trả lời mẫu:** The system uses a unique request_id to identify the same order request. If the request has already been processed, it returns the existing order instead of creating a second order and deducting stock again.

**Giải thích:** `request_id` giúp phát hiện cùng một yêu cầu được gửi lại. Hệ thống tạo một đơn, trừ tồn một lần và cần kiểm tra đúng khách hoặc phiên trước khi trả thông tin đơn cũ.

### Câu 31. Transaction là gì? Vì sao cần khi đặt hàng?

**Trả lời mẫu:** A transaction groups related database operations into one unit. Creating the order and its items, deducting stock and recording inventory movements must remain consistent. If a required step fails, the transaction is rolled back.

**Giải thích:** Commit xác nhận các thay đổi trong giao dịch. Rollback hoàn tác khi có lỗi, tránh tình trạng đơn ghi thành công nhưng tồn hoặc nhật ký bị sai.

## 6. AI và câu hỏi phản biện

### Câu 32. AI trong bài làm gì?

**Trả lời mẫu:** AI supports product search by image and voice. Voice input can be converted into text, while an image can be converted into a feature vector to retrieve similar product candidates.

**Giải thích:** Giọng nói được chuyển thành văn bản để khách duyệt, còn ảnh được trích xuất vector để tìm ứng viên tương tự. Giá, size và tồn lấy từ dữ liệu danh mục hiện hành.

### Câu 33. AI nhận dạng lỗi hoặc xử lý ảnh thất bại thì sao?

**Trả lời mẫu:** The system reports the problem and allows the customer to switch to keyword search. An AI service failure should not be presented as a successful search with no results.

**Giải thích:** Cần phân biệt tìm thành công nhưng không có kết quả với lỗi dịch vụ AI. Khi lỗi, báo rõ và cho tìm bằng chữ. Xem mục 3.12.

### Câu 34. Em đã chứng minh độ chính xác AI chưa?

**Trả lời mẫu:** The report proposes an evaluation plan and metrics. It does not claim experimental accuracy because the labelled dataset and test results have not yet been completed.

**Giải thích:** Không tự nhận độ chính xác cụ thể khi chưa có dữ liệu và kết quả chạy thử. Cần bộ ảnh, truy vấn, nhãn, chỉ số và phép đo thời gian phản hồi. Xem mục 3.14–3.15.

### Câu 35. Vì sao dùng cả AI và database?

**Trả lời mẫu:** AI helps retrieve potentially relevant products from an image or voice query. The database stores authoritative product and SKU information, including price, size and available quantity.

**Giải thích:** AI tìm ứng viên liên quan. Database xác định sản phẩm có đang bán không, size nào còn hàng và giá hiện tại là bao nhiêu.

## 7. Chuẩn hóa dữ liệu

### Câu 36. Chuẩn hóa là gì? Bài có phần đó không?

**Trả lời mẫu:** Normalisation organises data into related tables to reduce inappropriate redundancy and update anomalies. Section 4.3 discusses the normal forms and the design choices in this data model.

**Giải thích:** Chuẩn hóa tổ chức dữ liệu để hạn chế trùng lặp và lỗi khi thêm, sửa, xóa. Ví dụ tách `orders` lưu thông tin chung và `order_item` lưu từng dòng hàng. Xem mục 4.3, trang 60.

### Câu 37. Vì sao OrderItem vẫn lưu tên và giá nếu đã chuẩn hóa?

**Trả lời mẫu:** Those fields are intentional snapshots of the transaction. They preserve what the customer ordered and the agreed price, even if the current product information changes later.

**Giải thích:** Đây là dữ liệu lịch sử lưu có chủ đích. Snapshot phải phản ánh đúng tên, quy cách và giá tại thời điểm khách xác nhận đơn.

## Đoạn trình bày Data Model trong 1–2 phút

> In my thesis, the data model is presented in Chapter 4. First, I built the analysis class diagram with 16 classes and two inheritance hierarchies: Product with Shoe and Accessory, and User with Customer and Staff.
>
> Next, I marked the persistent classes with ORM Persistable and selected Table per subclass for the inheritance hierarchies. This means the parent and subclass have separate tables, and the subclass key is also a foreign key to its parent.
>
> I then used Visual Paradigm’s Hibernate synchronisation to generate the initial ERD. After checking the result, I added the missing association foreign keys and column definitions in the DDL and used Reverse DDL to reconstruct the complete ERD. The final ERD is shown in Figure 4.4 on page 57.
>
> The model separates products, SKUs, carts, orders and order items. SKU stores price and available quantity by variant. OrderItem stores the price at the time of the order, so later price changes do not alter the order history.

## Thuật ngữ cần nhớ

| Thuật ngữ | Nghĩa |
|---|---|
| Inheritance | Kế thừa |
| Superclass / parent class | Lớp cha |
| Subclass / child class | Lớp con |
| Abstract class | Lớp trừu tượng |
| Attribute | Thuộc tính |
| Relationship / association | Quan hệ / liên kết |
| Multiplicity | Bội số |
| ORM Persistable | Stereotype đánh dấu class cần ánh xạ lưu trữ |
| Primary key / PK | Khóa chính |
| Foreign key / FK | Khóa ngoại |
| Synchronize to ERD | Đồng bộ mô hình sang ERD |
| Table per subclass | Một bảng cha và bảng riêng cho từng lớp con |
| DDL | Lệnh định nghĩa cấu trúc database |
| Reverse DDL | Dựng mô hình dữ liệu từ script DDL |
| Transaction | Giao dịch cơ sở dữ liệu |
| Commit / rollback | Xác nhận / hoàn tác giao dịch |
| Snapshot | Bản chụp dữ liệu tại một thời điểm |

Điểm cần nhớ khi giải thích hình VP: lần synchronize ban đầu chưa tạo đủ toàn bộ khóa ngoại association. Bài có bước bổ sung DDL và Reverse DDL, được mô tả ở trang 56.
