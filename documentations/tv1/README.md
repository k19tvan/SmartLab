# SmartLab · Bàn giao ứng dụng của TV1

[Kế hoạch 7 ngày](week.md) · [Kiến trúc và phụ thuộc](runtime.md) · [API và mẫu JSON](api-contract.md) · [Kết quả thử nghiệm](verification.md)

## Bàn giao cho nhóm

[Hướng dẫn triển khai từ xa](runtime.md#tích-hợp-từ-xa-trên-máy-không-có-gpu) phân biệt chế độ xem từ lab qua SSH và chế độ core gửi ảnh tới API YOLO26x. Chỉ dùng nguồn dữ liệu được phép cho từng môi trường.

Theo kế hoạch 20 ngày, TV1 đã có sản phẩm cho APP-01 đến APP-12. [Đối chiếu hai kế hoạch và phần còn thiếu](verification.md#kiem-tra-lai). [Biên bản theo từng đầu việc](verification.md) ghi rõ kết quả, phạm vi và các khoảng trống dữ liệu khi khởi động lại. Nhóm chưa nghiệm thu tích hợp trên K3s.

| Người nhận | Đầu vào đã có | Việc cần phối hợp để nghiệm thu |
|---|---|---|
| TV2 · CI/CD | [Dockerfile](../../containers/), [test API](../../services/api/test_main.py), [test core](../../web_demo/tests/) | Chạy test từ commit này, build và công bố digest bốn image trên ECR. |
| TV3 · K3s | [Cổng, route, probe, volume](runtime.md), [Compose staging](../../compose.yaml), [cấu hình GPU](../../compose.lab.yaml) | Ánh xạ Service, PVC, Secret và GPU. Thử canary và rollback riêng API. |
| TV4 · Giám sát | [API, metric và mẫu JSON](api-contract.md), [kết quả đo](verification.md) | Chạy k6, kiểm tra số đo theo revision và phục hồi bản sao SQLite. |
| TV1 · Tích hợp | [Kiểm tra liên tục](../../ops/tv1/continuity.py) | Khi có cụm, đối chiếu X-Release, UID pod, mẫu SQLite và clip trước/sau rollout. Script hiện dùng Docker Compose. |

[Demo công khai 4 phút với video tổng hợp](evidence/demo-4min.mp4) · [Clip dự phòng](evidence/playback-backup.mp4) · [Đổi phiên bản API](evidence/api-switch.png) · [Khởi động lại](evidence/restart.png)

## Chạy thử trên máy có Docker Compose v2 trở lên

Từ gốc repo, mở một shell riêng cho staging. Cần Docker có quyền tải image. Máy thử không cần GPU, checkpoint hay mật khẩu camera. Dùng project mới để tránh lẫn dữ liệu lab.

```bash
export COMPOSE_PROFILES=sample
docker compose up -d --build
docker compose ps
curl -i "http://127.0.0.1:7474/api/status"
```

Mở [dashboard](http://127.0.0.1:7474). Cổng host chỉ nghe ở loopback. Chạy từ xa thì chuyển tiếp cổng qua SSH. FFmpeg phát H.264 động 960×540, 15 FPS tới MediaMTX bằng RTSP TCP. Core xem hình với `--no-detect`. Đợi khoảng 45 giây để có đoạn video đầu tiên. Màn hình hiện dấu gạch ngang và CSV để trống số đếm. Cần quan sát người thật thì chuyển sang cấu hình GPU bên dưới.

Trên server có quy tắc đặt tên container, trước khi khởi động cần đặt `IMAGE_PREFIX` bằng tài khoản Docker và `COMPOSE_PROJECT_NAME` bằng tên duy nhất có dạng `<owner>-<project>`. Đặt `TAG` riêng để không ghi đè image đang dùng. Nếu Docker chưa có image dùng chung của sample, chạy `docker compose build` trước khi chạy `up`.

## Kiểm thử từ repo

Dùng Python 3.11 trong môi trường riêng. Hai bộ test dùng mẫu JSON, frame và tệp tạm. Không cần kết nối camera. Không chạy script kiểm tra với `python -O` vì script sử dụng assert.

```bash
python -m pip install -r services/api/requirements.txt numpy==2.2.6 opencv-python-headless==4.12.0.88 tzdata
python -m unittest services.api.test_main ops.tv1.test_continuity -v
(cd web_demo && python -m unittest discover -s tests -v)
python ops/tv1/continuity.py smoke
```

Lệnh cuối kiểm tra HTTP qua Nginx của Compose đang chạy. Dùng cùng shell với bước khởi động. Với mỗi lần thay API, chờ DNS và tiến trình sẵn sàng trước khi gọi HTTP. Trên máy thử, plugin đặt tên chặn tên tạm Compose dùng khi thay container. Riêng ở project thử, chạy `docker compose rm -sf smartlab-api` trước mỗi lần thay bên dưới. Việc này làm API tạm ngừng vài giây, giữ nguyên core, recorder và volume. Bài đo này chỉ kiểm tra tính liên tục của dữ liệu.

### Thử v1, v2 và lỗi staging

```bash
python ops/tv1/continuity.py before /tmp/smartlab-v1.json
API_VERSION=v2 RELEASE=demo-v2 docker compose up -d --no-deps smartlab-api
sleep 40
python ops/tv1/continuity.py after /tmp/smartlab-v1.json
API_VERSION=v2 RELEASE=staging-bad STAGING_FORCE_500=1 docker compose up -d --no-deps smartlab-api
sleep 7
curl -i "http://127.0.0.1:7474/api/status"
docker compose exec -T smartlab-api python -c 'import httpx; print(httpx.get("http://localhost:8000/metrics").text)'
API_VERSION=v2 RELEASE=demo-v2 docker compose up -d --no-deps smartlab-api
```

Kỳ vọng v2 tốt có `data_quality=unavailable`, v2 lỗi có HTTP 500 và `X-Release: staging-bad`. Biến môi trường trên dòng lệnh chỉ áp dụng cho lần tạo API đó. Lệnh `up` toàn bộ sau này sẽ dùng cấu hình mặc định v1. Khi phát hành thật, TV2 và TV3 gắn `RELEASE` theo SHA và quản lý biến thể qua manifest. Chỉ route `/api/status` đi qua API, các probe và metric ở mạng nội bộ.

### Mất nguồn, phục hồi và restart

Chỉ chạy với project mẫu. Nếu nguồn gián đoạn lâu, Docker có thể tăng thời gian chờ giữa các lần khởi động recorder. Đợi đoạn mới xuất hiện ở `/api/recordings` rồi mới lấy mốc đối chiếu.

```bash
docker compose stop sample
sleep 8
python ops/tv1/continuity.py offline
docker compose start sample
sleep 60
python ops/tv1/continuity.py before /tmp/smartlab-restart.json
docker compose restart smartlab-core smartlab-recorder
sleep 45
python ops/tv1/continuity.py restart /tmp/smartlab-restart.json
docker compose exec -T smartlab-core python - <<'PY'
import sqlite3
db = sqlite3.connect("file:/data/history/history.sqlite3?mode=ro", uri=True)
print(db.execute("PRAGMA quick_check").fetchone())
print(db.execute("""SELECT COUNT(*) AS samples, COUNT(*) - COUNT(DISTINCT ts) AS duplicates,
                    MAX(ts) - MIN(ts) + 1 - COUNT(*) AS missing FROM observations""").fetchone())
PY
docker compose down
```

`down` giữ volume. Không thêm `-v` nếu muốn xem lại dữ liệu. Core chỉ ghi khi hoạt động. Thời gian không chạy có thể bị khuyết. Clip đang ghi trong `.pending` có thể mất khi recorder khởi động lại.

## Lab có GPU

Dùng shell và project khác, không bật profile sample. Staging và lab cùng dùng cổng 7474. Chạy chúng trên hai máy riêng hoặc lần lượt trên máy thử. Nếu Nginx đang phục vụ lab trên 7474, hãy dùng máy thử riêng. Chuẩn bị NVIDIA Container Toolkit, checkpoint YOLO26x có sẵn, GPU cấp riêng hoặc có khóa điều phối từ host. Hệ thống cần ít nhất 6.144 MiB VRAM trống ở cả ba lần đo cách nhau hai giây, gồm 4.096 MiB dự kiến và 2.048 MiB dự phòng. Khóa trong container không thay được khóa host nếu dùng chung GPU. Không tự thử lại khi CUDA OOM. Chỉ cấp một UUID được phép.

```bash
unset COMPOSE_PROFILES STAGING_FORCE_500
export MODEL_PATH=/path/to/yolo26x.pt
export GPU_UUID=GPU-REPLACE_WITH_ALLOCATED_UUID
read -rs -p 'RTSP URL ' CAMERA_RTSP_URL
export CAMERA_RTSP_URL
docker compose -p smartlab-lab -f compose.yaml -f compose.lab.yaml up -d --build
unset CAMERA_RTSP_URL
```

Thay hai giá trị mẫu bằng đường dẫn tuyệt đối và UUID được cấp. Nếu server giới hạn tên project, đổi `-p smartlab-lab` theo quy tắc tên của server. Cần cấp lại biến RTSP cho các lệnh Compose lab tiếp theo. Người có quyền Docker có thể xem biến môi trường. Không chia sẻ đầu ra `docker compose config` của lab. Trên K3s cấp URL từ Secret cho core và recorder. Không lưu URL, checkpoint, dữ liệu thật hay log riêng trong Git.
