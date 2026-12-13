# SmartLab · Web demo

Dashboard xem camera RTSP, đếm người bằng YOLO26x, phân tích lịch sử hiện diện và xem lại video trong 7 ngày. Giao diện tiếng Việt có ba tab **Camera trực tiếp**, **Phân tích hiện diện** và **Xem lại**. Mỗi người xem dùng chung một luồng suy luận.

Xem [hướng dẫn Compose và bàn giao TV1](../documentations/tv1/README.md) để chạy thử bằng camera mẫu.

## Cài đặt

Dùng Linux, Python 3.11 hoặc 3.12 và camera có luồng RTSP. Chế độ đếm người cần GPU NVIDIA, driver phù hợp và `nvidia-smi`. Chế độ xem lại cần FFmpeg có trên PATH và camera xuất video H.264.

```bash
git clone https://github.com/k19tvan/SmartLab.git
cd SmartLab/web_demo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
# Ví dụ cho môi trường CUDA 12.4
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
python -m pip install -r requirements.txt
mkdir -p models
curl -fL --retry 2 -o models/yolo26x.pt https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26x.pt
```

## Kết nối camera và host web

Chạy từ thư mục `web_demo/`. Trong Bash, nhập URL RTSP khi được hỏi. Lệnh dưới đây ẩn nội dung nhập và tránh lưu URL vào lịch sử shell.

```bash
read -rsp 'RTSP URL: ' CAMERA_RTSP_URL && echo
export CAMERA_RTSP_URL
nvidia-smi --query-gpu=index,uuid,name,memory.free --format=csv
```

Chọn UUID từ kết quả trên rồi chạy web. Web kiểm tra bộ nhớ trống và khóa GPU đã chọn trước khi nạp mô hình.

```bash
read -rp 'GPU UUID: ' GPU_UUID
python -m web.camera_viewer.server --host 127.0.0.1 --port 15044 --gpu-uuid "$GPU_UUID"
```

Để bật **Xem lại**, mở terminal thứ hai tại `web_demo/`, kích hoạt `.venv`, rồi nhập lại URL camera cho tiến trình ghi hình:

```bash
source .venv/bin/activate
read -rsp 'RTSP URL: ' CAMERA_RTSP_URL && echo
export CAMERA_RTSP_URL
python -m src.recordings
```

Giữ cả hai terminal mở khi chạy thử. Nhấn Ctrl+C ở từng terminal để dừng.

Mở **http://127.0.0.1:15044/** trên máy host. Để thử chỉ xem camera khi chưa có GPU hoặc checkpoint, chạy web với `--no-detect` thay cho `--gpu-uuid "$GPU_UUID"`. Chế độ này không tạo số đếm hợp lệ.

### Chia sẻ qua LAN/VPN ở cổng 7474

Giữ backend ở loopback. Nếu dùng Nginx, thêm khối sau vào một file trong `conf.d/`. Thay `10.8.0.0/24` bằng **dải IP nguồn thực tế của VPN**. Thêm dòng `allow` cho LAN nếu cần. Web phục vụ hình ảnh camera nên chỉ cấp quyền cho mạng tin cậy.

```nginx
server {
    listen 7474;
    allow 127.0.0.1;
    allow 10.8.0.0/24;
    deny all;

    location / {
        proxy_pass http://127.0.0.1:15044;
        proxy_http_version 1.1;
        proxy_buffering off;
    }
}
```

Kiểm tra bằng `sudo nginx -t` rồi chạy `sudo systemctl reload nginx`. Người dùng kết nối VPN và mở `http://<IP-server>:7474/`. Lỗi 403 thường do IP nguồn chưa thuộc dải được phép. Lỗi 502 thường do backend ở cổng 15044 chưa chạy. Khi vận hành lâu dài, quản lý web và bộ ghi bằng hai dịch vụ riêng, cùng thư mục làm việc, môi trường Python và biến `CAMERA_RTSP_URL`.

## Dữ liệu và kiểm tra

- **Camera trực tiếp** hiển thị số người, khung nhận diện và trạng thái mô hình. Cấu hình mặc định dùng YOLO26x, kích thước suy luận 1280, ngưỡng 0,35 và tối đa 5 lần suy luận/giây.
- **Phân tích hiện diện** lưu số đếm mỗi giây vào `output/camera_web/history.sqlite3`. Lịch sử số đếm được lưu độc lập với thời hạn của video.
- **Xem lại** lưu video gốc không âm thanh thành MP4 khoảng 30 giây trong `output/camera_web/recordings/`. Chọn ngày giờ Việt Nam để xem. Đoạn mới xuất hiện sau khi ghi xong. Bộ ghi dọn các đoạn quá 7 ngày mỗi phút khi đang chạy. Với luồng 0,75 Mbps, cần khoảng 56,7 GB cho 7 ngày.
- **Kiểm tra** bằng `curl -fsS http://127.0.0.1:15044/api/status`. Trường `online` cho biết camera có khung hình mới, `inference_state` cho biết trạng thái đếm người. Dùng `curl -fsS http://127.0.0.1:15044/api/recordings` để kiểm tra các đoạn đã ghi.
- **Chạy test** bằng `python -m unittest discover -s tests -v` từ thư mục `web_demo/`.

Mã backend nằm ở `src/`, HTTP server và giao diện ở `web/camera_viewer/`. Thư mục `assets/` chứa font, ECharts và các thông báo giấy phép để giao diện chạy được trong mạng nội bộ. Checkpoint tải riêng ở bước cài đặt.
