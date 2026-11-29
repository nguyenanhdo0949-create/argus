# Ứng phó sự cố lộ lọt / xâm phạm dữ liệu cá nhân

> Mốc **72 giờ** thông báo cơ quan chuyên trách bảo vệ dữ liệu cá nhân (Luật 91/2025/QH15 — theo các bản phân tích
> Điều 23) áp dụng cho vi phạm có thể gây tổn hại đến quốc phòng, an ninh, trật tự xã hội hoặc tính mạng, sức khỏe, danh
> dự, nhân phẩm, tài sản của chủ thể dữ liệu. Đơn vị xác nhận cơ quan tiếp nhận và mẫu thông báo theo văn bản hiện hành.

## 1. Vai trò

| Vai trò | Người | Nhiệm vụ |
|---|---|---|
| Chỉ huy sự cố | [Đầu mối bảo vệ dữ liệu] | Quyết định khoanh vùng, thông báo, đóng sự cố |
| Kỹ thuật | [Quản trị ARGUS / vận hành] | Thu thập dấu vết, khoanh vùng, khắc phục |
| Pháp chế / truyền thông | [..] | Nội dung thông báo cơ quan chức năng, chủ thể dữ liệu |

## 2. Các bước (đồng hồ 72 giờ tính từ lúc **phát hiện**)

| Thời điểm | Việc |
|---|---|
| T+0 | Ghi nhận: ai phát hiện, lúc nào, dấu hiệu gì. Mở hồ sơ sự cố `INC-<năm>-<số>`. Không xóa dấu vết |
| ≤ T+4h | **Khoanh vùng**: thu hồi tài khoản/khóa bị lộ (Console: khóa người dùng, thu hồi Edge ⇒ khóa API + chứng chỉ mTLS vô hiệu ngay; đổi `ARGUS_JWT_SECRET` ⇒ mọi access token mất hiệu lực, đồng thời thu hồi các refresh token trong CSDL ⇒ mọi phiên phải đăng nhập lại); chặn truy cập mạng bất thường |
| ≤ T+24h | **Đánh giá**: dữ liệu nào, của bao nhiêu người, mức nhạy cảm (sinh trắc? trẻ em?), đã bị mã hóa hay chưa (dữ liệu C3/C4 mã hóa trường — lộ CSDL mà không lộ KEK thì nội dung không đọc được), khả năng gây tổn hại |
| ≤ T+72h | **Thông báo cơ quan chuyên trách** (nếu thuộc diện) — nội dung tối thiểu: mô tả sự cố, thời điểm, loại và số lượng dữ liệu/chủ thể, hậu quả có thể, biện pháp đã/sẽ áp dụng, đầu mối liên hệ. Thông báo muộn phải nêu lý do |
| Khi cần | **Thông báo chủ thể dữ liệu** bị ảnh hưởng (nhất là sinh trắc, trẻ em): điều gì xảy ra, dữ liệu nào, họ nên làm gì, kênh hỗ trợ |
| Sau sự cố | Khắc phục gốc rễ, xoay vòng khóa (KEK, khóa ký, CA Edge — xem `docs/security/mtls.md`), rà soát nhật ký, cập nhật hồ sơ đánh giá tác động, rút kinh nghiệm trong 2 tuần |

## 3. Nguồn dấu vết trong ARGUS

- Nhật ký kiểm toán chuỗi băm (`/api/v1/audit`, kiểm chứng `/api/v1/audit/verify`): đăng nhập, xem/tải bằng chứng, xuất
  dữ liệu, thay đổi quyền. Chuỗi băm + gốc ký theo ngày cho biết nhật ký có bị sửa hay không.
- Nhật ký giám sát bằng chứng (custody log): ai xem/tải bằng chứng nào, mục đích, IP.
- Log truy cập reverse proxy (Caddy — đã lọc bí mật), log Core có `request_id`.
- Trạng thái Edge (`status.json`, heartbeat), danh sách chứng chỉ Edge (`cert_serial`).

## 4. Diễn tập

Tối thiểu mỗi năm một lần (hoặc trước kỳ thi lớn): kịch bản "lộ khóa API một Edge" và "tài khoản giám thị bị chiếm",
đo thời gian khoanh vùng, kiểm tra mẫu thông báo đã sẵn sàng.
