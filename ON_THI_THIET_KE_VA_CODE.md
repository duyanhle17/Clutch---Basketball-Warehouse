# Ôn thi: từ biểu đồ lớp đến code (Clutch)

Bám theo báo cáo **bản final** (`minorThesis_04_04_AnhLD_026_final.pdf`) và code trong `code_web/`.
Số trang dưới đây là của bản final (file `Prepare.md` cũ dùng số trang bản đầu, ví dụ ERD ở bản final là trang 64 chứ không phải 57).

## 0. Bản đồ nhanh: hỏi cái gì thì mở chỗ nào

| Thầy hỏi | Mở trong báo cáo | Mở trong code |
|---|---|---|
| Use case | Bảng UC mục 1.7, Hình 1.2 (tr. 11) | bảng ở mục 10 dưới đây |
| Biểu đồ lớp phân tích, kế thừa | Hình 2.8 (tr. 30), Bảng 2.3 | `code_web/clutch/model.py` |
| ORM class diagram, ORM | Mục 4.1, Hình 4.1–4.3 (tr. 58–60) | `code_web/clutch/repository.py` dòng 21 |
| Data Model / ERD | Hình 4.4 (tr. 64) | `clutch_create.sql`, `code_web/clutch/db.py` |
| Sinh DDL | Mục 4.4, Hình 4.5 (tr. 69) | `clutch_create.sql` |
| Kiến trúc 3 lớp | Hình 5.1 (tr. 76), Bảng 5.2 | cả thư mục `code_web/` |
| Biểu đồ lớp thiết kế | Hình 5.4 (tr. 84), Bảng 5.4 | `controllers/`, `service.py`, `repository.py` |
| Sequence đặt hàng | Hình 5.5 (tr. 86) | `service.py` dòng 416 |

Chuỗi cả bài (khớp bảng đen của thầy):

```text
Use case → Biểu đồ lớp PHÂN TÍCH (Hình 2.8, có kế thừa)
        → ORM class diagram (Hình 4.1) → Data Model / ERD (Hình 4.4) → DDL → DB   (bảng đen mục 2)
        → Biểu đồ lớp THIẾT KẾ = lớp phân tích + method + lớp kỹ thuật (Hình 5.4)   (mục 3)
        → chia Layer (Hình 5.1) → sinh code                   (mục 4)
        → Code + Demo                                          (mục 5)
```

---

## Phần A. Trả lời 12 câu

### 1. Analysis class diagram khác gì Design class diagram?

| | Phân tích (Hình 2.8) | Thiết kế (Hình 5.4) |
|---|---|---|
| Trả lời câu hỏi | Hệ thống có **những khái niệm nghiệp vụ nào** (WHAT) | Hệ thống **được xây như thế nào** (HOW) |
| Gồm lớp nào | Chỉ lớp nghiệp vụ (entity): 16 lớp như Product, Shoe, SKU, Order… | Entity **cộng thêm** Boundary (UI), Control (Controller), Service, Repository |
| Chi tiết | Thuộc tính, quan hệ, bội số, kế thừa, vài thao tác chính | Method đầy đủ (tham số, kiểu trả về), visibility, phụ thuộc giữa các lớp |
| Công nghệ | Không quan tâm (không có DB, HTTP) | Gắn với kiến trúc và công nghệ |

Câu nói ngắn: *“Lớp phân tích mô tả thế giới nghiệp vụ; lớp thiết kế = lớp phân tích + method + các lớp kỹ thuật để chạy được.”* (Bảng đen ghi: *Class Design = Class Analysis + method*.)

#### 1b. Còn ORM class diagram thì sao? Ba biểu đồ lớp khác nhau thế nào?

Cả ba xuất phát từ **cùng 16 lớp nghiệp vụ**. Chỗ khác nhau là mỗi biểu đồ **thêm gì** và **dùng để làm gì**:

| | Lớp phân tích | ORM class diagram | Lớp thiết kế |
|---|---|---|---|
| Hình trong báo cáo | Hình 2.8 (tr. 30) | Hình 4.1 (tr. 58) | Hình 5.4 (tr. 84) |
| Gồm lớp nào | 16 entity | **Vẫn 16 entity đó** | 16 entity + Boundary, Control, Service, Repository |
| Thêm gì so với phân tích | (gốc) | Stereotype **«ORM Persistable»**, khóa định danh, kiểu dữ liệu, chọn **Table per subclass** cho kế thừa | Method đầy đủ, các lớp kỹ thuật, mũi tên phụ thuộc |
| Dùng để | Hiểu nghiệp vụ | **Sinh ra ERD / database** | **Sinh ra code** |
| Đi tiếp thành | (ORM và thiết kế) | ERD (Hình 4.4) → DDL → DB | `controllers/`, `service.py`, `repository.py`… |

```text
                 Lớp phân tích (Hình 2.8)
                 16 lớp nghiệp vụ, có kế thừa
                  /                      \
   + «ORM Persistable»            + method + UI/Controller/
   + Table per subclass             Service/Repository
            |                              |
   ORM class diagram (Hình 4.1)    Lớp thiết kế (Hình 5.4)
            |                              |
   Synchronize → ERD → DDL → DB    Layer → sinh code
     (nhánh DỮ LIỆU)                 (nhánh CODE)
```

Cách nói khi bảo vệ:

- **ORM class diagram chính là biểu đồ lớp phân tích đã được “đánh dấu” để ánh xạ sang database.** Nó không thêm lớp mới. Ở Hình 4.3, VP lấy nó làm nguồn (tên *“Clutch - ORM Class Diagram”*) để đồng bộ sang ERD.
- **Biểu đồ lớp thiết kế dùng để sinh code, không dùng để sinh database.** Các entity trong đó chỉ ghi tên và thao tác chính, vì thuộc tính đã có ở Bảng 2.3 và 4.2.
- **Hai nhánh gặp nhau ở Repository.** Lớp Repository của biểu đồ thiết kế là chỗ code làm ánh xạ ORM: `_product_from_row` (`code_web/clutch/repository.py` dòng 21) đọc một dòng `product` + `shoe` rồi tạo đối tượng `Shoe`.

### 2. Từ Design class diagram sang Layer architecture thế nào?

Xếp mỗi lớp của Hình 5.4 vào đúng một tầng theo **vai trò (stereotype)** của nó:

| Stereotype | Tầng | Ví dụ |
|---|---|---|
| «boundary» | Presentation | SearchUI, CheckoutUI, StaffAdminUI |
| «control», «service» | Application / Intelligence | SearchController, OrderService, SpeechService |
| «repository» + DB | Data | ProductRepository, OrderRepository, 16 bảng |
| «entity» | dùng chung (đi xuyên các tầng) | Product, Shoe, SKU, Order |

Luật: tầng trên chỉ gọi tầng ngay dưới (UI → Controller → Service → Repository → DB), không gọi ngược. Xem Bảng 5.1 dòng đầu: *“The UI calls Controllers; it never calls Repositories or the database directly.”*

### 3. Chuyển về MVC thế nào?

MVC là cách chia **phần giao diện**: Model – View – Controller. Ánh xạ từ bài:

| MVC | Lớp thiết kế | File code |
|---|---|---|
| **View** | Boundary (SearchUI, CheckoutUI, StaffAdminUI) | `code_web/static/index.html`, `app.js`, `style.css` |
| **Controller** | Control | `code_web/clutch/controllers/` (SearchController, CartController, OrderController, StaffAdminController…) |
| **Model** | Entity + Service + Repository | `model.py`, `service.py`, `repository.py`, `db.py` |

Boundary–Control–Entity (BCE) trong biểu đồ thiết kế chính là MVC: Boundary ≈ View, Control ≈ Controller, Entity ≈ Model.

### 4. Design class diagram có ORM không? Layer là gì? MVC là gì, hình ở đâu?

- **ORM gắn với biểu đồ lớp phân tích (nhánh dữ liệu), không gắn với biểu đồ thiết kế.** ORM là **bước ánh xạ** lớp entity → bảng. Trong bài, ORM làm trên 16 lớp của Hình 2.8 (gắn «ORM Persistable») và kết quả là **ORM class diagram**, Hình 4.1, rồi từ đó sinh ERD (xem mục 1b). Trong biểu đồ thiết kế, phần làm ORM ở code là các lớp **Repository**: ví dụ `_product_from_row` ở `code_web/clutch/repository.py` dòng 21 đọc một dòng bảng rồi tạo đối tượng `Shoe` hoặc `Accessory`. Code không dùng framework ORM (Hibernate, SQLAlchemy); Repository tự viết SQL.
- **Layer architecture**: đúng, là 3 tầng trong báo cáo: **Presentation – Application/Intelligence – Data**, Hình 5.1 trang 76, Bảng 5.2.
- **MVC**: báo cáo **không có hình MVC riêng**. Nếu thầy hỏi, chỉ vào Hình 5.4 (lớp boundary/control/entity) và Hình 5.1, rồi nói theo bảng ở câu 3.
- Khác nhau: Layer chia **cả hệ thống** theo chiều dọc (UI / xử lý / dữ liệu). MVC chia **cách xử lý một yêu cầu giao diện**. Hai cái dùng cùng lúc được: MVC nằm ở tầng Presentation + Controller của kiến trúc 3 lớp.

### 5. Chuyển sang Layer / MVC thì làm gì, thao tác trên Visual Paradigm có không?

Có, nhưng VP không có nút “chuyển sang MVC”. Ta tự tổ chức mô hình:

1. Mở biểu đồ lớp thiết kế. Gắn stereotype cho từng lớp: chuột phải lớp → **Stereotypes** → chọn `boundary` / `control` / `entity` (VP có sẵn; có thể tự thêm `service`, `repository`).
2. Tạo **Package** cho mỗi tầng (`Presentation`, `Application`, `Data`), hoặc một **Package Diagram**. Kéo lớp vào package của nó.
3. Vẽ **Dependency** (mũi tên nét đứt) từ package trên xuống package dưới.
4. Sinh code (xem câu 6): mỗi package thành một thư mục, mỗi lớp thành một file/lớp.

### 6. Xuất code thế nào? Vibe code với prompt thế nào?

**Cách 1: VP sinh khung code**
- **Tools → Code → Instant Generator…**: chọn ngôn ngữ (Java, C#, Python…), chọn thư mục ra, chọn lớp/package → VP sinh file lớp có thuộc tính và method rỗng. (Tên menu có thể khác chút tùy phiên bản VP.)
- **Tools → Hibernate → Generate Code…**: sinh lớp persistence Java từ mô hình ORM.
- Với DB: ERD → chuột phải → **Utilities → Generate SQL…** (cách bài đã làm, Hình 4.5).

**Cách 2: Vibe code (AI viết code từ thiết kế)**
Đưa cho AI đủ “bản vẽ”: danh sách use case, biểu đồ lớp thiết kế, script DDL, và luật kiến trúc. Prompt mẫu:

```text
Tôi có hệ thống bán giày bóng rổ. Đính kèm: (1) bảng 15 use case, (2) design class diagram
(ảnh), (3) clutch_create.sql có 16 bảng.
Hãy viết web Python theo kiến trúc 3 lớp:
- static/: giao diện (View), mỗi use case một hàm vẽ trang.
- controllers/: SearchController, CartController, OrderController, StaffAdminController, mỗi cái một
  file; mỗi method gọi đúng 1 method của Service, kiểm tra đăng nhập/quyền Staff.
- service.py: AuthService, CatalogService, SearchService, CartService, OrderService,
  CatalogInventoryService — giữ ĐÚNG tên lớp và method như biểu đồ.
- repository.py: mỗi bảng/nhóm bảng một Repository, chỉ ở đây mới có SQL.
- model.py: Product (abstract) ← Shoe, Accessory; User (abstract) ← Customer, Staff.
Ràng buộc: đặt hàng trong 1 transaction, chống đặt trùng bằng request_id, giữ giá snapshot
ở order_item. Ghi mã UC (vd. UC-08) trong comment của mỗi hàm. Viết thêm test cho từng UC.
```

Mẹo: yêu cầu **giữ đúng tên lớp/method như trong báo cáo** và **ghi mã UC trong comment**, để lúc demo chỉ được ngay hàm nào làm UC nào.

### 7. Biểu đồ lớp phân tích có kế thừa chưa? Kế thừa là gì?

Có, **hai cây kế thừa** ở Hình 2.8 (tr. 30):

```text
Product (abstract)            User (abstract)
├── Shoe                      ├── Customer
└── Accessory                 └── Staff
```

- Hiểu của bạn đúng: **Product → Shoe / Accessory** (Shoe *là một* Product).
- Kế thừa = lớp con nhận thuộc tính và thao tác chung của lớp cha, rồi thêm phần riêng. Product có name, brand, description; Shoe thêm cut, cushioning, court_type; Accessory thêm accessory_type, material.
- Ký hiệu UML: đường liền, **tam giác rỗng chỉ vào lớp cha** (như trên bảng: tam giác dính vào Product).
- Đa hình: `get_specification()` là abstract ở Product, mỗi lớp con tự cài.
- Trong code: `class Shoe(Product)` ở `code_web/clutch/model.py` dòng 141; `class Accessory(Product)` dòng 153; `class Customer(User)` dòng 50; `class Staff(User)` dòng 69.
- Trong DB: Table per subclass, `shoe.product_id` vừa là PK vừa là FK tới `product`.

### 8. Data Model là gì, vai trò, chuyển sang thế nào?

- **Là gì**: mô tả dữ liệu được lưu: bảng, cột, kiểu, khóa chính/ngoại, ràng buộc. Trong bài thể hiện bằng **ERD Hình 4.4** (16 bảng, 20 khóa ngoại) + DDL.
- **Vai trò**: là cầu nối giữa thiết kế hướng đối tượng và **database thật** (bảng đen: *Data Model → DB*). Code tầng Data đọc/ghi đúng theo nó.
- **Chuyển thế nào** (trong bài làm từ biểu đồ lớp **phân tích** Hình 2.8, phần entity; biểu đồ thiết kế giữ nguyên các entity này):
  1. Gắn «ORM Persistable» cho 16 lớp (Hình 4.1).
  2. Đặt khóa định danh (product_id, user_id, sku_id…).
  3. Chọn **Table per subclass** cho Product và User (Hình 4.2).
  4. **Tools → Hibernate → Synchronize to Entity Relationship Diagram** (Hình 4.3).
  5. Lần đồng bộ đầu thiếu 16 khóa ngoại association → viết bổ sung vào `clutch_create.ddl` → **Tools → DB → Reverse DDL** dựng lại ERD đầy đủ (Hình 4.4).

#### 8b. Data Model và ERD khác nhau thế nào?

- **Data model** = *nội dung* thiết kế database: bảng, cột, kiểu, PK/FK, ràng buộc.
- **ERD** = *một cách vẽ* data model thành sơ đồ. Cách khác: bảng mô tả cột (Bảng 4.2), script DDL.

| Xây nhà | Database |
|---|---|
| Thiết kế ngôi nhà | Data model (cả Chương 4) |
| Bản vẽ | ERD (Hình 4.4) |
| Lệnh thi công | DDL (`clutch_create.sql`) |
| Ngôi nhà | Database thật |

Ba mức của data model:

| Mức | Có gì | Trong bài |
|---|---|---|
| Khái niệm | Thực thể, quan hệ, chưa có kiểu | gần Hình 2.8 |
| Logic | Bảng, cột, PK/FK, chuẩn hóa | Bảng 4.2, mục 4.3 |
| Vật lý | Kiểu theo DBMS (`bigint`, `varchar`) | **Hình 4.4 (MySQL 8)** + DDL |

Câu nói ngắn: *“Data model là thiết kế cấu trúc dữ liệu; ERD là sơ đồ thể hiện nó. Hình 4.4 là ERD mức vật lý cho MySQL 8, từ đó sinh DDL.”* (Tên mục 4.2 *“Data Model (ERD)”* nói đúng ý này.)

### 9. Xuất code từ ERD thế nào?

```text
ERD (Hình 4.4)
  → chuột phải ERD → Utilities → Generate SQL…  → clutch_create.sql (16 CREATE TABLE + 20 FK)
  → chạy trên MySQL = tạo DB thật
  → code: bản prototype chép 16 bảng này sang SQLite trong code_web/clutch/db.py (biến SCHEMA)
  → repository.py viết SQL trên các bảng đó → trả về đối tượng của model.py
```

Ngoài ra VP còn chiều ngược: ERD → **Synchronize to Class Diagram** → rồi sinh code lớp (câu 6). Bài dùng chiều SQL.

### 10. Có những use case nào, hàm ở đâu?

Mỗi UC đi qua 4 chỗ: **giao diện (app.js) → Controller (`clutch/controllers/`) → Service (service.py) → Repository/Entity**.

| UC | Tên | Giao diện `static/app.js` | Controller `clutch/controllers/` | Service `service.py` |
|---|---|---|---|---|
| UC-01 | Sign Up | `account()` dòng 474 | `AuthController.register` | `AuthService.register` dòng 48 |
| UC-02 | Login | `account()` dòng 474 | `AuthController.login` | `AuthService.login` dòng 60 |
| UC-03 | View Products | `shop()` dòng 255 | `SearchController.products` | `CatalogService.list` dòng 76 |
| UC-04 | View Product | `productPage()` dòng 354 | `SearchController.product` | `CatalogService.detail` dòng 81 |
| UC-05.1 | Search by keyword | `shop()` dòng 255 | `SearchController.search` | `SearchService.search_text` dòng 199 |
| UC-05.2 | Search by voice | `shop()`, dòng 309 | `SearchController.search_voice` | `SearchService.transcribe` dòng 284 |
| UC-05.3 | Search by image | `shop()`, dòng 328 | `SearchController.search_image` | `SearchService.search_image` dòng 311 |
| UC-06 | Add to cart | `addSkuToCart()` dòng 142 | `CartController.add_to_cart` | `CartService.set_item` dòng 382 |
| UC-07 | View Cart | `renderDrawer()` dòng 92 | `CartController.view_cart` | `CartService.view` dòng 373 |
| UC-08 | Order | `checkout()` dòng 387 | `OrderController.place_order` | `OrderService.place_order` dòng 416 |
| UC-09 | Track Order | `track()` dòng 428 | `OrderController.track_order` | `OrderService.track` dòng 451 |
| UC-10 | Staff Login | `staff()` dòng 517 | `StaffAdminController.staff_login` | `AuthService.login` dòng 60 |
| UC-11, 12 | View list / detail | `staff()` dòng 517 | `StaffAdminController.list_products` | `CatalogInventoryService.list` dòng 470 |
| UC-13 | Change Description | `staff()` | `StaffAdminController.change_description` | `CatalogInventoryService.change_description` dòng 474 |
| UC-14 | Change Quantity | `staff()` | `StaffAdminController.adjust_quantity` | `CatalogInventoryService.adjust_quantity` dòng 508 |
| UC-15 | Change Price | `staff()` | `StaffAdminController.change_price` | `CatalogInventoryService.change_price` dòng 496 |

Thêm (ngoài 18 UC): Advisor & Compare (`AdvisorController`, `advisor.py`).

### 11. Code có đúng các file như báo cáo, đúng thứ tự, dễ nhìn không?

Có, thứ tự file đi theo đúng 3 tầng của Hình 5.1 / Bảng 5.2:

```text
code_web/
├── static/             PRESENTATION  (Boundary: SearchUI, CheckoutUI, StaffAdminUI = shop(), checkout(), staff())
├── clutch/
│   ├── controller.py   APPLICATION – front controller: đọc HTTP, phiên, chuyển cho đúng Controller
│   ├── controllers/    APPLICATION – Control, mỗi Controller một file:
│   │   ├── search_controller.py       SearchController      UC-03, 04, 05.1–05.3
│   │   ├── cart_controller.py         CartController        UC-06, 07
│   │   ├── order_controller.py        OrderController       UC-08, 09
│   │   ├── staff_admin_controller.py  StaffAdminController  UC-10 → 15
│   │   ├── auth_controller.py         AuthController        UC-01, 02
│   │   └── advisor_controller.py      AdvisorController     (bổ sung, ngoài 18 UC)
│   ├── service.py      APPLICATION – Service (Auth, Catalog, Search, Cart, Order, CatalogInventory, Index)
│   ├── text_search.py  APPLICATION – AI: QueryService (dòng 200)
│   ├── speech.py       APPLICATION – AI: Speech Service (SpeechRecognizer)
│   ├── image_search.py APPLICATION – AI: Image Search Service (ImageEncoder)
│   ├── repository.py   DATA – User/Product/Cart/Order/Inventory/ChangeLog/Embedding Repository (khớp 100% Bảng 5.2)
│   ├── db.py           DATA – 16 bảng của Chương 4 + transaction
│   └── model.py        ENTITY – User/Customer/Staff, Product/Shoe/Accessory, SKU
└── server.py           khởi động
```

Chỗ **khác báo cáo**, cần nói trước nếu bị hỏi:

| Báo cáo | Code | Cách nói |
|---|---|---|
| Bảng 5.4 có SearchController, OrderController, StaffAdminController; Bảng 5.2 thêm Cart | Có đủ, đúng tên, mỗi cái một file trong `controllers/`. Thêm `AuthController` (đăng ký/đăng nhập) | “Báo cáo liệt kê các controller chính; phần tài khoản tách riêng cho gọn.” |
| Ranking Service riêng | Method `SearchService._rank` (dòng 129) | “Ranking là một bước trong SearchService.” |
| Index Builder | `IndexService` | Cùng vai trò, khác tên |
| Customer → **Pay**, **Ship** (ví dụ trên bảng) | **Không có** | Xem dưới |

**Pay và Ship**: bài **không có thanh toán và giao vận**, và đây là **phạm vi có chủ đích**: mục 2.10.1 ghi *“Payment is out of scope”*; mục 5.5 ghi *“UC-08 records an Order; it does not confirm payment”*. Phần “ship” chỉ dừng ở **lưu thông tin giao hàng** (`DeliveryInfo`, bảng `delivery_info`). Nhánh Customer trên bảng của thầy là ví dụ chung; bài mình có login, cart, order, **track order** thay cho pay/ship.

### 12. “Layer → sinh code” là gì?

Là bước 4 trên bảng: sau khi đã xếp lớp thiết kế vào các tầng, **mỗi tầng thành một package/thư mục, mỗi lớp thành một file/lớp, mỗi operation thành một method**, rồi mới viết thân hàm. Sinh bằng VP (Instant Generator) hoặc bằng AI theo prompt ở câu 6. Kết quả trong bài là cây thư mục ở câu 11: tầng nào, file đó; lớp nào trong Hình 5.4, lớp đó trong code.

---

## Phần B. Câu hỏi nhẹ, trả lời ngắn

1. **Kế thừa trong bài ở đâu?** Hình 2.8: Product ← Shoe, Accessory; User ← Customer, Staff.
2. **Tam giác rỗng chỉ vào đâu?** Vào lớp cha (Product).
3. **Vì sao Product là abstract?** Không bán “Product chung chung”; sản phẩm thật luôn là Shoe hoặc Accessory.
4. **Vì sao size/màu không thành lớp con?** Là biến thể bán hàng, nằm ở SKU (mỗi SKU có giá và tồn riêng).
5. **Lớp phân tích khác lớp thiết kế 1 câu?** Phân tích = nghiệp vụ (WHAT); thiết kế = phân tích + method + lớp kỹ thuật (HOW).
   - **ORM class diagram khác lớp phân tích thế nào?** Cùng 16 lớp, chỉ thêm «ORM Persistable», khóa, kiểu dữ liệu và Table per subclass để sinh ERD (Hình 4.1).
6. **ORM là gì?** Ánh xạ lớp ↔ bảng, thuộc tính ↔ cột, quan hệ ↔ khóa ngoại.
7. **Table per subclass là gì?** Bảng cha + một bảng mỗi lớp con; khóa bảng con vừa PK vừa FK tới bảng cha.
8. **Data Model và ERD khác gì?** Data model là thiết kế (bảng, cột, khóa); ERD là sơ đồ vẽ nó. Hình 4.4 là ERD mức vật lý (MySQL 8).
9. **DDL là gì?** Lệnh SQL tạo cấu trúc DB (CREATE TABLE, FOREIGN KEY), file `clutch_create.sql`.
10. **3 tầng là gì?** Presentation (giao diện) – Application/Intelligence (controller, service, AI) – Data (repository, DB).
11. **UI có gọi thẳng DB không?** Không. UI → Controller → Service → Repository → DB.
12. **MVC trong bài ở đâu?** View = `static/`, Controller = `controllers/`, Model = `model.py` + service + repository.
13. **Repository làm gì?** Chỗ duy nhất viết SQL; đổi dòng bảng thành đối tượng (Shoe/Accessory).
14. **Service làm gì?** Luật nghiệp vụ cần nhiều đối tượng hoặc transaction (vd. đặt hàng).
15. **Hàm đặt hàng ở đâu?** `OrderService.place_order`, `code_web/clutch/service.py` dòng 416.
16. **Đặt hàng có transaction không?** Có: tạo order, order_item, delivery_info, trừ tồn, ghi inventory_movement cùng commit hoặc cùng rollback.
17. **Bấm đặt 2 lần thì sao?** `request_id` trùng → trả lại đơn cũ, không trừ tồn lần hai.
18. **Có thanh toán không?** Không, ngoài phạm vi (mục 2.10.1, 5.5).
19. **Đa hình thể hiện ở đâu?** `get_specification()`: Shoe và Accessory cài khác nhau; trang chi tiết gọi mà không cần biết loại.
20. **Sinh code từ VP thế nào?** Tools → Code → Instant Generator; DB thì ERD → Utilities → Generate SQL.

---

## Phần C. Thứ tự demo gợi ý (5 phút)

1. Chạy: `cd code_web` rồi `python server.py`, mở http://127.0.0.1:8000.
2. Mở **Hình 2.8** → chỉ kế thừa → mở `model.py` dòng 84–160 (Product, Shoe, Accessory).
3. Mở **Hình 4.4** → mở `clutch_create.sql` → `db.py` (16 bảng).
4. Mở **Hình 5.1** → chỉ cây thư mục `code_web/` theo 3 tầng.
5. Demo luồng khách: Shop → tìm “giày đen size 42” → chi tiết → thêm giỏ → Checkout → tra cứu đơn.
6. Với mỗi bước, mở đúng hàm theo bảng ở câu 10 (UI → route → service).
7. Demo Staff (`#/staff`, staff / clutch123): đổi giá → lịch sử ghi lại.
8. Nếu còn thời gian: `python tests/check_http.py` (48 kiểm tra).
