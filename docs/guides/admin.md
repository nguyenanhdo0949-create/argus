# Hướng dẫn quản trị, điều phối và hội đồng

Dành cho: quản trị tổ chức (`ORG_ADMIN`), thư ký/điều phối kỳ thi (`EXAM_COORDINATOR`), hội đồng xét (`REVIEWER`),
kiểm toán (`AUDITOR`). Giám thị xem [Hướng dẫn giám thị](proctor.md).

!!! info "Nguyên tắc: con người quyết định"
    ARGUS **không tự kết luận vi phạm**. Hệ thống phát hiện, gom bằng chứng (clip có băm SHA-256, giải thích vì sao
    cảnh báo) và xếp hàng ưu tiên; giám thị xác nhận hoặc bỏ qua; hội đồng ra quyết định có căn cứ theo quy chế; thí
    sinh có quyền khiếu nại. Mọi thao tác ghi vào nhật ký kiểm toán chuỗi băm, không sửa/xóa được.

## 1. Vai trò và quyền

| Vai trò | Làm được | Không làm được |
|---|---|---|
| Quản trị tổ chức | người dùng, điểm thi/phòng/thiết bị/Edge, hồ sơ chính sách, lưu giữ, quyền chủ thể dữ liệu, đọc nhật ký | xem video, xử lý vụ việc |
| Thư ký / điều phối | kỳ thi, ca thi, thí sinh, đồng ý, đăng ký khuôn mặt, xếp phòng/chỗ/giám thị, phân tích, báo cáo | quyết định vụ việc |
| Trưởng điểm thi | điểm danh, vận hành ca, niêm phong, xem trực tiếp, xử lý cảnh báo, **đồng ký** vụ nghiêm trọng, xuất bằng chứng | quyết định xử lý |
| Giám thị | điểm danh, xem trực tiếp, xử lý cảnh báo — **chỉ phòng được phân công, trong khung giờ trực** (±30/15 phút) | xem phòng khác, xuất bằng chứng |
| Hội đồng xét | xem bằng chứng, **quyết định** vụ việc, giải quyết khiếu nại, xuất bằng chứng, báo cáo | vận hành ca thi |
| Kiểm toán | đọc và **xác minh** nhật ký kiểm toán, niêm phong | thay đổi dữ liệu |

Vai trò gán theo phạm vi toàn tổ chức hoặc một điểm thi. Vai trò đặc quyền (mọi vai trò trừ giám thị) **bắt buộc**
xác thực hai lớp ở bản cài production.

## 2. Người dùng

**Quản trị → Người dùng → Thêm**: họ tên, tên đăng nhập, vai trò, phạm vi. Hệ thống sinh **mật khẩu tạm hiển thị một
lần** — chuyển cho người dùng qua kênh riêng; lần đăng nhập đầu bắt buộc đổi mật khẩu (và cài MFA nếu vai trò đặc
quyền).

Với giáo viên coi thi, điền thêm thuộc tính để bộ phân công tự tránh xung đột: môn giảng dạy, lớp chủ nhiệm, thí sinh
có quan hệ, buổi bận, số buổi tối đa/ngày, có thể làm giám thị 1 hay không.

Các thao tác: **Cấp lại mật khẩu** (thu hồi mọi phiên đang mở), **Gỡ MFA** (mất điện thoại), **Mở khóa** (sau nhiều
lần sai — khóa lũy tiến 1, 2, 4… phút), **Vô hiệu hóa**. Khi chính quản trị viên mất quyền truy cập, dùng lệnh khôi
phục trên máy chủ ([Cài máy chủ](../install/onprem.md#van-hanh-hang-ngay)).

## 3. Hồ sơ chính sách

**Quản trị → Hồ sơ chính sách** quy định cách hệ thống cảnh báo cho từng hình thức thi (phòng thi giấy, phòng máy,
thi từ xa). Mọi ngưỡng tính theo **giây**:

| Tham số | Ý nghĩa |
|---|---|
| Bật/tắt từng hành vi | V01 sai danh tính … V18 phát sóng bất thường (hành vi thử nghiệm mặc định tắt) |
| Ngưỡng bật / tắt (hysteresis) | tín hiệu đã làm mượt phải vượt ngưỡng bật mới tính, xuống dưới ngưỡng tắt mới hết — tránh nhấp nháy |
| Thời gian liên tục | ví dụ vắng mặt chỉ tính sau 8 giây (cúi nhặt bút không bị cảnh báo) |
| Tỷ số hợp lý log, chu kỳ bán rã | mức đóng góp của mỗi sự kiện vào xác suất hợp nhất và tốc độ phai theo thời gian |
| Ngưỡng mở vụ việc | xác suất hợp nhất P(t) phải vượt (mặc định 0,5) với các hành vi "mềm" dễ báo giả |
| Chuyển cấp sau | vụ việc không ai nhận trong N giây (mặc định 60) tự chuyển Trưởng điểm thi |
| Ngưỡng khớp khuôn mặt | mặc định 0,363 (FAR 0,1% trên LFW — [đánh giá](../evaluation/report.md)) |

Hồ sơ được **chốt vào ca thi khi bắt đầu**: sửa hồ sơ về sau không ảnh hưởng ca đang chạy, nên khi khiếu nại luôn tái
lập được đúng cấu hình lúc thi.

## 4. Phòng thi, camera và Edge

1. **Phòng thi → Thêm điểm thi**, rồi **Thêm phòng** với kích thước thật (m).
2. **Sinh sơ đồ theo lưới**: số hàng × cột, khoảng cách bàn, ghế hỗ trợ; xem trước trước khi lưu.
   Phòng không xếp thẳng hàng (bàn kê lệch, cột nhà, bục giảng): mở thẻ **Chỉnh tay (kéo-thả)** và kéo từng ghế
   bằng chuột/ngón tay, hoặc chọn ghế rồi dùng phím mũi tên (bước 0,1 m, giữ Shift 0,5 m). Ghế cách nhau dưới 0,5 m
   bị tô đỏ và không lưu được. Sơ đồ bị khóa khi phòng đã có ca xếp chỗ (khoảng cách chống thông đồng của ca đó dựa
   trên vị trí cũ) — cần đổi thì tạo phòng mới.
3. **Kiểm tra độ phủ** (chuẩn DORI): đặt vị trí, hướng, góc nhìn camera — công cụ tô vùng ghế đủ độ phân giải để nhận
   diện người/vật trước khi khoan tường.
4. **Thiết bị và Edge → Camera → Thêm**: vai trò (trước/sau phòng), địa chỉ RTSP (mã hóa trong CSDL, chỉ hiện phần
   che), đường dẫn luồng. Sau khi camera lên hình: **Hiệu chuẩn** — gán vùng ghế trên ảnh để Edge biết ai ngồi đâu.
5. **Máy Edge → Tạo** → mã kích hoạt → [Cài Edge](../install/edge.md). Theo dõi nhịp tim, phiên bản, GPU/CPU, dung
   lượng đĩa; *DEGRADED* nghĩa là đang chạy suy giảm (GPU lỗi → CPU, đĩa sắp đầy → ngừng ghi clip). **Thu hồi** khi
   mất máy — khóa và chứng chỉ của Edge đó bị vô hiệu ngay.

## 5. Lập kế hoạch kỳ thi (thư ký)

1. **Kỳ thi và ca thi → Tạo kỳ thi**, sinh **mã đề**, tạo **ca thi** (mã ca, giờ bắt đầu/kết thúc, hồ sơ chính sách).
2. **Thí sinh → Nhập Excel/CSV**: hệ thống kiểm tra trước (trùng số báo danh, thiếu cột) rồi mới ghi. Họ tên và số
   CCCD **mã hóa** trong CSDL; tìm theo CCCD dùng chỉ mục mù.
3. **Đồng ý**: ghi nhận đồng ý sinh trắc khuôn mặt, ghi hình, phân tích âm thanh theo mẫu ở
   [Tuân thủ](../compliance/consent-forms.md). Không có đồng ý sinh trắc ⇒ điểm danh thủ công, không đăng ký khuôn mặt.
4. **Đăng ký khuôn mặt**: tải ảnh hoặc chụp bằng webcam, có hướng dẫn chất lượng. Chụp webcam đi theo ba hiệu lệnh
   *nhìn thẳng → quay trái → quay phải* (liveness chủ động như kiosk: ảnh in, ảnh trên màn hình hay người khác bị từ
   chối); tải ảnh có sẵn thì cán bộ tự đối chiếu người thật. Lưu mẫu đặc trưng đã mã hóa,
   không lưu ảnh gốc lâu hơn quy định lưu giữ.
5. **Xếp phòng** → **Xếp chỗ tối ưu (CP-SAT)**: hai thí sinh cùng lớp không ngồi kề (8 hướng), hai ghế kề khác mã đề,
   các cặp cần tách cách xa, chia đều mã đề, ưu tiên ghế hỗ trợ. Vô nghiệm thì hệ thống **giải thích** ràng buộc
   nào xung đột. 1.000 thí sinh xếp xong trong ~2 giây ([đo](../evaluation/optimizer.md)).
6. **Phân công tối ưu** giám thị: đủ người mỗi phòng-buổi, không coi môn mình dạy, không coi lớp chủ nhiệm hay người
   thân, giới hạn buổi/ngày, thời gian di chuyển giữa tòa nhà, hạn chế lặp cặp, cân bằng tải.
7. In **sơ đồ phòng thi** (PDF) dán cửa phòng.

## 6. Trong ca thi

Trưởng điểm thi chuyển ca qua các trạng thái: *Lên lịch → Điểm danh → Đang thi (tạm dừng được) → Kết thúc →
Niêm phong*. **Trung tâm chỉ huy** hiển thị mọi phòng, vụ việc mở, sức khỏe camera/Edge thời gian thực; **Hàng đợi
xử lý** xếp vụ việc theo điểm ưu tiên (mức độ × xác suất × thời gian chờ). Vụ việc không ai nhận sau thời gian chuyển
cấp tự lên Trưởng điểm thi. Chi tiết thao tác của giám thị: [Hướng dẫn giám thị](proctor.md).

## 7. Sau ca thi

1. **Niêm phong bằng chứng** (ca phải *Kết thúc*): hệ thống tính gốc Merkle trên mọi bằng chứng của ca (mã băm + siêu dữ liệu), ký
   Ed25519. Sau niêm phong, mọi sửa đổi bằng chứng đều bị phát hiện; trang ca thi hiện **Hợp lệ / KHÔNG hợp lệ**.
2. **Báo cáo toàn vẹn theo thí sinh** và **Bảng số liệu vụ việc** (theo hành vi, mức độ, thời điểm trong ca).
3. **Xuất gói bằng chứng** (ZIP): clip/ảnh + manifest băm + chữ ký — kiểm chứng độc lập được, không cần ARGUS.
   **Tải bản làm mờ** che mặt người không liên quan khi gửi ra ngoài hội đồng.
4. **Phân tích thông đồng** (ω-index với hiệu chỉnh FDR Benjamini–Hochberg trên bài làm): danh sách cặp thí sinh có
   mức trùng đáp án bất thường — **chỉ là căn cứ để xem xét**, không phải kết luận.

## 8. Xét vụ việc và khiếu nại (hội đồng)

Vòng đời vụ việc:

```mermaid
stateDiagram-v2
  [*] --> OPEN: hệ thống mở (P ≥ ngưỡng)
  OPEN --> ACKNOWLEDGED: giám thị tiếp nhận
  OPEN --> ESCALATED: quá hạn / chuyển cấp
  ACKNOWLEDGED --> ESCALATED: chuyển cấp
  OPEN --> MERGED: trùng vụ việc khác
  ACKNOWLEDGED --> MERGED
  OPEN --> CONFIRMED: xác nhận (vụ nghiêm trọng cần người thứ hai đồng ký)
  ACKNOWLEDGED --> CONFIRMED
  ESCALATED --> CONFIRMED
  OPEN --> DISMISSED: bỏ qua có lý do
  ACKNOWLEDGED --> DISMISSED
  ESCALATED --> DISMISSED
  CONFIRMED --> DECIDED: hội đồng quyết định
  DECIDED --> APPEALED: thí sinh khiếu nại
  APPEALED --> UPHELD: giữ nguyên
  APPEALED --> OVERTURNED: hủy bỏ
  DECIDED --> CLOSED
  UPHELD --> CLOSED
  OVERTURNED --> CLOSED
  DISMISSED --> CLOSED
```

Máy trạng thái được kiểm hai lớp: ở API và bằng trigger trong CSDL — không thể nhảy cóc trạng thái kể cả khi ghi
thẳng vào cơ sở dữ liệu.

Trang vụ việc có: dòng thời gian sự kiện, clip bằng chứng (kiểm SHA-256 khi mở — tệp bị sửa hiện cảnh báo đỏ), ảnh
hiện trường giám thị chụp, **giải thích** (đóng góp tỷ số hợp lý log của từng tín hiệu vào xác suất hợp nhất), ghi chú
của giám thị. **Quyết định** bắt buộc nêu căn cứ (≥ 10 ký tự) và hình thức xử lý theo quy chế; xuất **biên bản PDF**.
Khiếu nại được ghi nhận và giải quyết trên cùng vụ việc. Dữ liệu của vụ việc chưa kết thúc được **giữ pháp lý** — yêu
cầu xóa dữ liệu của thí sinh sẽ bị tạm hoãn để bảo vệ quyền khiếu nại.

## 9. Kiểm toán

**Quản trị → Nhật ký kiểm toán**: mọi thao tác nhạy cảm (đăng nhập, xem/xuất bằng chứng, quyết định, đổi chính sách,
xóa dữ liệu…) nối chuỗi băm SHA-256 — CSDL chặn sửa/xóa bằng trigger; mỗi ngày ký gốc Merkle bằng Ed25519. Kiểm
toán viên bấm **Xác minh** để tính lại toàn chuỗi. Sao lưu và khôi phục được diễn tập có kiểm chứng chuỗi kiểm toán và
mọi niêm phong ([Sao lưu và khôi phục](../ops/backup-restore.md)).

## 10. Bảo vệ dữ liệu cá nhân

- **Lưu giữ dữ liệu**: thời hạn (ngày) cho từng lớp dữ liệu theo nguyên tắc tối thiểu hóa; tác vụ nền xóa dữ liệu quá
  hạn, cấp chứng nhận xóa.
- **Quyền chủ thể dữ liệu**: tìm thí sinh theo mã (sau khi đã xác minh danh tính người yêu cầu) → **Xuất dữ liệu
  (JSON)** hoặc **Xóa theo yêu cầu** (xóa mẫu sinh trắc, telemetry; ẩn danh hồ sơ; giữ kết quả thi và vụ việc đã kết
  luận ở dạng ẩn danh) — có số chứng nhận xóa.
- Quy trình, thời hạn phản hồi và mẫu biểu: [Tuân thủ](../compliance/README.md) (Luật Bảo vệ dữ liệu cá nhân
  91/2025/QH15, Nghị định 356/2025/NĐ-CP — cần pháp chế của đơn vị rà soát trước khi áp dụng).
