# Quy trình thực hiện quyền của chủ thể dữ liệu

> Áp dụng cho thí sinh (và cha mẹ/người giám hộ), cán bộ, và người khác có dữ liệu trong ARGUS. Thời hạn theo Nghị định
> 356/2025/NĐ-CP (theo các bản phân tích Điều 5 — đơn vị đối chiếu văn bản gốc và ghi lại tại đây khi rà soát).

## 1. Tiếp nhận

| Bước | Việc | Thời hạn |
|---|---|---|
| 1 | Nhận yêu cầu qua [email / mẫu đơn / trực tiếp]; ghi sổ: số hồ sơ `DSR-<năm>-<số>`, ngày nhận, loại yêu cầu | Ngay |
| 2 | **Xác minh danh tính** người yêu cầu (đối chiếu giấy tờ với hồ sơ thí sinh; người giám hộ: giấy tờ chứng minh quan hệ). Không xác minh được ⇒ đề nghị bổ sung, chưa tính thời hạn | — |
| 3 | **Xác nhận đã nhận yêu cầu hợp lệ** gửi người yêu cầu (nêu số hồ sơ, thời hạn dự kiến) | ≤ **2 ngày làm việc** |
| 4 | Thực hiện theo mục 2, lưu kết quả vào hồ sơ | Theo bảng dưới |
| 5 | Trả lời người yêu cầu (kết quả, hoặc lý do từ chối/tạm hoãn kèm căn cứ và đường khiếu nại) | Trong thời hạn |

Gia hạn: tối đa **một lần**, phải giải trình bằng văn bản lý do (yêu cầu phức tạp, khối lượng lớn) và báo người yêu cầu
trước khi hết hạn ban đầu.

## 2. Thực hiện theo loại yêu cầu

| Yêu cầu | Thời hạn* | Cách làm trong ARGUS | Ghi chú |
|---|---|---|---|
| Xem / nhận bản sao dữ liệu | 10 ngày | Quản trị tổ chức: `GET /api/v1/candidates/{id}/data-export` ⇒ tệp JSON (`argus.dsr_export.v1`) | Gồm hồ sơ, đồng ý, xếp chỗ/điểm danh, bài làm, vụ việc + khiếu nại, sự kiện, tổng hợp theo phút, báo cáo liêm chính, nhật ký truy cập hồ sơ. Không gồm: đặc trưng sinh trắc, danh tính người khác |
| Bản sao hình ảnh/video bằng chứng | 10 ngày | `GET /api/v1/sessions/{id}/evidence-package?redact=true` ⇒ gói đã làm mờ khuôn mặt người không liên quan | Kiểm tra bằng mắt trước khi gửi (bộ phát hiện có thể bỏ sót mặt quá nhỏ/bị che) |
| Chỉnh sửa | 10 ngày | Khảo thí sửa hồ sơ thí sinh trên Console | Không sửa được sự kiện/bằng chứng (chống sửa) — ghi chú phản bác vào vụ việc |
| Rút đồng ý sinh trắc | 15 ngày | `POST /api/v1/candidates/{id}/consents` `{"purpose":"BIOMETRIC_VERIFICATION","granted":false}` ⇒ ghi thời điểm rút, **xóa ngay mẫu khuôn mặt** | Từ kỳ thi sau xác thực thủ công |
| Phản đối / hạn chế xử lý | 15 ngày | Đánh giá từng trường hợp; giám sát phòng thi theo quy chế thường không thể dừng riêng một thí sinh — giải thích căn cứ; có thể bố trí điều chỉnh hợp lý (accommodation) | Ghi lý do vào hồ sơ |
| Xóa | 20 ngày | Quản trị tổ chức: `POST /api/v1/candidates/{id}/erase` `{"request_ref","reason"}` | Xem mục 3 |

\* Thời hạn khi chỉ đơn vị tự xử lý; nếu có bên xử lý hoặc bên thứ ba: 15 / 20 / 30 ngày tương ứng.

## 3. Xóa dữ liệu — quy tắc của hệ thống

- **Tạm hoãn (giữ pháp lý)** khi thí sinh còn vụ việc chưa có kết cục cuối (đang mở, đã kết luận nhưng còn thời hạn khiếu
  nại, đang khiếu nại): API trả 409 kèm lý do. Trả lời người yêu cầu: lý do, căn cứ và thời điểm dự kiến xóa được — giữ
  dữ liệu ở đây là để bảo vệ chính quyền khiếu nại của thí sinh.
- **Xóa hẳn**: mẫu sinh trắc, thông tin điều chỉnh hợp lý (có thể chứa thông tin sức khỏe), telemetry máy thi, tổng hợp
  hành vi theo phút, báo cáo liêm chính.
- **Ẩn danh hóa** hồ sơ thí sinh: bỏ họ tên, ngày sinh, số giấy tờ (kể cả chỉ mục tra cứu), email, lớp; mã thí sinh thay
  bằng mã giả `DEL-…`; hồ sơ vô hiệu.
- **Giữ lại (đã ẩn danh)**: kết quả thi, điểm danh, vụ việc đã kết luận cùng sự kiện/bằng chứng (đến khi hết thời hạn lưu
  giữ thì tự xóa), bản ghi đồng ý (đánh dấu đã rút — chứng cứ tính hợp pháp trước đây), nhật ký kiểm toán (chuỗi băm).
- Mỗi lần xóa sinh **chứng nhận xóa** (`deletion_certificate`: phạm vi, số mục, băm SHA-256 của phạm vi, người duyệt) và
  bản ghi kiểm toán `dsr.erased`. Gửi số chứng nhận cho người yêu cầu.

## 4. Hồ sơ và kiểm soát

- Sổ theo dõi yêu cầu (mẫu): số hồ sơ · ngày nhận · loại · người yêu cầu (đã xác minh) · ngày xác nhận · hạn · ngày hoàn
  thành · kết quả · người xử lý · số chứng nhận xóa (nếu có).
- Mọi thao tác xuất/xóa đều có nhật ký kiểm toán (`dsr.data_exported`, `dsr.erased`, `consent.withdrawn`) — kiểm toán viên
  đối chiếu định kỳ với sổ theo dõi.
- Gửi tệp xuất cho người yêu cầu qua kênh an toàn (tệp nén có mật khẩu gửi riêng, hoặc trao trực tiếp); không gửi qua
  kênh công khai.
