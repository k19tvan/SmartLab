![SmartLab · Đếm người và phân tích hiện diện trong phòng lab](.github/assets/cover.png)

<p align="center">
  <a href="https://github.com/k19tvan/smartlab-app/actions/workflows/ci.yml"><img src="https://github.com/k19tvan/smartlab-app/actions/workflows/ci.yml/badge.svg?branch=main" alt="Kiểm thử ứng dụng trên main"></a>
  <a href="#demo">Giao diện</a> ·
  <a href="#architecture">Kiến trúc</a> ·
  <a href="#start">Chạy thử</a> ·
  <a href="#devops">DevOps</a> ·
  <a href="#docs">Tài liệu</a>
</p>

# SmartLab

**Phòng lab đang có bao nhiêu người? Khung giờ nào thường đông nhất?** SmartLab dùng camera RTSP và YOLO26x để đếm người, lưu số liệu từng giây và cho phép xem lại video tại thời điểm cần đối chiếu.

<a id="demo"></a>
## Từ hình ảnh trực tiếp đến lịch sử sử dụng phòng

[![Camera trực tiếp trên giao diện SmartLab với bảy khung nhận diện](.github/assets/camera.jpg)](.github/assets/camera.jpg)

| [Phân tích hiện diện · mở toàn màn hình](.github/assets/analytics.png) | [Xem lại · mở toàn màn hình](.github/assets/playback.jpg) |
| :---: | :---: |
| [![Biểu đồ hiện diện trong 24 giờ](.github/assets/trend.png)](.github/assets/analytics.png) | [![Trình phát video và thanh chọn thời điểm](.github/assets/playback.jpg)](.github/assets/playback.jpg) |
| Chọn khoảng thời gian, đọc xu hướng và xuất CSV. | Chọn thời điểm để đối chiếu với video đã ghi. |

<sub>Ảnh chụp từ giao diện SmartLab. YOLO26x phát hiện 7 người trong cảnh phòng lab do AI tạo. Lịch sử, video phát lại và chỉ số vận hành dùng dữ liệu mô phỏng. Các ảnh này không chứa hình người từ camera thật.</sub>

### Chọn repo theo mục đích

| Repo | Phạm vi | Bắt đầu từ |
| --- | --- | --- |
| **SmartLab** · repo hiện tại | Tổng quan, thiết kế ban đầu và Web demo chạy trên một máy | [Hướng dẫn Web demo](web_demo/README.md) |
| **[smartlab-app](https://github.com/k19tvan/smartlab-app)** | Ứng dụng tách dịch vụ, Docker Compose, giao tiếp với API YOLO và kiểm thử | [Chạy thử không cần camera](https://github.com/k19tvan/smartlab-app#quickstart) |
| **[smartlab-gitops](https://github.com/k19tvan/smartlab-gitops)** · riêng tư | Hạ tầng AWS, cấu hình Helm, giám sát và quy trình phát hành | [Hướng dẫn vận hành](https://github.com/k19tvan/smartlab-gitops#release) · cần quyền truy cập |

<a id="architecture"></a>
## Kiến trúc ứng dụng trên Amazon EKS

```mermaid
flowchart TD
  C["Camera RTSP"] --> R["Relay · chia sẻ một luồng"]
  R --> A["Core · OpenCV"]
  R --> F["Recorder · FFmpeg"]
  A -->|JPEG| Y["API YOLO26x"]
  Y -->|Khung và độ tin cậy| A
  A --> D[("SQLite trên EBS")]
  D -->|Backup định kỳ| S[("Amazon S3")]
  F --> V[("Video MP4 trên EFS")]
  V -->|Phát lại| A
  A -->|MJPEG, JSON, CSV và MP4| W["Web · Nginx"]
  W --> L["ALB · HTTPS"]
  L --> U["Trình duyệt"]
```

1. **Thu hình.** Relay chia sẻ luồng RTSP cho Core và Recorder. Số người xem Web tăng vẫn chỉ cần một phiên từ relay đến camera.
2. **Đếm người.** Core gửi ảnh JPEG cho YOLO, lọc lớp người và đưa tọa độ về khung hình gốc. Giao diện hiển thị số đếm hiện tại và trung vị 5 giây.
3. **Lưu lịch sử.** Core lấy mẫu mỗi giây vào SQLite. Mỗi mẫu có thể mang số đếm hợp lệ hoặc ghi nhận tình trạng thiếu kết quả.
4. **Đối chiếu video.** Recorder ghi từng đoạn MP4 khoảng 30 giây. Trình duyệt tra chỉ mục thời gian và đọc phần video cần phát qua HTTP Range. Cấu hình mặc định giữ video 72 giờ, còn lịch sử số đếm được lưu riêng.

### Đọc đúng biểu đồ

| Chỉ số | Diễn giải |
| --- | --- |
| Số người hiện diện | Số người mô hình nhìn thấy trong cùng một khung hình. Một người ngồi cả giờ vẫn góp vào nhiều mẫu |
| Người-phút | Tổng số đếm trên các giây hợp lệ chia 60. Ví dụ 4 người trong 15 phút tạo ra 60 người-phút |
| Độ phủ | Số giây có kết quả hợp lệ chia cho tổng số giây đã chọn. Cần xem độ phủ khi so sánh hai khoảng thời gian |

> [!NOTE]
> **Phòng trống và mất tín hiệu là hai trường hợp khác nhau.** Số `0` cho biết mô hình đã xử lý ảnh và không phát hiện người. Giá trị `null` cho biết thiếu kết quả hợp lệ. Khi YOLO tạm ngừng phản hồi, Recorder vẫn có thể ghi nếu luồng RTSP còn hoạt động.

<a id="start"></a>
## Chạy thử

### Chưa có camera hoặc GPU

Dùng Git, Python 3.11+ và Docker Compose v2 hỗ trợ `!override`. Bài kiểm tra sau dựng nguồn RTSP và dịch vụ suy luận giả lập, kiểm tra luồng xử lý rồi tự dọn các container thử nghiệm.

```bash
git clone https://github.com/k19tvan/smartlab-app.git
cd smartlab-app
python3 ops/compose_check.py .
```

### Đã có camera RTSP

Chạy Web demo trong repo này để xác nhận kết nối trên Linux với Python 3.11 hoặc 3.12. Chế độ `--no-detect` chỉ xem hình. Nhập địa chỉ camera khi Bash yêu cầu để tránh ghi URL vào lịch sử lệnh.

```bash
git clone https://github.com/k19tvan/SmartLab.git
cd SmartLab/web_demo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
read -rsp 'RTSP URL ' CAMERA_RTSP_URL && echo
export CAMERA_RTSP_URL
python -m web.camera_viewer.server --host 127.0.0.1 --port 15044 --no-detect
```

Mở [Web demo trên máy cục bộ](http://127.0.0.1:15044/) và kiểm tra [trạng thái camera](http://127.0.0.1:15044/api/status). Để bật đếm người, làm theo [hướng dẫn cài PyTorch, tải checkpoint và chọn GPU NVIDIA](web_demo/README.md). Web demo nạp mô hình trực tiếp, còn bản Docker Compose gọi một dịch vụ suy luận qua HTTP.

**Muốn xem lại video?** Cài FFmpeg, dùng luồng H.264 và chạy `python -m src.recordings` từ terminal thứ hai với cùng môi trường và biến camera. Nếu camera giới hạn một phiên, trỏ cả hai tiến trình tới relay. Chỉ chia sẻ giao diện với người được cấp quyền.

<a id="devops"></a>
## Nền tảng và quy trình phát hành

| Lớp | Công cụ | Vai trò |
| --- | --- | --- |
| Giao diện | HTML, CSS, JavaScript, Apache ECharts, Nginx | Xem trực tiếp, lọc lịch sử, vẽ biểu đồ và phát MP4 |
| Xử lý hình ảnh | Python, OpenCV, YOLO26x, MediaMTX, FFmpeg | Nhận luồng, suy luận và ghi video |
| Kiểm thử và đóng gói | Docker Compose, GitHub Actions, Amazon ECR | Kiểm tra dịch vụ độc lập, chạy tích hợp với dữ liệu mẫu và lưu image |
| Triển khai | Terraform, Amazon EKS, Helm, Argo CD, Argo Rollouts, ALB | Quản lý hạ tầng, đồng bộ cấu hình và điều phối Canary |
| Dữ liệu | SQLite, Amazon EBS, EFS và S3 | Tách lịch sử, video và bản sao định kỳ |
| Giám sát | Prometheus, Grafana, Alertmanager | Theo dõi Web, độ mới của khung hình, suy luận, clip và sao lưu |

```mermaid
flowchart LR
  A["GitHub Actions"] --> B["Amazon ECR"]
  B --> C["PR Staging"]
  C -->|Đã kiểm tra| D["PR Production"]
  D --> E["Argo CD"]
```

Sau khi thay đổi ứng dụng được duyệt và merge, CI xuất bản image cho dịch vụ thay đổi. Production dùng lại đúng digest đã kiểm tra ở Staging. Với **Web**, Argo Rollouts chuyển dần **10% → 25% → 50% → 100%** lưu lượng. Tại ba bước đầu, Prometheus kiểm tra số mẫu, tỷ lệ lỗi 5xx và độ trễ p95 của phiên bản mới.

**Core và Recorder** thay Pod theo chiến lược `Recreate`. Khi kiểm tra một lần phát hành, cần đối chiếu cả số đếm hợp lệ và độ liên tục của video bên cạnh mã HTTP. Xem [workflow CI](https://github.com/k19tvan/smartlab-app/blob/main/.github/workflows/ci.yml) và [công cụ kiểm tra lịch sử qua hai phiên bản](https://github.com/k19tvan/smartlab-app/blob/main/ops/check_continuity.py).

<a id="docs"></a>
## Tài liệu dự án

| Hướng dẫn | Nội dung |
| --- | --- |
| [Web demo](web_demo/README.md) | Cài đặt, chọn GPU, cấu hình mạng và ghi hình trên một máy |
| [API và kiểm thử](https://github.com/k19tvan/smartlab-app#api) | Hợp đồng YOLO, truy vấn lịch sử, xuất CSV và đọc video |
| [Kế hoạch POC](documentations/POC_PLAN.md) · [Kế hoạch MVP](documentations/MVP_PLAN.md) | Các bài toán và tiêu chí được đề xuất ban đầu |
| [Thiết kế MLOps ban đầu](documentations/ML_DESIGN.md) | Định hướng dự báo, quản lý dữ liệu và huấn luyện lại mô hình |

Các tính năng đã mô tả ở trên tập trung vào quan sát và phân tích lịch sử. Dự báo tuần tiếp theo, DVC, MLflow và tự động huấn luyện lại nằm trong tài liệu thiết kế ban đầu.
