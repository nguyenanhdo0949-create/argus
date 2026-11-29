# Kịch bản nghiệm thu người dùng (UAT)

Thực hiện sau khi cài đặt, **trước** buổi thi thí điểm đầu tiên, trên đúng hạ tầng sẽ dùng. Các mục đánh dấu ⚙ đã có
kiểm thử tự động tương ứng (`tests/e2e/onprem_acceptance.py` — 30 bước); UAT vẫn làm lại bằng tay để người dùng thật
xác nhận. Dữ liệu dùng trong UAT là **dữ liệu giả** (thí sinh tổng hợp, người thử là nhóm dự án) — không dùng hồ sơ
học sinh thật.

Ghi kết quả: **Đ** (đạt) / **K** (không đạt — ghi mã lỗi ở cột ghi chú) / **—** (không áp dụng).

## A. Cài đặt và bảo mật nền

| Mã | Kịch bản | Kết quả mong đợi | KQ | Ghi chú |
|---|---|---|---|---|
| A1 ⚙ | Chạy trình cài đặt trên máy chủ sạch | xong trong ≤ 30 phút; `setup check` 15/15 mục | | |
| A2 ⚙ | Mở Console từ máy giám thị đã cài root CA | khóa xanh, không cảnh báo chứng chỉ | | |
| A3 ⚙ | Đăng nhập quản trị bằng mật khẩu tạm | bắt đổi mật khẩu, rồi bắt cài MFA; trước đó không xem được dữ liệu | | |
| A4 | Đăng nhập sai 6 lần | tài khoản tạm khóa lũy tiến; nhật ký ghi `auth.login_failed` | | |
| A5 ⚙ | Gọi API của Edge qua cổng 443 | 404 | | |
| A6 | Sao lưu và diễn tập khôi phục (`scripts/backup_restore_drill.py`) | chuỗi kiểm toán và mọi niêm phong hợp lệ trên bản khôi phục | | |

## B. Chuẩn bị kỳ thi (quản trị, thư ký)

| Mã | Kịch bản | Kết quả mong đợi | KQ | Ghi chú |
|---|---|---|---|---|
| B1 | Tạo người dùng giám thị với môn dạy và lớp chủ nhiệm | mật khẩu tạm hiện một lần | | |
| B2 ⚙ | Tạo điểm thi, phòng; sinh sơ đồ lưới; kiểm tra độ phủ camera | sơ đồ đúng kích thước; vùng phủ DORI hiển thị | | |
| B3 ⚙ | Tạo Edge, cài trên máy Edge, kích hoạt | Edge ACTIVE, `doctor` đạt mọi mục | | |
| B4 | Khai báo camera, hiệu chuẩn vùng ghế | video lên Console; ghế khớp ảnh | | |
| B5 | Nhập danh sách thí sinh (CSV có 1 dòng lỗi) | báo lỗi đúng dòng, không ghi gì cho tới khi sửa | | |
| B6 | Ghi nhận đồng ý; đăng ký khuôn mặt cho người đồng ý | người không đồng ý sinh trắc bị chặn đăng ký mặt | | |
| B7 | Xếp chỗ CP-SAT, phân công giám thị | không cùng lớp kề nhau; không giám thị coi môn mình dạy; in sơ đồ PDF | | |

## C. Trong ca thi (giám thị, trưởng điểm thi)

| Mã | Kịch bản | Kết quả mong đợi | KQ | Ghi chú |
|---|---|---|---|---|
| C1 | Kiosk: thí sinh đã đăng ký mặt điểm danh | thành công, hiện số ghế, trong ≤ 10 s | | |
| C2 | Kiosk: đưa ảnh in/màn hình điện thoại vào camera | không điểm danh được; chuyển giám thị xác nhận | | |
| C3 | Điểm danh thủ công không ghi lý do | bị chặn; có lý do thì được, nhật ký ghi lại | | |
| C4 | Giám thị A mở phòng không được phân công (đổi đường dẫn) | bị từ chối | | |
| C5 | Giám thị A xem phòng mình ngoài khung giờ trực | bị từ chối | | |
| C6 | Che ống kính camera 10 s | cảnh báo V16 trong ≤ 10 s | | |
| C7 | Người thử rời ghế 30 s; rời ghế 4 s | 30 s ⇒ cảnh báo V02; 4 s ⇒ **không** cảnh báo | | |
| C8 | Người thử cầm điện thoại sử dụng trên bàn | cảnh báo V04 kèm clip | | |
| C9 | Tiếp nhận → xác nhận vi phạm không mô tả | bị chặn; có mô tả thì vụ nghiêm trọng chờ đồng ký | | |
| C10 | Trưởng điểm thi đồng ký | vụ việc CONFIRMED | | |
| C11 | Bỏ qua cảnh báo không chọn lý do | bị chặn | | |
| C12 | Không ai tiếp nhận cảnh báo 60 s | tự chuyển cấp trưởng điểm thi | | |
| C13 ⚙ | Rút cáp mạng máy Edge 2 phút giữa ca rồi cắm lại | Edge DEGRADED/offline; sau khi có mạng gửi bù đủ, không trùng | | |
| C14 | Chụp ảnh hiện trường từ điện thoại | ảnh gắn vào vụ việc kèm mã băm | | |

## D. Sau ca thi (trưởng điểm thi, hội đồng, kiểm toán)

| Mã | Kịch bản | Kết quả mong đợi | KQ | Ghi chú |
|---|---|---|---|---|
| D1 | Niêm phong khi ca chưa kết thúc | bị chặn | | |
| D2 | Kết thúc ca → niêm phong → kiểm tra | "Hợp lệ"; gốc Merkle + chữ ký hiển thị | | |
| D3 | Xuất gói bằng chứng; kiểm chứng ngoài ARGUS | mã băm từng tệp khớp manifest | | |
| D4 | Xuất bản làm mờ | khuôn mặt không liên quan bị che | | |
| D5 | Hội đồng quyết định thiếu căn cứ (< 10 ký tự) | bị chặn; đủ thì xuất biên bản PDF | | |
| D6 | Ghi nhận khiếu nại → giữ nguyên / hủy bỏ | trạng thái UPHELD / OVERTURNED, có kiểm toán | | |
| D7 | Yêu cầu xóa dữ liệu của thí sinh có vụ việc chưa kết thúc | bị tạm hoãn (giữ pháp lý) | | |
| D8 | Xuất dữ liệu (JSON) cho thí sinh | đủ dữ liệu của chính người đó, không lẫn người khác | | |
| D9 | Kiểm toán viên xác minh nhật ký | chuỗi băm hợp lệ | | |

## Biên bản nghiệm thu

| | Họ tên | Chức vụ | Chữ ký | Ngày |
|---|---|---|---|---|
| Đại diện đơn vị chủ trì | | | | |
| Đầu mối bảo vệ dữ liệu | | | | |
| Đại diện nhóm ARGUS | | | | |

Kết luận: ☐ Đạt — đủ điều kiện thí điểm ☐ Đạt có điều kiện: ……… ☐ Không đạt
