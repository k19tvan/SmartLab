# SmartLab · Hợp đồng trạng thái v1

[Kiến trúc, cổng và volume](runtime.md) · [Mã nguồn tham chiếu](https://github.com/k19tvan/SmartLab/tree/952da4a/web_demo)

## Phản hồi hiện có

`GET /api/status` trả HTTP 200 và JSON khi core đọc được trạng thái. Mất camera hoặc thiếu kết quả nhận diện là trạng thái ứng dụng hợp lệ. Ba mẫu bên dưới được tạo qua HTTP handler hiện tại bằng khung ảnh giả, kết quả nhận diện mô phỏng và thời gian mẫu. Dùng chúng làm dữ liệu thử cho CI, mock và dashboard.

| Tình huống | online | camera_online | inference_state | raw_count | Hiển thị |
|---|---|---|---|---|---|
| [Phòng trống](samples/empty.json) | true | true | running | 0 | Video, 0 người |
| [Mất RTSP](samples/offline.json) | false | false | running | null | Mất tín hiệu, số đếm trống |
| [Tắt AI](samples/disabled.json) | true | true | disabled | null | Video gốc, số đếm trống |

Mẫu mất RTSP giả định model đã nạp trước khi camera mất kết nối. Không suy ra trạng thái camera từ trạng thái của model. Để mô phỏng API đọc, trả nguyên JSON mẫu cho `GET /api/status` với `Content-Type: application/json`, `Cache-Control: no-store` và thêm header `X-Release: demo-v1` ở lớp API mới.

### Các trường viewer.js sử dụng

| Trường | Kiểu, đơn vị và cách hiểu |
|---|---|
| `online`, `camera_online` | Boolean. Lần lượt là còn khung hình mới để phát và còn nhận được khung từ nguồn. Core coi khung từ 3 giây trở lên là cũ. |
| `width`, `height`, `source_fps` | Kích thước nguồn theo pixel và tốc độ nguồn theo khung/giây. Có thể là giá trị lần kết nối trước. |
| `observed_at`, `frame_age_seconds` | Thời gian ISO 8601 có múi giờ và tuổi khung theo giây. Cả hai có thể null. |
| `raw_count`, `smoothed_count` | Số nguyên không âm và trung vị 5 giây dạng số. Cho phép null khi thiếu kết quả. Giao diện chỉ dùng số đếm khi online, AI running và raw_count là số nguyên. |
| `inference_state` | Một trong `loading`, `running`, `disabled`, `error`. Nếu AI lỗi và RTSP tốt, tiếp tục phát video gốc. |
| `inference_ms`, `inference_fps`, `inference_fps_limit` | Độ trễ suy luận theo ms, tốc độ thực và giới hạn theo lần/giây. Hai số đo thực có thể null. |
| `model` | Tên model hoặc null khi tắt AI. |

Giữ cả `frames_published`, `median_window_seconds`, `imgsz`, `confidence` và `history` khi chuyển tiếp JSON. Đối tượng `history` có `writer_status`, `last_commit_at` (Unix giây hoặc null) và `write_error`. Hạn chế tính theo thời gian của mẫu bằng cách thay timestamp khi tạo dữ liệu kiểm tra độ mới.

### Kiểm tra dữ liệu và video qua core

| GET | Kết quả cần thử |
|---|---|
| `/snapshot.jpg`, `/stream.mjpg` | JPEG và multipart MJPEG. Khi thiếu ảnh mới, kiểm tra trạng thái mất kết nối và khả năng nối lại. |
| `/api/history/meta`, `/api/history`, `/api/history/rows`, `/api/history/export.csv` | Khoảng truy vấn dùng Unix giây, gồm start và loại end. CSV giữ 0, để trống giá trị thiếu. |
| `/api/recordings` | Danh sách cặp [start, end] theo Unix **mili giây**, sắp theo thời gian. |
| `/recordings/<start>-<end>.mp4` | 200 nếu lấy toàn bộ, 206 cho Range hợp lệ, 416 nếu vượt kích thước và 404 nếu clip không còn. |

## API v2 và quan sát phát hành

- FastAPI gọi `CORE_URL/api/status` bằng HTTP có timeout. Chuyển tiếp dữ liệu thành công, trả 503 nếu core không khả dụng và 504 nếu quá thời gian. Không trả lại số đếm cũ. Gắn `X-Release` bằng mã phiên bản build cả khi trả lỗi. Chỉ bật biến thể cố ý trả 500 trong staging.
- V2 bổ sung `data_quality` và giữ các trường v1. Ưu tiên `offline` khi `camera_online=false`, `valid` khi có kết quả hợp lệ kể cả 0, còn lại là `unavailable`. Test cả v1 và v2 với cùng UI.
- Probe nội bộ `/livez` kiểm tra tiến trình, `/readyz` kiểm tra khả năng phục vụ theo vai trò. Trạng thái mất RTSP hay tắt AI vẫn đọc được bằng API. Tách lỗi camera khỏi lỗi phát hành API.
- TV1 xuất `/metrics` trên API gồm counter `smartlab_http_requests_total` và histogram `smartlab_http_request_duration_seconds`. Dùng nhãn `app="smartlab-api"`, `route="/api/status"`, `code="200"` hoặc mã thực. Có bucket 0,3 giây. TV4 gắn `revision` khi scrape theo nhãn pod `rollouts-pod-template-hash`. TV3 truyền hash Latest vào AnalysisTemplate. `X-Release` là thông tin build, khác với hash của pod template.
- Core xuất `smartlab_camera_up`, `smartlab_inference_error`, `smartlab_history_last_commit_seconds` và `smartlab_last_clip_end_seconds` tại `/metrics`. Hai mốc cuối là Unix giây, bằng 0 nếu chưa có dữ liệu. TV4 cần thu được dữ liệu này ngay cả khi trình duyệt đóng. Ở staging chạy `--no-detect`, trạng thái disabled là dự kiến.
- Mức thử ban đầu là 10 request/giây trong 120 giây mỗi bước. Ở mức canary 10% dự kiến chỉ có khoảng 120 request v2. TV4 đo đúng revision thử và kiểm tra số lượng thực. Dưới 100 mẫu hoặc thiếu chuỗi thì tạm dừng, lỗi truy vấn cần báo riêng. Khi đủ mẫu, yêu cầu tỷ lệ 5xx dưới 1% và p95 dưới 300 ms. TV3 và TV4 hiệu chỉnh theo kết quả v1 trước khi dùng để quyết định phát hành.
