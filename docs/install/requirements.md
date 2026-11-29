# Yêu cầu hệ thống và mạng

ARGUS gồm hai phần chạy ở hai nơi:

- **Core** — một máy chủ đặt tại trường/sở (on-prem): Console web, API, cơ sở dữ liệu, kho bằng chứng, nhật ký kiểm
  toán. Cài bằng Docker Compose ([Cài máy chủ](onprem.md)).
- **Edge** — một máy tại mỗi điểm thi, cạnh camera: xử lý video tại chỗ, chỉ gửi sự kiện và clip bằng chứng đã băm
  về Core. Cài trên Windows (bộ cài PowerShell) hoặc Linux (container) ([Cài Edge](edge.md)).

Video không rời điểm thi trừ khi giám thị xem trực tiếp hoặc một clip được đưa làm bằng chứng.

## Máy chủ Core

| | Tối thiểu (thử nghiệm, ≤ 10 phòng) | Khuyến nghị (một điểm thi ~50 phòng) |
|---|---|---|
| CPU | 4 lõi x86-64 | 8 lõi |
| RAM | 8 GB | 16 GB |
| Đĩa | 60 GB SSD | 500 GB SSD + đĩa/NAS sao lưu riêng (bằng chứng ~10–20 MB/vụ việc) |
| Hệ điều hành | Ubuntu 22.04/24.04, Debian 12/13, RHEL 9 hoặc Windows Server 2022 / Windows 11 với Docker Desktop | Linux |
| Phần mềm | Docker Engine ≥ 25 + Docker Compose ≥ 2.24 | — |

Cơ sở định cỡ: image phát hành với 4 worker phục vụ 480 người dùng mô phỏng (182 yêu cầu/giây) không lỗi trên một
laptop 10 lõi ([Hiệu năng](../evaluation/performance.md)). Core không xử lý video nên không cần GPU.

## Máy Edge (mỗi điểm thi / cụm phòng)

| | Tối thiểu | Khuyến nghị |
|---|---|---|
| GPU | — (chỉ CPU: 1 camera ở chế độ suy giảm) | NVIDIA ≥ RTX 3050/4050 hoặc GPU DirectX 12 bất kỳ (Windows) |
| CPU / RAM | 4 lõi / 8 GB | 8 lõi / 16 GB |
| Đĩa | 128 GB SSD | ≥ 256 GB SSD (hàng đợi lưu-chuyển tiếp + clip bằng chứng) |
| Hệ điều hành | Windows 10/11 x64 · Linux x86-64 có Docker | — |

Một tiến trình Edge trên RTX 4050 laptop chạy tuyến tính tới **6 camera × 7,3 khung/giây**; nhiều camera hơn thì
chạy 2 tiến trình (mỗi tiến trình một danh tính Edge). Edge Linux dùng CUDA nhanh hơn DirectML ~1,8× ở phần suy luận.
Chi tiết: [Hiệu năng](../evaluation/performance.md).

Camera: IP camera hỗ trợ RTSP (H.264), 1080p, đặt theo chuẩn DORI — dùng công cụ **Kiểm tra độ phủ** ở trang Phòng
thi trước khi lắp. Có thể dùng điện thoại cũ làm camera RTSP khi thử nghiệm.

## Mạng và tường lửa

Máy chủ Core mở các cổng sau cho LAN của điểm thi (đổi được khi cài — xem `--https-port`, `--edge-port`…):

| Cổng | Giao thức | Ai kết nối | Mục đích |
|---|---|---|---|
| 80 | TCP | trình duyệt | chuyển sang HTTPS; xin chứng chỉ ACME (nếu dùng) |
| 443 | TCP | trình duyệt, kiosk, điện thoại giám thị | Console, API, kênh thời gian thực, xem video trực tiếp (WebRTC qua `/media`) |
| 8443 | TCP | máy Edge | API của Edge — **mTLS** (chứng chỉ client do CA của Core cấp) |
| 9443 | TCP | trình duyệt, máy Edge | tải/xem bằng chứng bằng URL ký có hạn (không có đường vào nào khác tới kho) |
| 8554 | TCP | camera, máy Edge | RTSP (luồng camera vào/ra MediaMTX) — nên đặt camera ở VLAN riêng |
| 8189 | UDP | trình duyệt | media WebRTC (ICE) khi xem trực tiếp |

Không cần mở cổng nào từ Internet vào, trừ khi muốn dùng chứng chỉ ACME công khai (cổng 80/443).

## Tên miền và chứng chỉ

Chọn **một** tên người dùng gõ vào trình duyệt: tên miền nội bộ (vd `argus.truong.edu.vn` trỏ về IP máy chủ trong DNS
nội bộ) hoặc chính địa chỉ IP. Ba lựa chọn chứng chỉ TLS:

1. `internal` (mặc định) — CA nội bộ của Caddy. Bộ cài xuất `argus-root-ca.crt`; cài tệp này vào kho tin cậy của máy
   giám thị/kiosk và khai báo cho Edge. Không cần Internet.
2. ACME (Let's Encrypt) — khi tên miền công khai trỏ về máy chủ và mở được cổng 80/443 từ Internet.
3. Chứng chỉ do CA của đơn vị cấp — đặt vào `deploy/onprem/certs/`.

## Thời gian

Đồng bộ giờ (NTP) cho máy chủ và mọi máy Edge: dấu thời gian sự kiện, niêm phong bằng chứng và mã xác thực hai lớp
(TOTP, sai số cho phép ±30 giây) đều phụ thuộc đồng hồ.

## Trình duyệt

Chrome/Edge ≥ 120, Firefox ≥ 120, Safari ≥ 17 (iOS cho chế độ giám thị trên điện thoại). Kiosk điểm danh cần camera.
