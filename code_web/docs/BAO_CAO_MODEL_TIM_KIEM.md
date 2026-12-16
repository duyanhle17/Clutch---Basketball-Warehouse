# THỬ NGHIỆM VÀ LỰA CHỌN MÔ HÌNH CHO CHỨC NĂNG TÌM KIẾM (UC-05)

> Tài liệu bổ sung cho tiểu luận Clutch. Mọi số liệu được đo trên máy phát triển (Windows, chạy CPU, không có GPU), dùng danh mục 30 mẫu giày (69 phối màu) và 14 phụ kiện cào từ giaybongro.vn. Mã nguồn thí nghiệm nằm ở `code_web/tests/search_eval/`. Lệnh `sh tests/search_eval/run_experiments.sh` chạy lại toàn bộ thí nghiệm.

## 1. Mục đích

Use case UC-05 cho khách tìm sản phẩm theo ba cách: **gõ chữ**, **nói** và **gửi ảnh**. Thí nghiệm nhằm trả lời ba câu hỏi:

1. Với mỗi cách tìm, mô hình nào cho kết quả đúng nhất trên dữ liệu của chính cửa hàng?
2. Fine-tune (huấn luyện thêm) trên dữ liệu cửa hàng có cải thiện so với dùng mô hình sẵn có không, và cải thiện bao nhiêu?
3. Mô hình được chọn có chạy được trên máy triển khai không? Máy triển khai là MacBook M5 16 GB RAM. Hệ thống không phụ thuộc dịch vụ trả phí và tự host trên cùng máy chủ web.

## 2. Mục tiêu và tiêu chí chọn

| Tiêu chí | Yêu cầu |
|---|---|
| Độ chính xác | Đo trên tập test tách riêng, **không dùng khi huấn luyện hay chọn tham số**. Có thêm một tập test "khó" mô phỏng điều kiện thực tế: từ ngữ chưa gặp, ảnh chụp góc khác. |
| Tiếng Việt | Hiểu câu có dấu, không dấu, gõ sai chính tả và từ lóng ("củ", "tr", "giầy"). |
| Tài nguyên | Tổng RAM của các mô hình chạy cùng lúc phải dưới khoảng 6 GB, để còn chỗ cho hệ điều hành và web trên máy 16 GB. Mỗi lượt tìm bằng chữ dưới 200 ms. |
| Tính xác định | Mô hình chỉ **đọc nhãn** từ câu hỏi. Việc lọc và xếp hạng sản phẩm do luật cố định đảm nhận, nên cùng một bộ nhãn luôn cho cùng một kết quả và giải thích được vì sao sản phẩm xuất hiện. |
| Dự phòng (NFR-06) | Khi mô hình không khả dụng, hệ thống quay về bộ phân tích theo luật (tìm chữ) hoặc yêu cầu khách gõ chữ (tìm bằng giọng nói, ảnh). |

## 3. Tìm bằng chữ: câu hỏi → nhãn

### 3.1. Bài toán

Mô hình nhận câu hỏi tự do và trả về sáu loại nhãn: **loại** (giày, tất, balo, băng tay), **mẫu** (ví dụ Lebron 19), **hãng**, **màu**, **size** và **giá tối đa**.

Ví dụ: *"giày lebron xanh size 42 dưới 5 triệu"* → {loại: giày, mẫu: Lebron 19, màu: xanh, size: 42, giá ≤ 5.000.000}.

Sau đó luật ghép nhãn chọn sản phẩm:
- Câu có 1–2 nhãn: sản phẩm phải khớp tất cả.
- Câu có từ 3 nhãn trở lên (n nhãn): sản phẩm phải khớp ít nhất n−1 nhãn, trong đó **mẫu và giá bắt buộc khớp**.
- Size lệch ±0,5 vẫn tính là gần đúng.
- Thứ tự ưu tiên khi xếp hạng: mẫu và loại, rồi giá, rồi màu và size.

### 3.2. Hai hướng được so sánh

1. **Encoder fine-tune để gán nhãn từng từ** (token classification, gán nhãn kiểu BIO). Mỗi từ được gán B-/I-/O cho sáu loại nhãn. Sau đó một bước chuẩn hoá đổi cụm từ thành giá trị trong danh mục, ví dụ "xanh nước biển" → blue, "lebron" → Lebron 19. Có hai cách chuẩn hoá:
   - so khớp chuỗi ký tự theo trigram;
   - so khớp embedding bằng multilingual-e5.
2. **Mô hình ngôn ngữ lớn (LLM)** qua NVIDIA NIM. LLM nhận một system prompt mô tả đúng định dạng JSON cần trả. Lời gọi bật `response_format: json_object` và tắt chế độ suy luận dài, để LLM không trả lời dài dòng.

### 3.3. Các mô hình thử

| Mô hình | Lý do chọn | Kích thước |
|---|---|---|
| `bkai-foundation-models/vietnamese-bi-encoder` | Họ PhoBERT, huấn luyện riêng cho tiếng Việt. Dùng thay cho `vinai/phobert-base`, vốn bị khoá truy cập. | ~135 M tham số, 0,5 GB |
| `intfloat/multilingual-e5-base` | Đa ngôn ngữ, có tiếng Việt, cỡ base, nhanh | ~278 M, 1,1 GB |
| `BAAI/bge-m3` | Đa ngôn ngữ, cỡ large, mạnh nhất trong ba mô hình | ~568 M, 2,3 GB |
| `qwen/qwen4-35b-a3b`, `z-ai/glm-5.3-flash` (NIM) | Đối chứng: LLM không cần huấn luyện | Chạy trên máy chủ NVIDIA |

### 3.4. Dữ liệu

Không có log tìm kiếm thật, nên câu hỏi được **sinh từ chính danh mục**. Câu được ghép từ các cụm nhãn, nên biết chính xác từ nào mang nhãn nào. Mỗi nhãn có ba kho cách diễn đạt:
- **Kho A và kho B:** dùng cho train và dev.
- **Từ đồng nghĩa bổ sung:** thêm ở vòng 2, ví dụ "kicks", "củ", "xanh lam", "đen nhám".
- **Kho NOVEL:** không tập nào khác dùng. Ví dụ "giày đánh bóng rổ", "budget 3tr", "xám khói", "màu mun".

Câu nhiễu mô phỏng cách gõ thật: bỏ dấu, hoặc gõ sai một ký tự.

| Tập | Số câu | Số nhãn | Cách diễn đạt | Nhiễu (bỏ dấu / gõ sai) | Dùng để |
|---|---|---|---|---|---|
| train | 1500 | 4169 | A + B + từ đồng nghĩa | 30% / 10% | Huấn luyện |
| dev | 300 | 810 | như train, khác câu | 30% / 10% | Chọn epoch và learning rate |
| test | 299 | 763* | Kho B (đã gặp từ, câu mới) | 40% / 15% | Kiểm thử |
| **test_novel** | 200 | 519* | **Kho NOVEL (từ chưa từng gặp)** | 40% / 15% | **Kiểm thử chính** |

\* Số nhãn khi chấm điểm. Nhãn hãng và loại được bỏ khi câu đã nêu mẫu, vì mẫu đã ngầm chứa hai thông tin này. Ví dụ, LLM thường không ghi "Nike" khi câu đã có "Lebron 19".

### 3.5. Quy trình huấn luyện

- Tối đa **10 epoch**. Sau mỗi epoch, chấm span-F1 trên dev và **giữ checkpoint có dev tốt nhất**. Dừng sớm nếu 3 epoch liền không cải thiện.
- AdamW, warm-up tuyến tính 10% rồi giảm dần, weight decay 0,01, batch 16.
- Thử nhiều learning rate rồi chọn theo dev:
  - bge-m3 (cỡ large): 1e-5, 2e-5, 3e-5;
  - hai mô hình cỡ base: 3e-5.
- Tập test và test_novel **không bao giờ** được dùng trong huấn luyện.

| Mô hình | LR tốt nhất | Epoch tốt nhất | Dev span-F1 | Thời gian huấn luyện (CPU) |
|---|---|---|---|---|
| bge-m3 | 1e-5 | 4 | 0,998 | ~115 phút (3 LR) |
| vietnamese-bi-encoder | 3e-5 | 5 | 0,998 | 13 phút |
| multilingual-e5-base | 3e-5 | 4 | 0,997 | 17 phút |

Dev gần như đạt tuyệt đối với cả ba mô hình, vì dev dùng cùng kho từ với train. Dev chỉ dùng để chọn checkpoint. **Năng lực thật phải đo bằng test_novel.**

### 3.6. Độ đo

- **Độ chính xác từng nhãn:** chỉ tính trên các câu mà đáp án có nhãn đó. Ví dụ, độ chính xác của "màu" là số câu đoán đúng màu chia cho số câu có màu trong đáp án.
- **Độ chính xác tổng (micro):** tổng số nhãn đúng chia cho tổng số nhãn trong đáp án. Ví dụ (400 + 600 + 900) / (500 + 700 + 1000).
- **Khớp đủ cả câu:** tỉ lệ câu đúng toàn bộ nhãn.
- **Nhãn thừa:** số nhãn mô hình đưa ra mà đáp án không có. Nhãn thừa làm kết quả tìm bị lọc sai.

### 3.7. Kết quả

**Bảng 1. Test_novel (từ chưa gặp), vòng 1 so với vòng 2 (thêm từ đồng nghĩa vào train).** Cả hai vòng được chấm trên cùng một tập.

| Mô hình | Micro vòng 1 | **Micro vòng 2** | Khớp đủ cả câu (v1 → v2) | Nhãn thừa (v1 → v2) | Thời gian/câu |
|---|---|---|---|---|---|
| **bge-m3** | 0,900 | **0,963** | 0,600 → **0,895** | 44 → 4 | ~65 ms |
| multilingual-e5-base | 0,888 | 0,956 | 0,570 → 0,840 | 56 → 13 | ~22 ms |
| vietnamese-bi-encoder | 0,859 | 0,952 | 0,620 → 0,885 | 29 → 4 | ~22 ms |

Mỗi ô lấy kết quả tốt hơn giữa hai cách chuẩn hoá. Ở vòng 1, chuẩn hoá bằng embedding tốt hơn. Ở vòng 2, trigram tốt hơn hoặc bằng.

**Bảng 2. bge-m3 vòng 2, độ chính xác từng nhãn**

| Tập | type | model | brand | colour | size | price | Micro | Khớp đủ cả câu |
|---|---|---|---|---|---|---|---|---|
| test | 0,98 | 0,94 | 0,93 | 0,99 | 1,00 | 1,00 | **0,976** | 0,940 |
| test_novel | 0,99 | 0,99 | 1,00 | 0,79 | 1,00 | 1,00 | **0,963** | 0,895 |

**Bảng 3. LLM đối chứng trên 200 câu test_novel (519 nhãn), so với bge-m3 vòng 2**

| Mô hình | type | model | brand | colour | size | price | **Micro** | Khớp đủ cả câu | Nhãn thừa | Thời gian/câu p50 (p95) |
|---|---|---|---|---|---|---|---|---|---|---|
| glm-5.3-flash (NIM) | 0,99 | 0,99 | 1,00 | 0,95 | 0,99 | 1,00 | **0,987** | 0,975 | 0 | ~4,6 s (28,1 s) |
| qwen4-35b-a3b (NIM) | 0,95 | 0,97 | 1,00 | 0,85 | 1,00 | 1,00 | 0,961 | 0,885 | 6 | ~0,8 s (1,7 s) |
| bge-m3 fine-tune (máy cục bộ) | 0,99 | 0,99 | 1,00 | 0,79 | 1,00 | 1,00 | 0,963 | 0,895 | 4 | ~65 ms |

Cả hai LLM chạy với cùng một system prompt, `temperature = 0`, không có ví dụ huấn luyện riêng (zero-shot). Chấm bằng cùng script và cùng độ đo với Bảng 1–2 (`eval_understanding.py --test test_novel.jsonl`, kết quả ở `results_llm_test_novel.jsonl`). GLM có 1 câu trả về rỗng (tính là sai), không câu nào sai định dạng JSON. Thời gian đo từ máy phát triển qua mạng tới máy chủ NIM, nên phụ thuộc tải của dịch vụ lúc đo.

### 3.8. Nhận xét

- **Bổ sung từ đồng nghĩa vào train là thay đổi hiệu quả nhất.** Với bge-m3, micro trên từ chưa gặp tăng từ 0,900 lên 0,963 và nhãn thừa giảm khoảng 10 lần. Lý do: mô hình học được rằng một nhãn có nhiều cách nói, nên nhận ra cả những cách nói chưa gặp.
- bge-m3 tốt nhất trên test_novel. Ở tập test thường, ba mô hình sát nhau (0,948–0,976), nên tập này phân biệt kém.
- Điểm yếu còn lại là **tên màu chưa gặp** (0,79), ví dụ "xám khói", "màu mun", "xanh coban". Các tên này không có quan hệ chữ với tên màu chuẩn, nên bước chuẩn hoá không đoán được. Hướng khắc phục là bổ sung bảng màu, hoặc dùng LLM làm bước chuẩn hoá dự phòng.
- **GLM-5.3-flash chính xác nhất** (micro 0,987, khớp đủ cả câu 0,975), cao hơn bge-m3 khoảng 2,4 điểm. Phần chênh gần như nằm hết ở **tên màu chưa gặp** (0,95 so với 0,79): LLM có sẵn kiến thức rằng "màu mun" là đen, "xanh coban" là xanh dương. Qwen4 ngang bge-m3 về micro (0,961), nhưng thêm nhiều nhãn thừa hơn và sai màu nhiều hơn.
- Đổi lại, LLM **chậm hơn nhiều**: bge-m3 khoảng 65 ms/câu, Qwen4 khoảng 0,8 s, GLM khoảng 4,6 s (p95 lên tới 28 s). LLM còn phụ thuộc mạng và hạn mức của dịch vụ (đã gặp lỗi 503 khi thử nghiệm), trong khi encoder chạy cục bộ và luôn trả đúng định dạng.

**Lựa chọn:** dùng **bge-m3 fine-tune kết hợp chuẩn hoá trigram**, cấu hình ở `CLUTCH_TAGGER`. Ô tìm kiếm cần trả lời ngay sau mỗi lần gõ, nên độ trễ quan trọng hơn khoảng 2 điểm micro. Nếu không có mô hình, hệ thống tự quay về bộ phân tích theo luật. LLM phù hợp hơn cho bước không cần trả lời tức thì, ví dụ chuẩn hoá tên màu lạ làm phương án dự phòng, hoặc trang tư vấn chọn giày.

## 4. Tìm bằng ảnh

### 4.1. Bài toán và phương pháp

Khách gửi ảnh. Hệ thống mã hoá ảnh thành vector, so cosine với chỉ mục vector của 108 ảnh danh mục (mỗi phối màu một ảnh), rồi trả về các phối màu gần nhất. Chỉ mục được nhân viên dựng lại trên máy chủ (`POST /api/staff/index`). Ảnh của khách không được lưu.

| Bộ mã hoá | Đặc điểm | Kích thước vector | RAM |
|---|---|---|---|
| Histogram màu (RGB 4×4×4) | Không học, chỉ mô tả màu | 64 | ~0 |
| CLIP ViT-B/32 | Học từ cặp ảnh và chữ | 512 | ~0,4 GB |
| DINOv2-small | Tự học trên ảnh, giỏi nhận dáng và chi tiết | 384 | ~0,1 GB trọng số |
| DINOv2-small + đầu chiếu fine-tune | DINOv2 giữ cố định, chỉ huấn luyện một lớp chiếu nhỏ | 384 | +1,6 MB |
| **DINOv2-ft + histogram (kết hợp)** | Vector ghép, điểm = w·cos(dáng) + (1−w)·cos(màu) | 448 | như trên |

### 4.2. Dữ liệu kiểm thử

- **Test biến đổi:** 648 truy vấn sinh từ 108 ảnh danh mục bằng sáu phép biến đổi (cắt, nghiêng, lật, đặt lên nền cảnh, làm mờ, thu nhỏ). Test này dễ vì vẫn là ảnh gốc.
- **Test góc thật:** ảnh chụp góc khác lấy từ trang sản phẩm (nhìn từ trên, từ sau, đế giày), tối đa hai ảnh mỗi phối màu, tổng 133 ảnh cho 69 phối màu.
  - Góc 2: dùng để huấn luyện và chọn trọng số.
  - Góc 3 (62 ảnh): dùng làm test.
- Độ đo: **Top-1** (sản phẩm đúng màu đứng đầu), **Recall@5** (nằm trong 5 kết quả đầu), **Top-1 mẫu** (đúng mẫu, có thể khác màu).

### 4.3. Fine-tune DINOv2

Chỉ có khoảng 250 ảnh, quá ít để huấn luyện lại 22 M tham số. Vì vậy DINOv2 được giữ cố định, và chỉ huấn luyện một đầu chiếu dư (residual): v = chuẩn hoá(x + W₂·GELU(W₁·x)).
- Hàm mất mát là InfoNCE với nhiệt độ 0,05: ảnh truy vấn phải gần ảnh danh mục của đúng phối màu hơn mọi ảnh khác.
- Learning rate 1e-3. Giữ checkpoint có dev Top-1 tốt nhất, dừng sớm sau 10 epoch không cải thiện.
- Có hai cách chia dữ liệu:
  - **theo ảnh:** danh mục cố định, test là góc chụp mới của sản phẩm đã biết;
  - **theo mẫu:** test là mẫu giày chưa từng thấy khi huấn luyện.

### 4.4. Kết quả

**Bảng 4. Test biến đổi (648 truy vấn)**

| Bộ mã hoá | Top-1 | Recall@5 | MRR | Thời gian/ảnh |
|---|---|---|---|---|
| Histogram màu | 0,730 | 0,850 | 0,788 | 2 ms |
| CLIP ViT-B/32 | 0,929 | 0,988 | 0,954 | 72 ms |
| DINOv2-small | **0,981** | 1,000 | 0,989 | 77 ms |

**Bảng 5. Fine-tune đầu chiếu DINOv2**

| Cách chia | Số ảnh test | Top-1 trước | Top-1 sau | Recall@5 trước → sau | Epoch tốt nhất |
|---|---|---|---|---|---|
| Theo ảnh (sản phẩm đã biết) | 65 | 0,262 | **0,415** | 0,523 → 0,692 | 14 |
| Theo mẫu (sản phẩm mới) | 69 | 0,391 | 0,391 | 0,623 → 0,551 | 16 |

**Bảng 6. Test góc thật (góc 3, 62 ảnh, chỉ mục là ảnh danh mục)**

| Bộ mã hoá | Top-1 | Recall@5 | Top-1 mẫu |
|---|---|---|---|
| CLIP ViT-B/32 | 0,387 | — | — |
| DINOv2-small | 0,242 | 0,516 | 0,290 |
| DINOv2-small fine-tune | 0,403 | 0,677 | 0,435 |
| Histogram màu | 0,629 | 0,887 | 0,661 |
| DINOv2 + histogram (w = 0,3) | 0,661 | 0,903 | 0,694 |
| **DINOv2-ft + histogram (w = 0,5)** | **0,742** | **0,919** | **0,774** |

Trọng số w được chọn trên ảnh góc 2, không chọn trên tập test.

### 4.5. Nhận xét

- Hai tập test cho **thứ hạng ngược nhau**. Trên ảnh biến đổi, DINOv2 gần tuyệt đối. Trên ảnh góc thật, DINOv2 chỉ đạt 24%, còn histogram màu đạt 63%. DINOv2 nhận theo **dáng**, mà dáng thay đổi hoàn toàn khi chụp từ trên hay từ đế, trong khi **màu** giữ nguyên ở mọi góc. Như vậy, nếu chỉ dùng test biến đổi thì sẽ đánh giá DINOv2 quá cao.
- Fine-tune giúp rõ khi danh mục cố định (24% → 42%), nhưng **không tổng quát được sang mẫu mới** (39% → 39%). Lớp chiếu học đặc điểm riêng của các sản phẩm trong kho. Khi cửa hàng nhập mẫu mới, cần huấn luyện lại lớp chiếu, mất vài phút.
- Ghép dáng và màu bổ sung cho nhau và cho kết quả tốt nhất: 74% Top-1, 92% nằm trong 5 kết quả đầu.

**Lựa chọn:** dùng **DINOv2-small fine-tune kết hợp histogram màu, w = 0,5** (`dino-ft+hist`). Phương án tốn RAM ít, khoảng 0,1 GB.

**Chưa thực hiện:** hướng dùng mô hình thị giác–ngôn ngữ để đổi ảnh thành nhãn, rồi tìm bằng luật nhãn như tìm chữ. Các mô hình dự kiến là `nemotron-3-nano-omni` và `paligemma` trên NVIDIA NIM. Mã đánh giá đã có (`eval_image_vlm.py`) nhưng chưa chạy được vì dịch vụ NIM lỗi trong thời gian thử nghiệm.

## 5. Tìm bằng giọng nói

### 5.1. Bài toán và phương pháp

Trình duyệt ghi âm WAV 16 kHz và gửi lên máy chủ. Whisper đổi âm thanh thành chữ. **Khách xem và sửa chữ trước khi tìm**. Sau đó câu đi qua đúng luồng tìm chữ ở mục 3.

Whisper được thử thêm cách **gợi ý từ vựng**: đưa danh sách từ của cửa hàng (tên hãng, tên mẫu, "size", "tất", "triệu") vào prompt. Cách này không cần huấn luyện và tự cập nhật khi danh mục thay đổi.

| Mô hình | Tham số | Ghi chú |
|---|---|---|
| whisper-base | 74 M | Nhỏ, nhanh |
| whisper-small | 244 M | Cân bằng |
| whisper-large-v3-turbo | 809 M | Chính xác nhất, chậm |

Mô hình chuyên tiếng Việt PhoWhisper bị khoá truy cập nên không thử được.

### 5.2. Dữ liệu và độ đo

- 100 câu nói sinh từ kho B, đọc bằng giọng tổng hợp tiếng Việt (edge-tts, nhiều giọng).
- **WER:** tỉ lệ lỗi từ, càng thấp càng tốt.
- **Micro nhãn:** chấm theo mục 3.6 sau khi bge-m3 đọc nhãn từ chữ Whisper nghe được. Nếu gõ đúng chữ thì đạt 1,000. Đây là mức trần.

### 5.3. Kết quả

**Bảng 7. Tìm bằng giọng nói (100 câu, 258 nhãn)**

| Whisper | Gợi ý từ vựng | WER ↓ | Micro nhãn | Khớp đủ cả câu | Thời gian/câu (CPU) |
|---|---|---|---|---|---|
| base | không | 0,610 | 0,403 | 0,06 | 0,7 s |
| base | có | 0,551 | 0,523 | 0,18 | 0,6 s |
| small | không | 0,424 | 0,535 | 0,17 | 1,7 s |
| **small** | **có** | **0,291** | **0,674** | **0,38** | **1,9 s** |
| large-v3-turbo | không | 0,302 | 0,667 | 0,30 | 7,4 s |
| large-v3-turbo | có | 0,348 | 0,690 | 0,38 | 7,6 s |

### 5.4. Nhận xét

- Gợi ý từ vựng cải thiện rõ với mô hình nhỏ. Với whisper-small, WER giảm từ 0,42 xuống 0,29, nhãn hãng tăng từ 0,18 lên 0,48, nhãn mẫu từ 0,20 lên 0,51. Ví dụ, mô hình viết đúng "size 44 Adidas" thay vì "Sire 44".
- whisper-small có gợi ý đạt gần bằng large-v3-turbo nhưng nhanh hơn khoảng 4 lần.
- Lỗi còn lại nằm ở bước nghe tên riêng tiếng Anh, ví dụ "Peak Hurricane" thành "Peak Hoodie", "Klay" thành "Clay". Vì vậy bước khách xác nhận lại chữ là cần thiết.

**Lựa chọn:** dùng **whisper-small có gợi ý từ vựng**, cấu hình ở `CLUTCH_ASR_MODEL`. Khi máy chủ có GPU (MPS trên Mac) có thể cân nhắc large-v3-turbo.

## 6. Tổng hợp cấu hình triển khai

| Cách tìm | Mô hình chọn | Kết quả chính | RAM (fp32) |
|---|---|---|---|
| Chữ → nhãn | bge-m3 fine-tune + chuẩn hoá trigram | Micro 0,963 trên từ chưa gặp | ~2,3 GB |
| Xếp hạng phần chữ còn lại | multilingual-e5-base + TF-IDF | — | ~1,1 GB |
| Ảnh | DINOv2-small fine-tune + histogram màu | Top-1 0,742, Recall@5 0,919 trên ảnh góc khác | ~0,1 GB |
| Giọng nói | whisper-small + gợi ý từ vựng | WER 0,29, micro nhãn 0,674 | ~1,0 GB |
| **Tổng** | | | **~4,5 GB** |

Tổng RAM nằm trong ngân sách khoảng 6 GB của máy MacBook M5 16 GB. Nếu cần tiết kiệm, chuyển bge-m3 và Whisper sang fp16 sẽ giảm khoảng một nửa.

## 7. Hạn chế

- Câu hỏi và giọng nói đều là **dữ liệu sinh tự động** từ danh mục và giọng đọc tổng hợp, chưa phải truy vấn và giọng của khách thật. Kết quả thực tế có thể thấp hơn. Khi có log tìm kiếm thật, nên gán nhãn một phần làm tập test bổ sung.
- Test_novel đổi cách nói nhưng vẫn dùng tên sản phẩm của danh mục hiện tại. Mẫu giày mới chỉ được nhận ra khi đã có trong danh mục, qua bước chuẩn hoá.
- Tập test ảnh góc thật nhỏ (62–69 ảnh), nên sai số của Top-1 vào khoảng ±6 điểm phần trăm.
- Thời gian đo trên CPU máy phát triển. Trên M5 với MPS cần đo lại.
- LLM chỉ được đo zero-shot với một prompt, trên một lần chạy. Thời gian phụ thuộc tải của NIM lúc đo, nên p95 của GLM (28 s) có thể khác ở lần đo khác.
- Chưa có kết quả hướng ảnh → nhãn bằng mô hình thị giác–ngôn ngữ, do dịch vụ NIM gián đoạn.

## 8. Tái lập thí nghiệm

| Bước | Lệnh / tệp |
|---|---|
| Sinh dữ liệu câu hỏi | `python tests/search_eval/make_queries.py` (thêm `--voice` để sinh tập giọng nói) |
| Huấn luyện tagger | `python tests/search_eval/train_tagger.py --base BAAI/bge-m3 --lrs 1e-5 2e-5 3e-5` |
| Chấm câu hỏi → nhãn | `python tests/search_eval/eval_understanding.py --llm-n 0 --test test_novel.jsonl` |
| Ảnh | `eval_image.py`, `finetune_dino.py --split photo/model`, `eval_image_fusion.py` |
| Giọng nói | `eval_voice.py --prompt none shop` |
| Kết quả gốc | `tests/search_eval/data/results_*.jsonl`, `data/models/dino-head-*.json` |

Trọng số tagger (0,5–2,3 GB) không nằm trong git và phải huấn luyện lại bằng lệnh trên. Hai đầu chiếu DINOv2 (1,6 MB) có sẵn trong repo.
