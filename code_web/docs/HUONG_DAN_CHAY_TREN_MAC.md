# Thêm tagger bge-m3 vào bản Clutch đang chạy trên Mac

Web trên Mac đã chạy được, chỉ còn thiếu tagger bge-m3 đã fine-tune. File này nặng 2,2 GB nên không nằm trên git, phải chép tay từ Google Drive (`tagger-bge-m3.zip`). Khi chưa có tagger, tìm bằng chữ dùng bộ luật. Tìm bằng ảnh và giọng nói không cần thêm gì.

## Các bước

1. Lấy code mới nhất. Chạy trong thư mục repo:
   ```
   git pull
   ```
2. Tải `tagger-bge-m3.zip` từ Google Drive về thư mục Downloads.
3. Giải nén vào đúng chỗ. Chạy trong thư mục `code_web`:
   ```
   unzip ~/Downloads/tagger-bge-m3.zip -d tests/search_eval/data/models/
   ```
   Sau bước này, thư mục `tests/search_eval/data/models/tagger-bge-m3/` phải chứa **trực tiếp** các file `model.safetensors`, `vocab.json`, `tokenizer.json` và những file khác. Nếu bên trong còn một thư mục `tagger-bge-m3` nữa thì chuyển các file đó lên một cấp.
4. Khởi động lại web: dừng server bằng `Ctrl + C`, rồi chạy lại `python3 server.py`.
5. Kiểm tra: gõ `giày lebron xanh size 42 dưới 5 triệu` vào ô tìm kiếm. Dòng nhỏ dưới kết quả phải ghi **labels read by tagger:tagger-bge-m3**. Nếu vẫn ghi `rules` thì thư mục ở bước 3 đang sai chỗ.

## Ghi chú

- Thư mục tagger đã nằm trong `.gitignore`, nên không bị commit nhầm.
- Muốn để model ở chỗ khác thì chạy server với biến môi trường `CLUTCH_TAGGER`:
  ```
  CLUTCH_TAGGER=/đường/dẫn/tagger-bge-m3 python3 server.py
  ```
- Thêm bge-m3, web dùng thêm khoảng 2,3 GB RAM. Tổng RAM cho cả ba kiểu tìm khoảng 4,5 GB, máy 16 GB chạy được.
