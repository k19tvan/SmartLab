# SmartLab · Kế hoạch tích hợp trong 7 ngày

Đề xuất rút 6 giai đoạn của kế hoạch 20 ngày vào một tuần. Tính ngày 1 từ buổi nhóm bắt đầu ghép hệ thống. Bốn thành viên làm song song. Cột cuối là bằng chứng cần thu, chưa phải xác nhận đã đạt.

**Đường chạy có sẵn** dùng YOLO26x cục bộ cho lab và MediaMTX với `--no-detect` cho staging. Chốt ngay ngày 1 xem tiêu chí gọi API YOLO ngoài của tài liệu 4 tuần có bắt buộc hay không. Nếu bắt buộc, lấy URL, hợp đồng và ảnh thử được phép gửi trong ngày 1, dành ngày 2–3 cho client và kiểm tra chịu lỗi ở core. [Phần còn thiếu theo G1–G4](verification.md#kiem-tra-lai).

| Ngày | TV1 · Ứng dụng | TV2 · AWS và CI | TV3 · K3s và GitOps | TV4 · Đo lường và khôi phục | Chốt cuối ngày |
|---|---|---|---|---|---|
| 1 · Giai đoạn 1 | Chốt chế độ YOLO, bàn giao bốn image, route và bộ mẫu | Xác nhận quyền AWS, vùng, tên ECR, S3, OIDC và quy tắc digest | Xác nhận máy triển khai, tài nguyên, GPU, PVC và file values | Chốt metric, bộ test, tải, điều kiện dừng | Một commit chung, ma trận test và ví dụ từ image đến route và metric |
| 2 · Giai đoạn 2 | Chạy Compose, test hợp đồng, bàn giao log | Terraform, workflow và push image thử | Ansible, K3s, Helm render và thử kéo image | Dựng Prometheus, Grafana, k6 và snapshot SQLite thử | Đối chiếu cổng và mount, digest, node Ready, dashboard và S3 khả dụng |
| 3 · Giai đoạn 3 | Kiểm tra v1 qua ingress, hình, lịch sử, CSV và Range | Build image thật, cấp quyền pull và cập nhật digest staging | Argo CD đồng bộ v1, kiểm tra DNS, Service và PVC | Scrape revision, chạy k6 lấy đường cơ sở v1 | SHA → CI → ECR → GitOps → pod Ready. Stable nhận 100% |
| 4 · Giai đoạn 4 | Chuẩn bị v2 tốt và lỗi, lưu mốc UID, clip, SQLite | Chuyển digest giữa môi trường và lưu digest cũ | Khai báo stable, canary, trọng số và AnalysisTemplate | Kiểm tra truy vấn theo revision và snapshot S3 | Đủ mẫu v1, có bản dự phòng và kịch bản thử lỗi trước khi canary |
| 5 · Giai đoạn 4–5 | Kiểm tra X-Release, dữ liệu và trạng thái qua từng bước | Theo dõi pipeline và PR GitOps | Tăng 10% → 30% → 50% → 100% khi đạt ngưỡng | Duy trì tải, đối chiếu tỷ lệ thực, p95, 5xx | AnalysisRun thành công, clip mới, UID core và recorder giữ nguyên, checksum snapshot |
| 6 · Giai đoạn 5 | Ngắt nguồn thử, mô phỏng lỗi AI, báo khoảng trống | Hoàn nguyên Git về digest tốt, kiểm tra tái tạo hạ tầng | Thử bản lỗi và thiếu mẫu, kiểm tra rollback | Phục hồi vào vùng riêng, đo RPO, RTO, cảnh báo | Bằng chứng Failed, Inconclusive, revert, khôi phục và các mục tiêu chưa đạt |
| 7 · Giai đoạn 6 | Chốt chương ứng dụng, demo 4 phút | Chương AWS và CI, demo 4 phút | Chương K3s và GitOps, demo 5 phút | Chương giám sát và khôi phục, demo 5 phút | Ghép hai repo, kiểm tra README, slide, video, tag. Tổng duyệt 18 phút và kết luận 2 phút |

## Bàn giao ngay từ ngày 1

- **TV2** dùng [lệnh test và Compose](README.md) từ gốc repo, [Dockerfile](../../containers/) và SHA của nhánh mà nhóm chọn. Ghi lại đường dẫn run và digest từng image.
- **TV3** đối chiếu [runtime](runtime.md) với Helm. Core và recorder mỗi loại chỉ có một tiến trình ghi. Chỉ canary API trạng thái. Không thay đổi web đang phục vụ lab để thử lỗi.
- **TV4** dùng [hợp đồng và mẫu JSON](api-contract.md). Nhãn revision lấy từ pod khi scrape. Khi thiếu mẫu, dừng và ghi nhận, không kết luận bản phát hành đạt.
- **TV1** lưu kết quả trước/sau. [Script hiện có](../../ops/tv1/continuity.py) dùng ID container Compose. Khi chạy K3s, lấy thêm UID và thời gian khởi động pod, đối chiếu với clip và lịch sử cùng khoảng thời gian.

## Nếu bị chặn trong tuần

Nếu thiếu ECR hoặc K3s, vẫn chạy lại thử nghiệm Compose, lưu JSON và video, đồng thời đánh dấu phần cụm chưa kiểm chứng. Nếu thiếu quyền S3, thử phục hồi SQLite trong thư mục riêng và giữ trạng thái S3 chưa đạt. Không dùng số liệu từ Compose để xác nhận canary, khôi phục S3 hoặc chất lượng đếm người.

Lưu bằng chứng có ngày giờ, SHA, môi trường và người thực hiện. Không công khai URL camera, ảnh lab, khóa, token hay bản sao dữ liệu thật.
