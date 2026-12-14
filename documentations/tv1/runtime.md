# SmartLab · Bàn giao kiến trúc ứng dụng v1

[Chạy Compose và xem kết quả](README.md) · [Hợp đồng và dữ liệu mẫu](api-contract.md)

## Trước khi tách

```mermaid
flowchart LR
  U[Trình duyệt] --> P[Python HTTP + UI + trạng thái + xử lý ảnh]
  C[RTSP] --> P
  C --> R[Recorder FFmpeg]
  R --> V[(MP4)]
  P --> H[(SQLite)]
  V --> P
```

Thay đổi cách trả trạng thái trước đây có thể buộc tiến trình đọc camera và nạp YOLO khởi động lại. Bản Compose tách riêng đường đọc trạng thái. Nginx chuyển các tệp lớn và MJPEG thẳng tới core, tránh đưa luồng dài qua API canary.

## Bản Compose

Chỉ web công bố cổng `127.0.0.1:7474` trên máy thử. Core dùng `smartlab-core:7474` trong mạng riêng của container. Không gán hostPort cho core trên K3s.

```mermaid
flowchart LR
  U[Trình duyệt] --> W[Nginx 8080]
  W -->|/api/status| A[FastAPI 8000]
  A -->|HTTP nội bộ| C[Core 7474]
  W -->|MJPEG, JPEG, CSV, MP4, lịch sử| C
  F[FFmpeg testsrc2] --> M[MediaMTX RTSP]
  M --> C
  M --> R[Recorder]
  C --> H[(history)]
  R --> V[(videos)]
  V -->|chỉ đọc| C
```

Trong lab, RTSP camera thay cho nguồn MediaMTX. Khi mất tín hiệu, API vẫn mô tả được trạng thái thiết bị. Probe không phụ thuộc việc đếm được người. Core trả 200 ở `/livez` và `/readyz` khi HTTP đã phục vụ sau bước mở SQLite. API kiểm tra đọc được trạng thái core ở `/readyz`.

## Bốn quyết định cần xác nhận trước khi ghép

| Ai xác nhận | Đề xuất v1 | Đầu ra bên nhận |
|---|---|---|
| Cả nhóm, TV1 và TV3 | Staging dùng MediaMTX, clip H.264 thử và core chạy `--no-detect`. Lab dùng YOLO26x cục bộ nếu được cấp GPU. | Xác nhận đề bài có bắt buộc API YOLO ngoài hay không. Nếu bắt buộc, TV1 lấy mẫu request/response thật trước khi viết client. TV3 cấp Secret, DNS và quyền kết nối. |
| TV2 và TV3 | Repo ứng dụng hiện tại giữ `web_demo/`. Repo `smartlab-gitops` quản lý `env/staging/values.yaml` và `env/lab/values.yaml`. | TV3 cung cấp values mẫu. TV2 xác nhận tên ECR, đường dẫn cập nhật digest, nhánh và người duyệt. |
| TV1 và TV3 | Chỉ canary API đọc trạng thái. Core và recorder mỗi loại một bản chạy, dùng hai PVC riêng trên cùng node. | TV3 xác nhận tên Service, cổng, mount, dung lượng, quyền truy cập và GPU có thể cấp cho pod lab. |
| TV1, TV3 và TV4 | TV1 xuất số đo, TV4 gắn revision từ pod, TV3 dùng truy vấn của TV4 trong AnalysisTemplate. | Cùng kiểm tra một chuỗi số đo thật của v1 trước khi cố định ngưỡng. |

## Đích tích hợp K3s với TV2–TV4

```mermaid
flowchart LR
  Client[Trình duyệt / k6] --> T[Traefik]
  T -->|UI| W[web 8080]
  T -->|GET /api/status| S[stable / canary]
  S --> A[api 8000]
  A -->|GET /api/status nội bộ| C[core 7474]
  T -->|MJPEG, ảnh, lịch sử, MP4| C
  Camera[RTSP thật hoặc MediaMTX] --> C
  Camera --> R[recorder]
  C -->|ghi| H[(history-pvc)]
  R -->|ghi MP4| V[(video-pvc)]
  V -->|đọc| C
  H -->|đọc| B[Backup mỗi 6 giờ]
  B -->|snapshot SQLite| S3[(S3)]
```

**Quy tắc route** áp dụng cho cả Nginx khi thử Compose và Traefik khi lên K3s. Dùng cùng origin cho trình duyệt. Ưu tiên khớp chính xác `/api/status`, tiếp theo là route dữ liệu, cuối cùng mới tới web tĩnh. Tắt buffering cho MJPEG và chuyển tiếp Range cho MP4. Chỉ thu thập `/metrics` và probe qua mạng nội bộ.

| Đường dẫn từ trình duyệt | Đích |
|---|---|
| `/api/status` | Compose tới `smartlab-api:8000`. K3s tới hai Service `api-stable`, `api-canary` của cùng một Rollout. |
| `/api/history` và các đường dẫn con, `/api/recordings`, `/recordings/*`, `/snapshot.jpg`, `/stream.mjpg` | `smartlab-core:7474` |
| `/` và file giao diện | `smartlab-web:8080` |

API gọi thẳng DNS của core. Không gọi ngược URL Traefik vì sẽ tạo vòng lặp. Khi thử API v2, chỉ image API đổi digest. TV1 ghi lại thời gian chạy hoặc UID của core và recorder cùng mốc clip và mẫu SQLite trước/sau để chứng minh tính liên tục.

## Bốn image ứng dụng do TV1 bàn giao

Build context là gốc repo ứng dụng. Dockerfile đặt dưới `containers/`. Mỗi image chỉ sao chép thư mục cần thiết. Loại trừ bí mật, output, checkpoint và môi trường ảo khỏi build context bằng `.dockerignore`. Thư mục làm việc Python là `/app`, với nội dung `web_demo/` đặt trực tiếp bên trong.

| Image / Dockerfile | Lệnh chạy | Cấu hình và dữ liệu |
|---|---|---|
| `smartlab-web` · `web.Dockerfile` | `nginx -g 'daemon off;'` trên 8080 | Chỉ HTML, CSS, JS và assets trong `web_demo/web/camera_viewer/`. Không mount dữ liệu camera. |
| `smartlab-api` · `api.Dockerfile` | `uvicorn services.api.main:app --host 0.0.0.0 --port 8000` | `CORE_URL=http://smartlab-core:7474`, `RELEASE=<git-sha>`, `APP_ENV=staging\|lab`, `API_VERSION=v1/v2`, `STAGING_FORCE_500=0/1`. Không có khóa camera hay quyền ghi. |
| `smartlab-core` · `core.Dockerfile` | `python -m web.camera_viewer.server --host 0.0.0.0 --port 7474 --runtime-dir /data/history --no-detect` | `CAMERA_RTSP_URL`. Lab thay `--no-detect` bằng `--gpu-uuid <UUID-được-cấp>`, mount checkpoint chỉ đọc ở `/app/models/yolo26x.pt`. |
| `smartlab-recorder` · `recorder.Dockerfile` | `python -m src.recordings` | `CAMERA_RTSP_URL`. Có FFmpeg, chạy nền, không mở cổng HTTP. |

Compose staging dùng Python 3.11, OpenCV headless 4.12.0.88, NumPy 2.2.6, recorder FFmpeg 7.1.6 và Nginx 1.31.3 trong lần kiểm tra. Ảnh nền slim và alpine có thể thay đổi, TV2 lưu digest khi phát hành. Lab thêm Torch 2.6.0 cu124, torchvision 0.21.0 và Ultralytics headless 8.4.208. Phiên bản tham chiếu đo trên server demo ngày 13/12/2026 là Python 3.12.3, Torch 2.6.0+cu124, CUDA runtime của Torch 12.4 và FFmpeg 6.1.1. Chỉ core lab cần GPU cho lựa chọn YOLO cục bộ. Staging phải chạy được khi không có GPU. URL RTSP cấp từ Secret cho core và recorder. Với repo GitHub, cả hai đọc biến môi trường. Trong checkout lab cũ, recorder còn đọc file cấu hình ngoài repo.

| Volume | Đường dẫn | Quyền và vòng đời |
|---|---|---|
| `history-pvc` | `/data/history/history.sqlite3` | Core ghi, job backup đọc từ thư mục mount riêng. Chỉ một writer. Không gắn thời hạn video cho SQLite. |
| `video-pvc` | `/app/output/camera_web/recordings` | Recorder ghi và dọn clip, core chỉ đọc. Giữ 7 ngày (168 giờ). Ở 0,75 Mbps, mỗi camera cần khoảng 56,7 GB. Đề xuất 80 GiB mỗi camera để dự phòng. |

Volume Compose `history` và `videos` tương ứng với hai PVC trên. Core còn ghi `service.json` trong `/data/history`. Recorder ghi tạm ở `.pending/`, đổi tên nguyên tử khi đóng đoạn, xóa file dở khi khởi động dưới khóa writer. Đường dẫn video hiện cố định theo thư mục làm việc, tách biệt với `--runtime-dir`. Staging và lab dùng PVC và Secret riêng. Web dùng RollingUpdate. Core và recorder dùng Recreate, một replica mỗi loại. Dữ liệu video trên một node có thể mất nếu hỏng ổ. Snapshot SQLite trên S3 phục hồi lịch sử đếm người.

## Ba đầu việc có thể bắt đầu ngay

- **TV2** chạy `cd web_demo` rồi `python -m unittest discover -s tests -v`. Dùng image thử để kiểm tra OIDC/ECR. Dùng Dockerfile trong `containers/` để xuất bốn digest theo SHA. Quy ước đề xuất trong values là `images.api.repository` và `images.api.digest`, tương tự cho web, core, recorder. TV2 mở PR lên staging, sau đó dùng lại digest đã được duyệt cho lab. Nếu đổi thư viện chung, build lại mọi image phụ thuộc. TV4 phụ trách đóng gói backup, cần thống nhất chỗ lưu image này riêng với TV2.
- **TV3** dùng mock trả mẫu JSON trong [hợp đồng](api-contract.md) để render chart, thử route, selector và PVC. Giữ 100% stable ở v1. Bản v2 tốt đi qua 10%, 30%, 50%, 100%. Với bản lỗi, hủy rollout và xác nhận traffic quay về stable, sau đó đồng bộ Git về digest đã biết tốt.
- **TV4** dùng cùng mẫu JSON để thử dashboard, k6 và cảnh báo. Chuẩn bị SQLite mẫu để thử Online Backup API, checksum và restore vào thư mục mới. Lịch dự kiến mỗi 6 giờ, múi giờ Asia/Ho_Chi_Minh, tránh job chồng nhau. Mục tiêu thử là RPO 6 giờ và RTO 30 phút. Đo thời điểm bản ghi gần nhất phục hồi được và thời gian phục hồi thực tế.

**Điều kiện nghiệm thu tích hợp**. Từ một commit, TV2 chỉ ra digest và diff GitOps. TV3 chỉ ra pod và route nhận đúng phiên bản, TV4 lọc được số đo theo revision. TV1 đối chiếu header với commit, thử video, CSV, tua MP4 và kiểm tra dữ liệu sau restart. Nhóm thử cả trường hợp mất camera, lỗi AI và bản API gây 500 trên staging.
