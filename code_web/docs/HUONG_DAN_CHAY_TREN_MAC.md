# HƯỚNG DẪN CHẠY CLUTCH TRÊN MAC (Apple silicon)

> Dành cho máy triển khai MacBook M5 16 GB. Làm lần lượt từ bước 1 đến bước 8. Các ô `[ ]` để tự đánh dấu khi đã làm xong.
> Lệnh nào bắt đầu bằng `$` thì gõ trong Terminal, không gõ ký tự `$`.

## Tóm tắt: cái gì có sẵn trên git, cái gì phải tự làm

| Thành phần | Có trên git? | Trên Mac cần làm gì |
|---|---|---|
| Mã nguồn, danh mục đã cào, ảnh sản phẩm, dữ liệu test | ✅ | `git clone` hoặc `git pull` |
| Lớp chiếu DINOv2 đã fine-tune (`dino-head-photo.pt`, 1,6 MB) | ✅ | Không cần làm gì |
| DINOv2-small, whisper-small, multilingual-e5-base (model gốc) | ❌ | Tự tải về ở lần chạy đầu (khoảng 2 GB, cần mạng) |
| **Tagger bge-m3 đã fine-tune (2,2 GB)** | ❌ | **Tải `tagger-bge-m3.zip` từ Google Drive** (bước 4) |
| API key NVIDIA cho chatbot tư vấn | ❌ (bí mật) | Tự tạo `.env.local` (bước 5), không bắt buộc |
| Cơ sở dữ liệu `clutch.sqlite3` | ❌ | Tự tạo ở lần chạy đầu (bước 6) |
| Chỉ mục ảnh | ❌ | Staff bấm dựng lại một lần (bước 7) |

---

## Bước 1. Cài công cụ cần thiết

- [ ] **Xcode Command Line Tools** (có sẵn `git`):
  ```
  $ xcode-select --install
  ```
  Nếu máy báo đã cài rồi thì bỏ qua.
- [ ] **Python 3.10 trở lên.** Kiểm tra bằng:
  ```
  $ python3 --version
  ```
  Nếu phiên bản thấp hơn 3.10 thì cài bản mới từ https://www.python.org/downloads/macos/, hoặc dùng `brew install python@3.12` nếu đã có Homebrew.

## Bước 2. Lấy mã nguồn

- [ ] Lần đầu trên Mac:
  ```
  $ cd ~/Documents
  $ git clone https://github.com/duyanhle17/Clutch---Basketball-Warehouse.git
  $ cd Clutch---Basketball-Warehouse
  ```
- [ ] Nếu đã clone rồi thì chỉ cần cập nhật:
  ```
  $ cd ~/Documents/Clutch---Basketball-Warehouse
  $ git pull
  ```

## Bước 3. Tạo môi trường Python và cài thư viện

- [ ] Tạo môi trường riêng (venv) để không ảnh hưởng Python của máy:
  ```
  $ cd code_web
  $ python3 -m venv .venv
  $ source .venv/bin/activate
  ```
  Đầu dòng lệnh sẽ hiện `(.venv)`. **Mỗi lần mở Terminal mới đều phải chạy lại `source .venv/bin/activate`.**
- [ ] Cài thư viện tìm kiếm AI (torch, transformers, sentence-transformers, pillow, numpy):
  ```
  $ python3 -m pip install --upgrade pip
  $ python3 -m pip install -r requirements.txt
  ```
- [ ] Kiểm tra torch có dùng được GPU của Mac (MPS):
  ```
  $ python3 -c "import torch; print(torch.backends.mps.is_available())"
  ```
  Kết quả `True` nghĩa là tìm ảnh và giọng nói sẽ chạy trên GPU. Nếu ra `False` thì vẫn chạy được bằng CPU, chỉ chậm hơn.

> `.venv/` đã nằm trong `.gitignore`, nên không bị commit lên git.

## Bước 4. Đặt tagger bge-m3 vào đúng chỗ

- [ ] Tải `tagger-bge-m3.zip` (2,28 GB) từ Google Drive về thư mục Downloads.
- [ ] Giải nén và chuyển vào repo. Chạy các lệnh sau trong thư mục `code_web`:
  ```
  $ mkdir -p tests/search_eval/data/models
  $ unzip ~/Downloads/tagger-bge-m3.zip -d tests/search_eval/data/models/
  ```
- [ ] Kiểm tra cấu trúc thư mục:
  ```
  $ ls tests/search_eval/data/models/tagger-bge-m3
  ```
  Phải thấy **trực tiếp** các file: `config.json`, `model.safetensors`, `special_tokens_map.json`, `tokenizer.json`, `tokenizer_config.json`, `train_log.json`, `vocab.json`.
  Nếu lại thấy một thư mục `tagger-bge-m3` lồng bên trong, hãy chuyển các file đó lên một cấp.

> Thư mục này nằm trong `.gitignore` nên không bị commit nhầm. Không cần đặt biến môi trường nào: web tự tìm model ở đường dẫn trên. Nếu muốn để model ở chỗ khác, chạy server với `CLUTCH_TAGGER=/đường/dẫn/tagger-bge-m3`.

## Bước 5. (Không bắt buộc) API key cho chatbot tư vấn

Chatbot tư vấn (`#/compare`) là **phần duy nhất gọi LLM**. Tìm bằng chữ, ảnh và giọng nói đều chạy trên máy, không cần key.

- [ ] Tạo file `code_web/.env.local` với nội dung:
  ```
  NVIDIA_API_KEY=nvapi-...
  ```
  File này đã nằm trong `.gitignore`. **Không commit và không gửi file này cho ai.**
- Không có key thì chatbot vẫn trả lời, nhưng gợi ý sẽ theo luật thay vì do LLM viết.

## Bước 6. Chạy web

- [ ] Trong thư mục `code_web`, với venv đang bật:
  ```
  $ python3 server.py
  ```
  Thấy dòng `Clutch đang chạy tại http://127.0.0.1:8000` là đã chạy.
- [ ] Mở trình duyệt vào **http://127.0.0.1:8000**.
- Lần chạy đầu, `clutch.sqlite3` được tạo từ danh mục đã cào: 30 mẫu giày (69 phối màu) và 14 phụ kiện.
- Nếu cổng 8000 đang bận, chạy trên cổng khác: `PORT=8001 python3 server.py`.
- Dừng server bằng `Ctrl + C`.

## Bước 7. Dựng chỉ mục ảnh (một lần sau khi có cơ sở dữ liệu mới)

- [ ] Vào **http://127.0.0.1:8000/#/staff** và đăng nhập bằng `staff` / `clutch123`.
- [ ] Bấm **REBUILD IMAGE INDEX · dino-ft+hist**. Lần đầu mất khoảng 1–2 phút vì phải tải DINOv2. Xong thì nút hiện `108/108`.

## Bước 8. Kiểm tra từng kiểu tìm

| Kiểm tra | Cách làm | Kết quả đúng |
|---|---|---|
| [ ] Tìm chữ dùng bge-m3 | Vào trang Shop, gõ `giày lebron xanh size 42 dưới 5 triệu` | Hiện chip *Understood* (MODEL Lebron 19, SIZE 42, UNDER 5,000,000, BLUE). Dòng nhỏ bên dưới ghi **labels read by tagger:tagger-bge-m3**. Nếu ghi `rules` thì bước 4 chưa đúng |
| [ ] Tìm ảnh | Bấm **IMAGE**, chọn một ảnh giày, ví dụ `tests/search_eval/data/photos/2981_3.jpg` | Hiện "image (similar products)" và các giày cùng màu, cùng dáng |
| [ ] Tìm giọng nói | Bấm **VOICE**, cho phép micro, nói "giày Nike màu đen size 42", bấm STOP | Ô "YOU SAID" hiện câu vừa nói, sửa được. Bấm CONFIRM SEARCH để tìm. Lần đầu chờ lâu hơn vì phải tải whisper-small |
| [ ] Chatbot tư vấn | Vào **ADVISOR & COMPARE**, gõ "mình đánh hậu vệ, sân ngoài trời, tầm 2 triệu" | Hiện 1–3 gợi ý. Có key thì ghi tên model LLM, không có key thì ghi *rules* |
| [ ] Kiểm thử tự động | Mở Terminal khác (nhớ `source .venv/bin/activate`), chạy `python3 tests/check_http.py` | Dòng cuối ghi `PASS 48 checks` |

## Gặp lỗi thường gặp

| Hiện tượng | Nguyên nhân và cách sửa |
|---|---|
| `ModuleNotFoundError: torch` hoặc `transformers` | Chưa bật venv (`source .venv/bin/activate`) hoặc chưa chạy bước 3 |
| "labels read by rules" | Thư mục tagger sai chỗ hoặc bị lồng thêm một cấp: làm lại bước 4 |
| Tìm ảnh báo "The image index has not been built yet" | Chưa làm bước 7 |
| Tìm ảnh hoặc giọng nói báo "took too long" ở lần đầu | Model đang tải hoặc đang nạp. Đợi khoảng 1 phút rồi thử lại. Nếu máy chậm, tăng giới hạn: `CLUTCH_VOICE_TIMEOUT=40 CLUTCH_IMAGE_TIMEOUT=20 python3 server.py` |
| Nút VOICE báo "Microphone not available" | Vào System Settings → Privacy & Security → Microphone và cho phép trình duyệt dùng micro. Phải mở web bằng `127.0.0.1` hoặc `localhost` |
| Lỗi 429 "Too many…" | Gọi tìm ảnh hoặc giọng nói quá 20 lần/phút, hoặc tư vấn quá 10 lần/phút. Đợi 1 phút |
| Muốn xoá dữ liệu và làm lại từ đầu | Dừng server, xoá `clutch.sqlite3`, chạy lại bước 6 và 7 |
| Không có mạng ở lần chạy đầu | Các model gốc chưa tải được. Tìm chữ quay về bộ luật, còn ảnh và giọng nói báo lỗi tạm thời. Có mạng một lần để tải, sau đó chạy offline được |

## Ghi chú cho báo cáo

- Số liệu ở mục 3.17 của tiểu luận được đo trên máy Windows chạy CPU. Thời gian trên Mac M5 có MPS sẽ khác. Nếu muốn ghi số đo trên máy triển khai, đo lại khi bộ tìm kiếm chạy trên Mac.
- RAM dự kiến khi bật cả ba kiểu tìm là khoảng 4,5 GB: bge-m3 2,3 GB, e5 1,1 GB, whisper-small 1,0 GB, DINOv2 0,1 GB. Máy 16 GB chạy thoải mái.
