# Cài Edge Agent tại điểm thi

Edge Agent chạy cạnh camera: phát hiện hành vi bằng thị giác máy tính (và tùy chọn âm thanh, vô tuyến), ghi clip
bằng chứng có băm SHA-256, lưu-chuyển tiếp khi mất mạng, gửi sự kiện về Core qua **mTLS**. Mỗi máy Edge có danh tính
riêng: khóa API + chứng chỉ client do CA của Core cấp lúc kích hoạt; khóa riêng sinh tại máy và không rời máy.

## Chuẩn bị (trên Console)

1. **Thiết bị và Edge → Máy Edge → Tạo**: đặt tên (vd `edge-a101`), chọn điểm thi và các phòng Edge phụ trách.
   Console hiện **mã kích hoạt** dạng `XXXX-XXXX-XXXX` — dùng một lần, hết hạn sau 24 giờ.
2. **Thiết bị và Edge → Camera**: khai báo camera từng phòng (địa chỉ RTSP được mã hóa trong CSDL), rồi **hiệu chuẩn**
   (vùng ghế trên ảnh) — xem [Hướng dẫn quản trị](../guides/admin.md#4-phong-thi-camera-va-edge).
3. Lấy từ máy chủ: địa chỉ Edge (`ARGUS_EDGE_URL`, vd `https://argus.truong.edu.vn:8443`) và `argus-root-ca.crt`
   (khi máy chủ dùng CA nội bộ).
4. Gói mô hình (thư mục `models/` của bản phát hành): YOLO11 (pose, detect, ROI) + biến thể FP16/INT8, YuNet, SFace,
   FaceMesh, Silero VAD — bộ cài kiểm SHA-256 từng tệp theo manifest, tệp sai băm bị từ chối.

## Windows 10/11

Yêu cầu: PowerShell chạy bằng quyền quản trị, [uv](https://docs.astral.sh/uv/) (`winget install --id=astral-sh.uv -e`).
GPU bất kỳ hỗ trợ DirectX 12 được dùng qua DirectML; không có GPU thì chạy CPU (1 camera).

```powershell
cd deploy\edge
.\install-edge.ps1 -CoreUrl https://argus.truong.edu.vn:8443 -ActivationCode ABCD-EFGH-JKLM `
    -ServerCa .\argus-root-ca.crt -Name edge-a101 -ModelsDir D:\argus-models
```

Bộ cài:

1. Chép mã Edge vào `C:\ARGUS\edge\app`, tạo môi trường Python 3.12 riêng (`C:\ARGUS\edge\python`, `venv`) từ
   `uv.lock` — đúng phiên bản đã kiểm thử, không phụ thuộc Python của người dùng.
2. Chép mô hình, kiểm SHA-256.
3. Ghi `C:\ARGUS\edge\data\.env.edge`; khóa quyền thư mục `data` (khóa API, khóa riêng mTLS, hàng đợi, bằng chứng):
   chỉ **SYSTEM** và **Administrators**.
4. Kích hoạt: gửi CSR, nhận khóa API + chứng chỉ client (hạn 365 ngày, tự gia hạn trước 30 ngày).
5. `argus-edge doctor`: mô hình, GPU, ffmpeg, kích hoạt, chứng chỉ mTLS, kết nối Core.
6. Đăng ký tác vụ **`\ARGUS\ARGUS Edge Agent`**: chạy lúc khởi động bằng SYSTEM, tự khởi động lại mỗi phút khi lỗi,
   nhật ký xoay vòng hằng ngày giữ 14 ngày ở `C:\ARGUS\edge\logs\edge.log`.

Đo trên máy phát triển với bộ đệm uv trống (tải 654 MB gói): **26 giây** từ lúc chạy tới khi `doctor` đạt toàn bộ.

```powershell
Get-ScheduledTask -TaskPath '\ARGUS\' | Get-ScheduledTaskInfo   # trạng thái
Get-Content -Wait C:\ARGUS\edge\logs\edge.log                    # nhật ký
```

**Nâng cấp**: chạy lại `install-edge.ps1` từ bản phát hành mới, **không** cần `-ActivationCode` — mã và môi trường
được thay, dữ liệu (khóa, chứng chỉ, hàng đợi chưa gửi) giữ nguyên.
**Gỡ**: `.\uninstall-edge.ps1` (giữ dữ liệu) hoặc `-RemoveData` (xóa cả khóa và sự kiện/bằng chứng chưa gửi — hỏi
xác nhận), rồi **Thu hồi** Edge trên Console.

## Linux (container)

Hai image xây từ `apps/edge-agent/Dockerfile` (build từ thư mục gốc repo):

| Image | Nội dung | Kích thước | Dùng khi |
|---|---|---:|---|
| `argus/edge:2.0.0-cuda` | onnxruntime-gpu 1.32 + CUDA 13 + cuDNN 9 (wheel NVIDIA, ghim băm) | 5,95 GB | máy có GPU NVIDIA, driver ≥ 580, [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) |
| `argus/edge:2.0.0` | onnxruntime 1.32 CPU | 1,96 GB | không có GPU (1 camera) |

```bash
docker build -f apps/edge-agent/Dockerfile --target cuda -t localhost/argus/edge:2.0.0-cuda .
cd deploy/edge
cp /đường/dẫn/argus-root-ca.crt trust/server-ca.crt
cp -r /đường/dẫn/models ./models
printf 'ARGUS_EDGE_CORE_URL=https://argus.truong.edu.vn:8443\nARGUS_EDGE_NAME=edge-a101\n' > .env
docker compose run --rm edge activate ABCD-EFGH-JKLM
docker compose run --rm edge doctor
docker compose up -d && docker compose logs -f edge
```

Container chạy người dùng không đặc quyền (uid 10002), hệ thống tệp chỉ đọc, bỏ mọi capability; dữ liệu ở volume
`edge-data`. Camera USB, mảng micro, cảm biến RF (ESP32 qua USB): bỏ chú thích khối `devices:` trong `compose.yml`.

Đo cùng GPU RTX 4050 (`argus-edge bench`): pose 6,9 ms, detect 7,4 ms, ROI 4,2 ms (trung vị, FP16, CUDA) — nhanh hơn
DirectML ~1,8×. Jetson (aarch64/JetPack) cần bản onnxruntime của NVIDIA — chưa đóng gói.

## Ghi liên tục tại phòng thi (tùy chọn)

Mặc định Edge chỉ giữ bộ đệm vòng vài chục giây trong RAM để cắt clip quanh vụ việc. Khi chính sách lưu giữ của
trường cho phép giữ video cả ca (mục *Video ghi liên tục (tại Edge)* trong **Quản trị → Lưu giữ**, mặc định 30 ngày),
bật ghi liên tục trong `.env.edge`:

```ini
ARGUS_EDGE_CONTINUOUS_RECORDING=true
ARGUS_EDGE_SEGMENT_SECONDS=2          # độ dài đoạn (cắt ở khung khóa gần nhất)
ARGUS_EDGE_SEGMENT_RETAIN_HOURS=720   # khớp chính sách lưu giữ
ARGUS_EDGE_SEGMENT_QUOTA_GB=50        # hạn mức đĩa — đầy thì xóa đoạn cũ nhất trước
ARGUS_EDGE_EVIDENCE_FROM_SEGMENTS=true
```

- ffmpeg **sao chép nguyên luồng H.264** của camera (`-c copy`) thành đoạn MPEG-TS ~2 giây trong
  `data/segments/<camera>/` — không giải mã, không nén lại, gần như không tốn CPU, giữ đúng chất lượng gốc.
- Clip bằng chứng được **ghép từ các đoạn gốc** (cũng `-c copy`, MP4 faststart, SHA-256 như cũ); ranh giới rơi vào khung
  khóa nên clip có thể dài hơn khoảng yêu cầu vài giây. Thiếu đoạn (vừa khởi động, camera USB) ⇒ tự dùng bộ đệm vòng.
- Chỉ áp dụng nguồn có luồng nén sẵn (`rtsp://`, tệp); camera USB không có luồng H.264 để sao chép.
- Video liên tục **không rời máy Edge** — chỉ clip của vụ việc được tải lên Core. Mỗi phút Edge xóa đoạn quá hạn hoặc
  vượt hạn mức; đặt camera IP GOP ≈ 1–2 giây để đoạn và clip sát mốc yêu cầu.

## Kiểm tra sau cài

`argus-edge doctor` phải đạt mọi mục:

```text
✓ mô hình yolo11n-pose.onnx …
✓ GPU (CUDA/DirectML)                      DmlExecutionProvider, CPUExecutionProvider
✓ ffmpeg                                   …
✓ đã kích hoạt                             …\data\edge.key
✓ chứng chỉ mTLS                           còn 365 ngày
✓ kết nối Core                             https://argus.truong.edu.vn:8443 · edge edge-a101
✓ đồng bộ giờ (NTP)                       lệch +0.2 s so với Core (cho phép ±2 s)
```

Trên Console, **Thiết bị và Edge → Máy Edge**: trạng thái *ACTIVE*, nhịp tim mới, phiên bản và nhà cung cấp suy luận.
Khi Edge mất kết nối, sự kiện và bằng chứng xếp hàng tại máy và được gửi bù khi có mạng (không mất, không trùng —
[Độ tin cậy](../ops/reliability.md)); heartbeat báo *DEGRADED* khi GPU lỗi (tự chuyển CPU) hoặc đĩa sắp đầy.

## Xử lý sự cố

| Hiện tượng | Kiểm tra |
|---|---|
| `kết nối Core ✗` / `CoreUnavailable` | URL phải là cổng **8443**; `-ServerCa` đúng tệp; giờ máy Edge đúng (NTP); tường lửa |
| `401` khi gọi API | Edge đã bị thu hồi hoặc chứng chỉ hết hạn — tạo mã kích hoạt mới trên Console, chạy lại bộ cài với `-ActivationCode` |
| `đồng bộ giờ (NTP) ✗` / Console báo *lệch giờ* | Windows: `w32tm /resync` và bật dịch vụ Windows Time (trỏ máy chủ NTP của trường nếu không ra Internet); Linux: `chrony`. Giờ sai làm lệch mốc vụ việc và phát lại nhiều góc quay |
| `GPU ✗` trên Windows | cập nhật driver GPU; DirectML cần DirectX 12. Chạy tạm bằng CPU: `-Provider cpu` |
| Không thấy video trên Console | camera đẩy RTSP tới `rtsp://<máy chủ>:8554/<đường dẫn camera>`; xem nhật ký `mediamtx` |
