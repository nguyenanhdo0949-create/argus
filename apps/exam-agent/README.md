# ARGUS Exam Agent (prototype)

Tác tử chạy trên **máy thi** (CBT/Remote) song song với ứng dụng thi trên trình duyệt, bổ sung các kiểm tra
mà trình duyệt không làm được: tiến trình điều khiển từ xa/quay màn hình/chat, máy ảo, phiên Remote
Desktop, số màn hình, số lần thay đổi clipboard. Bản chính thức dự kiến tích hợp vào Exam Client (Tauri).

```powershell
argus-exam-agent check                                   # tự kiểm tra trước giờ thi, không gửi gì
$env:ARGUS_EXAM_TOKEN = "<token>"; argus-exam-agent run --core https://core.truong.edu.vn
argus-exam-agent run --core https://core.truong.edu.vn   # không có biến môi trường ⇒ hỏi dán đường dẫn vào thi
```

## Dữ liệu gửi đi (và không gửi)

| Gửi về Core | Không bao giờ gửi |
|---|---|
| Tên tiến trình **khớp danh mục cấm** (vd `ultraviewer_desktop`) | Danh sách đầy đủ tiến trình, tiêu đề cửa sổ, đường dẫn tệp |
| Có/không máy ảo (chuỗi nhận dạng, vd `vmware`) | Thông tin phần cứng khác |
| Số màn hình, có/không phiên Remote Desktop | Ảnh chụp màn hình |
| **Số lần** clipboard thay đổi | Nội dung clipboard |

Sự kiện đi qua cùng API telemetry với token phiên thi (`source = exam_agent`) và được Core quy về V13
(gian lận trên máy) / V12 (quay chụp màn hình). Danh mục cấm là cấu hình của hội đồng thi (`--rules tệp.json`).

## Giới hạn của bản prototype

- Không tự bảo vệ: thí sinh có quyền quản trị có thể tắt tác tử ⇒ Core cần coi việc **mất heartbeat**
  (30 s/lần) trong giờ thi là tín hiệu cần giám thị kiểm tra (chưa làm ở bản này).
- Nhận diện theo tên tiến trình: đổi tên tệp thực thi sẽ qua mặt được; bản Tauri nên kiểm tra chữ ký số/
  hash của tệp và cửa sổ đang chụp màn hình (Windows Graphics Capture).
- Máy ảo được nhận diện qua chuỗi BIOS/DMI — máy ảo tinh chỉnh có thể giả mạo.
