# Hồ sơ đánh giá tác động xử lý dữ liệu cá nhân — ARGUS

> Mẫu điền sẵn cho một đơn vị triển khai ARGUS **tại chỗ (on-prem)**. Các ô `[…]` do đơn vị hoàn thiện. Xem lưu ý pháp
> lý ở [README](README.md). Phiên bản hồ sơ: 1.0 · Ngày lập: […] · Lần rà soát kế tiếp: trước mỗi kỳ thi lớn hoặc khi
> thay đổi hệ thống (thêm loại cảm biến, đổi mô hình AI, đổi nơi lưu trữ).

## 1. Các bên

| Vai trò | Thông tin |
|---|---|
| Bên kiểm soát dữ liệu | [Tên trường / hội đồng thi], địa chỉ […], người đại diện […] |
| Đầu mối bảo vệ dữ liệu | [Họ tên, chức vụ, email, điện thoại] |
| Bên xử lý dữ liệu | Không có khi triển khai tại chỗ và đơn vị tự vận hành. Nếu thuê hỗ trợ vận hành/SaaS: [tên nhà cung cấp], hợp đồng xử lý dữ liệu số […] |
| Nơi lưu trữ | Máy chủ đặt tại [địa điểm]; không chuyển dữ liệu ra nước ngoài |

## 2. Mô tả hoạt động xử lý

**Mục đích (duy nhất):** bảo đảm liêm chính kỳ thi — (a) xác thực đúng người dự thi; (b) phát hiện, ghi nhận dấu hiệu vi
phạm quy chế thi để cán bộ coi thi xử lý kịp thời; (c) lưu bằng chứng phục vụ xử lý vi phạm và giải quyết khiếu nại.
Không dùng cho mục đích khác (đánh giá học lực, kỷ luật ngoài kỳ thi, quảng cáo, huấn luyện mô hình thương mại).

**Luồng dữ liệu:** camera/micro/cảm biến trong phòng thi → máy Edge tại điểm thi (phân tích tại chỗ, chỉ gửi sự kiện) →
máy chủ Core (lưu sự kiện, vụ việc, bằng chứng đã mã hóa) → Console cho người có thẩm quyền theo phân quyền và khung giờ.

| Nhóm dữ liệu | Ví dụ | Phân loại | Nguồn |
|---|---|---|---|
| Định danh thí sinh | Họ tên, mã thí sinh, lớp, ngày sinh | Cơ bản | Danh sách dự thi do đơn vị nhập |
| Giấy tờ | Số CCCD/định danh | Cơ bản, mã hóa trường + chỉ mục mù | Đơn vị nhập |
| **Sinh trắc khuôn mặt** | Mẫu đặc trưng (embedding) mã hóa, ảnh thu nhỏ mã hóa | **Nhạy cảm** — cần đồng ý riêng | Lấy mẫu khi đăng ký (có đồng ý) |
| Hình ảnh/video phòng thi | Clip ngắn quanh thời điểm sự kiện; ghi hình liên tục (nếu bật) | Có thể gián tiếp nhận dạng | Camera phòng thi |
| Âm thanh | Chỉ đặc trưng phân tích tại Edge; không lưu âm thanh thô trừ đoạn bằng chứng của vụ việc | Có thể nhạy cảm | Micro phòng thi |
| Hành vi | Sự kiện (loại hành vi, thời điểm, độ tin cậy), tổng hợp theo phút | Cơ bản | Edge |
| Thiết bị thi (thi trên máy) | Telemetry ứng dụng thi, đáp án đã băm khi nộp | Cơ bản | Ứng dụng thi |
| Vô tuyến | Cường độ tín hiệu, địa chỉ MAC **đã băm** | Cơ bản | Cảm biến RF |
| Cán bộ | Tài khoản, vai trò, nhật ký thao tác | Cơ bản | Hệ thống |

**Chủ thể dữ liệu:** thí sinh — **có thể là trẻ em** (học sinh phổ thông); cán bộ coi thi, hội đồng thi; người khác
xuất hiện trong khung hình (cán bộ, khách).

**Người được truy cập:** theo ma trận quyền (Phần VII.2 kế hoạch): giám thị chỉ xem phòng được phân công trong khung giờ;
trưởng điểm thi trong điểm thi của mình; hội đồng xem vụ việc được giao; kiểm toán chỉ xem siêu dữ liệu. Không vai trò nào
giải mã trực tiếp mẫu sinh trắc.

**Thời hạn lưu (mặc định, chỉnh được):** video liên tục 30 ngày; bằng chứng vụ bị bác 30 ngày; bằng chứng vụ xác nhận 5
năm; mẫu sinh trắc 1 năm hoặc đến khi rút đồng ý; nhật ký kiểm toán 5 năm; hồ sơ thi theo quy chế. Xóa tự động hằng ngày
kèm chứng nhận xóa (`worker.apply_retention`).

## 3. Cơ sở xử lý

| Hoạt động | Cơ sở | Ghi chú |
|---|---|---|
| Quản lý danh sách thí sinh, xếp chỗ, coi thi | Thực hiện quy chế thi của cơ quan quản lý giáo dục | [Đơn vị điền văn bản quy chế áp dụng] |
| Ghi hình, phân tích hành vi phòng thi | Quy chế thi + thông báo trước cho thí sinh | Thông báo: [privacy-notice.md](privacy-notice.md) |
| **Xác thực khuôn mặt** | **Đồng ý riêng, tự nguyện, bằng văn bản/điện tử** của thí sinh (và người giám hộ với trẻ em) | Luôn có phương án thay thế: kiểm tra giấy tờ thủ công — từ chối không ảnh hưởng quyền dự thi |
| Phân tích âm thanh | Quy chế thi + thông báo | Không lưu âm thanh thô |

> Đơn vị cần xác nhận với pháp chế cơ sở pháp lý cụ thể cho việc ghi hình phòng thi theo quy chế áp dụng.

## 4. Tính cần thiết và tương xứng

- Giám sát bằng camera đã là thực tiễn phổ biến ở phòng thi; ARGUS **giảm** lượng dữ liệu so với ghi hình liên tục thuần
  túy: phân tích tại chỗ, chỉ lưu clip quanh sự kiện, tín hiệu chi tiết không rời Edge.
- Sinh trắc chỉ dùng để xác thực 1:1 (đúng người đăng ký), không nhận dạng 1:N trong đám đông; không có nhận diện cảm xúc.
- Có phương án không sinh trắc (kiểm tra giấy tờ).
- Quyết định vi phạm luôn do con người; hệ thống hiển thị bằng chứng và độ tin cậy, không tự kết luận.

## 5. Đánh giá rủi ro

Thang: Khả năng (T/TB/C) × Mức độ (T/TB/C). "Sau" là sau khi áp dụng biện pháp.

| # | Rủi ro | Trước | Biện pháp | Sau |
|---|---|---|---|---|
| R1 | Lộ mẫu sinh trắc / video do truy cập trái phép | TB×C | Mã hóa trường (KEK ngoài CSDL), RLS, MFA bắt buộc vai trò đặc quyền, phân quyền theo khung giờ, nhật ký chuỗi băm, mTLS Edge, image ký số | T×C |
| R2 | **Kết luận oan do AI nhận sai** (người không vi phạm bị nghi) | C×C | Con người quyết định; ngưỡng cảnh báo hiệu chỉnh theo tỷ lệ báo động giả; bằng chứng clip kèm theo; quyền khiếu nại; đánh giá độ chính xác công bố (`docs/evaluation/`) | TB×TB |
| R3 | Sai lệch theo nhóm (màu da, khuyết tật, cử động đặc thù) | TB×C | Đánh giá theo nhóm trong giao thức dữ liệu (`docs/data/protocol.md`); điều chỉnh hợp lý (accommodation) theo thí sinh; con người quyết định | TB×TB |
| R4 | Dùng dữ liệu sai mục đích (theo dõi ngoài kỳ thi) | TB×C | Quyền xem trực tiếp chỉ trong khung giờ được phân công; không có chức năng nhận dạng đám đông; kiểm toán định kỳ | T×TB |
| R5 | Lưu giữ quá hạn | TB×TB | Xóa tự động theo chính sách + chứng nhận xóa | T×T |
| R6 | Mất/trộm máy Edge tại điểm thi | TB×TB | Mã hóa ổ đĩa, thu hồi thiết bị từ Console (khóa API + chứng chỉ mTLS vô hiệu ngay), dữ liệu tạm trên Edge ít và có thời hạn | T×TB |
| R7 | Người không liên quan xuất hiện trong bằng chứng khi chia sẻ (khiếu nại, cơ quan chức năng) | C×TB | Bản xuất làm mờ khuôn mặt người không liên quan; bản gốc chỉ cho hội đồng | T×T |
| R8 | Dữ liệu trẻ em | C×C | Đồng ý của cha mẹ/người giám hộ cho sinh trắc; thông báo dễ hiểu; tối thiểu hóa | TB×TB |
| R9 | Cán bộ lạm quyền (xem, tải bằng chứng không cần thiết) | TB×TB | Phân quyền tối thiểu, mọi lần xem/tải bằng chứng ghi nhật ký giám sát (custody log), kiểm toán | T×TB |
| R10 | Gián đoạn hệ thống làm mất bằng chứng | TB×TB | Lưu-chuyển tiếp tại Edge, sao lưu/khôi phục định kỳ, niêm phong Merkle chống sửa | T×TB |

## 6. Rủi ro tồn dư và kết luận

Rủi ro tồn dư chính: R2/R3 (sai số AI và công bằng giữa các nhóm) — được kiểm soát bằng nguyên tắc **con người quyết
định** và quyền khiếu nại, nhưng không loại bỏ được hoàn toàn. Kết luận: [được phép triển khai / triển khai có điều kiện /
không triển khai], điều kiện kèm theo: […].

## 7. Kế hoạch hành động trước triển khai

- [ ] Hoàn thiện mục 1, 3, 6 và gửi hồ sơ theo yêu cầu của cơ quan chuyên trách (thời hạn theo văn bản hiện hành).
- [ ] Niêm yết thông báo, thu đồng ý sinh trắc (kèm người giám hộ với trẻ em) theo [consent-forms.md](consent-forms.md).
- [ ] Phân công đầu mối nhận yêu cầu của chủ thể dữ liệu ([dsr-process.md](dsr-process.md)) và ứng phó sự cố ([breach-response.md](breach-response.md)).
- [ ] Tập huấn cán bộ: nguyên tắc con người quyết định, bảo mật tài khoản, không chụp/ghi lại màn hình.
- [ ] Bật MFA cho vai trò đặc quyền; kiểm tra chính sách lưu giữ trong Console.

## 8. Phê duyệt

| | Họ tên | Chức vụ | Ngày | Chữ ký |
|---|---|---|---|---|
| Lập hồ sơ | | | | |
| Đầu mối bảo vệ dữ liệu | | | | |
| Lãnh đạo đơn vị | | | | |
