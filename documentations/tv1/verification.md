# Biên bản kiểm tra TV1 · 13/12/2026

Đo trong project Compose riêng, hai volume thử và RTSP H.264 tổng hợp. Cổng thử chỉ mở loopback. Bản web lab vẫn trả HTTP 200 trong lần kiểm tra. Không sao chép video lab. Kết quả áp dụng cho lần thử này.

| Mã | Hạng mục | Bằng chứng |
|---|---|---|
| APP-01 | Hợp đồng | [Ba mẫu JSON và các trường UI](api-contract.md). Test so sánh nguyên JSON v1 và v2, gồm số 0 và null. |
| APP-02 | Phụ thuộc | [Bảng lệnh, cổng, phiên bản và volume](runtime.md). |
| APP-03 | Đóng gói | Build thành công bốn image ứng dụng cùng target GPU. MediaMTX nhận H.264 960×540, 15 FPS. Cả core và recorder đọc bằng RTSP TCP. |
| APP-04 | Web và API | Chromium mở web qua Nginx. API v1 trả 200, X-Release dev-v1. Probe API live và ready trả true. Core xuất chỉ số camera, lỗi AI và hai mốc ghi. |
| APP-05 | Dữ liệu | JPEG, MJPEG, CSV, lịch sử và MP4 qua Nginx đều đọc được. Range 0–31 nhận 206 và ftyp. Bắt đầu ở cuối tệp nhận 416. Chromium phát được video, tự chuyển clip và gợi ý mốc tiếp theo khi khuyết đoạn. |
| APP-06 | GPU | YOLO26x chạy cả trực tiếp và trong Docker. [Mẫu đo bên dưới](#gpu). Staging chạy CPU, trạng thái disabled và hai số đếm null. |
| APP-07 | Phiên bản | X-Release demo-v2 trả 200 và unavailable khi tắt AI. staging-bad trả 500 với đúng header. Đọc được 26 phản hồi 500 ở counter tại thời điểm scrape. Test xác nhận cấm cờ lỗi ở lab và v1. Đã trả lại bản tốt. |
| APP-08 | Liên tục | [Script](../../ops/tv1/continuity.py) so sánh ID, thời điểm khởi động, clip, mẫu cũ và mới. Dữ liệu được ghi bằng v1 trước khi chuyển API v2. |
| APP-09 | Sự cố | Dừng sample làm camera offline và số đếm null, vẫn tua được clip đã đóng. Bật lại nguồn, hình tự trở lại và có clip mới. Test lỗi inference xác nhận còn hình gốc và không dùng lại số đếm cũ. |
| APP-10 | Restart | Thiếu 2 giây khi restart hai tiến trình. SQLite không trùng. Tệp part-99999999.mp4 mô phỏng ghi dở đã được dọn. Thử mốc 72 giờ theo kế hoạch cũ và chính sách 7 ngày hiện hành bằng tệp giả. |
| APP-11 | Kiến trúc | [Sơ đồ trước, sau và đích K3s](runtime.md), [quy trình chạy lại](README.md). |
| APP-12 | Demo | [Video 240 giây có chú thích](evidence/demo-4min.mp4), [clip dự phòng](evidence/playback-backup.mp4) và [ảnh kiểm tra](evidence/). |

30 test core, giao diện HTTP và lưu trữ cùng 4 test FastAPI đều qua ở local và trong image Python 3.11. Dòng `History import failed: OSError` do test cố ý mô phỏng lỗi đọc tệp. Hình ảnh kiểm tra được chụp qua Chromium với nguồn tổng hợp.

## Đối chiếu thời gian

| Thời điểm | Core / recorder (ID rút gọn) | Mẫu cuối (s) | Tổng mẫu | Cuối clip mới nhất (ms) |
|---|---|---:|---:|---:|
| dev-v1 | 38585c49946a / 870c7ad80308 | 1797157824 | 120 | 1797157797206 |
| demo-v2 | 38585c49946a / 870c7ad80308 | 1797157849 | 145 | 1797157827206 |
| Trước restart | 38585c49946a / 870c7ad80308 | 1797158045 | 341 | 1797158034778 |
| Sau restart | 38585c49946a / 870c7ad80308 | 1797158100 | 394 | 1797158090778 |

Khi đổi API, cả hai giá trị StartedAt giữ nguyên lần lượt là 10:28:23 và 10:28:25 UTC. Có thêm 25 mẫu trong 25 giây, CSV sau chuyển có 145 dòng dữ liệu. Server yêu cầu gỡ container API thử trước khi tạo lại vì quy tắc tên tạm. Đây là phép thử tính liên tục của core và recorder. API có thể gián đoạn ngắn. Chưa thử phân phối traffic qua Argo Rollouts.

Sau khi chủ động ngắt và mở lại RTSP, recorder đã tự chạy lại. Khi restart cả hai, StartedAt đổi thành 10:34:09 và 10:34:18 UTC dù ID giữ nguyên. Chênh lệch 55 giây có 53 mẫu mới. Kiểm tra trực tiếp sau đó bằng SQL trả 396 mẫu, 0 trùng, 2 giây thiếu và `PRAGMA quick_check = ok`. Hai clip hoàn tất quanh lần restart cách nhau 25 giây. Đoạn MP4 đang ghi có thể mất khi restart. Trong kiểm tra, SQLite vẫn có mẫu offline khi camera mất kết nối và core còn chạy.

Trong phép thử riêng, gỡ toàn bộ container bằng `docker compose down` rồi dựng lại với cùng volume. Mốc ghi tăng từ 568 lên 619 mẫu trong 55 giây, thiếu thêm 4 giây. Script đọc được clip và mẫu cũ, xác nhận ID mới của hai tiến trình. Kiểm tra SQL cuối cùng cho 620 mẫu, không trùng, tổng cộng thiếu 6 giây qua cả hai lần dừng.

## GPU

GPU Quadro RTX 8000, thiết bị 0 bên trong worker. VRAM trống thấp nhất trong ba lần kiểm tra trước khi chạy là 37.041 MiB. Khóa GPU được giữ trong suốt phép đo. Giới hạn đặt trước 5 FPS, ảnh đầu vào YOLO 1280, FP32, ngưỡng 0,35. Mỗi giây lấy một lần đọc trạng thái. Các số dưới đây là mẫu tức thời và không đo đỉnh VRAM.

```text
native Python 3.12.3 / Torch 2.6.0+cu124 / YOLO26x
load + warmup   8.905 s
inference_fps   4.6   4.8   5.0   4.9   5.0   5.1   4.9   5.0   5.0   5.0
inference_ms  129.2 135.0  62.1 131.1  64.8  58.4 129.1 134.1 119.1  60.9
VRAM (MiB)     1086  1086  1086  1086  1086  1086  1086  1086  1086  1086
raw_count         0     0     0     0     0     0     0     0     0     0
container Python 3.11 / Torch 2.6.0+cu124 / OpenCV 4.12.0 / Ultralytics 8.4.208
load + warmup  10.125 s
running / raw_count 0 / inference_ms 59.5 / inference_fps 5.3 (early sample)
```

Trung bình 10 lần đọc trực tiếp đạt 4,93 FPS. Mẫu cửa sổ ngắn có thể vượt mức đặt 5 FPS. Kiểm tra Docker dùng riêng core GPU với checkpoint chỉ đọc, nối vào MediaMTX của project thử. Độ chính xác đếm người cần được đo riêng trên dữ liệu có nhãn. Dung lượng 7 ngày là ước tính theo bitrate, chưa thực hiện chạy bền 168 giờ.

## Trình tự demo công khai với nguồn tổng hợp

- 00:00–00:40 mở camera mẫu và sơ đồ các dịch vụ.
- 00:40–01:40 xem lịch sử, phát lại, Range và thời gian lưu.
- 01:40–02:20 so sánh v1, v2, mốc SQLite và clip.
- 02:20–03:20 thử lỗi API, mất RTSP, phục hồi và restart.
- 03:20–04:00 đọc kết quả GPU và bàn giao các thành viên.

<a id="kiem-tra-lai"></a>
## Kiểm tra lại theo hai bản kế hoạch

Kết quả APP bên trên thuộc bản 20 ngày, chạy YOLO26x cục bộ. Tài liệu tổng quan và chi tiết 4 tuần mô tả một kiến trúc khác. FastAPI trong nhánh này chỉ đọc trạng thái core. API này không nhận ảnh để suy luận.

| Mục trong kế hoạch 4 tuần | Kết quả đối chiếu mã nguồn | Còn thiếu nếu nhóm chọn YOLO qua URL |
|---|---|---|
| G1-TV1 | Một phần. Đã phân biệt 0 và null ở API trạng thái. | URL và đặc tả thật của bên cung cấp, quyền gửi ảnh, xác thực, định dạng ảnh, giới hạn tần suất, mẫu request/response thực và quy ước tọa độ. |
| G2-TV1 | Đã thử core CPU, JPEG thật và YOLO26x qua HTTP tại lab. Có giới hạn tần suất, thời gian chờ và loại bỏ ảnh cũ. | [Thử lại từ Pod đích](runtime.md#tích-hợp-từ-xa-trên-máy-không-có-gpu) với Secret và đường mạng được cấp. |
| G3-TV1 | [Kiểm thử tự động](../../web_demo/tests/test_remote_yolo.py) cho thời gian chờ, phản hồi không hợp lệ, HTTP 429, chuyển hướng và phục hồi. | Đo ảnh hưởng khi mất dịch vụ trên staging, đối chiếu cảnh báo và độ liên tục của recorder. |
| G4-TV1 | Một phần. Đã có hướng dẫn và thử triển khai riêng web trên Compose. | PR chỉ thay nhãn web, thử tắt rồi bật dịch vụ YOLO và xác minh ghi hình xuyên suốt. |

Chưa có bằng chứng cả nhóm nghiệm thu sáu mốc. Các hạng mục cần ghép gồm hợp đồng chung, ECR và Helm, triển khai staging, canary có tải, rollback và khôi phục, cuối cùng là diễn tập bảo vệ. Thông tin trên repo chứng minh đã chia sẻ tài liệu, chưa xác nhận từng thành viên đã tích hợp.

### Kết quả chạy lại

- Bốn image Compose build thành công. Probe live, ready và metrics của API cùng core đều trả 200. Thay riêng API v1 bằng v2, SQLite tăng từ 36 lên 74 mẫu trong 38 giây. Không khuyết giây nào trong khoảng này. Bản lỗi trả 500 kèm X-Release audit-bad.
- Ngắt nguồn mẫu làm data_quality chuyển sang offline. Vẫn đọc được MP4 cũ, nguồn hoạt động trở lại thì có clip mới. Lần restart này có thêm 55 mẫu trong 56 giây, thiếu 1 giây. SQL kiểm tra không phát hiện timestamp trùng, quick_check trả ok.
- Tái hiện lỗi trung vị cũ khi nối lại trong cùng giây. Core đã xóa bộ nhớ trung vị và FPS khi ngắt kết nối. Bổ sung test lỗi suy luận sau một lần đếm thành công. Phép kiểm tra liên tục dùng số mẫu trong khoảng đo, tránh trường hợp nhập dữ liệu cũ che mất khoảng trống.
- Đã chạy 37 test gồm 32 test core, 4 test API và 1 test phép đo liên tục ở local và Docker. Kết quả 34 test ở phần trên là lần chạy trước khi bổ sung ba ca.
- Bản quay nội bộ dùng giao diện thật, lịch sử và bản ghi phòng lab. Phần so sánh v2 đọc cùng nguồn qua tiến trình thử riêng. Không đưa hình ảnh lab vào kho công khai. Cần phân biệt thời gian do máy chủ ghi với dấu giờ trên ảnh camera.

### Thử bằng tệp H.264 và thay riêng web

- Dùng tệp H.264 tổng hợp 960 × 540 dài 30 giây phát lặp qua MediaMTX từ một container thử độc lập. Xác nhận hai kết nối đọc RTSP TCP. Khi đổi API, số mẫu tăng từ 343 lên 381 trong 38 giây. ID và thời điểm khởi động core và recorder không đổi. Đọc được clip cũ, có clip mới và không thiếu mẫu trong khoảng đo.
- Trên nguồn thử, thay nhãn `Vision Console` bằng `Web v2`. Chỉ build và thay `smartlab-web`. HTML trả nhãn mới, API vẫn trả release `audit-check`. Số mẫu tăng từ 429 lên 468 trong 39 giây. Mốc cuối clip tăng 30 giây. ID và StartedAt của cả core và recorder giữ nguyên. Đây là phép thử ở Compose, chưa xác minh pipeline lọc thay đổi theo đường dẫn.

Xem [lịch tích hợp 7 ngày](week.md) để ghép những phần còn lại với nhóm.
