# Bộ hồ sơ tuân thủ bảo vệ dữ liệu cá nhân (P6.5)

> **Không phải tư vấn pháp lý.** Đây là bộ mẫu do nhóm phát triển soạn để đơn vị triển khai (trường, hội đồng thi)
> hoàn thiện. Trước khi vận hành thật phải được cán bộ pháp chế / chuyên gia bảo vệ dữ liệu của đơn vị rà soát và đối
> chiếu với văn bản pháp luật hiện hành. Các mốc thời hạn dưới đây lấy từ văn bản luật và các bài phân tích Nghị định
> 356/2025/NĐ-CP — **phải đối chiếu với văn bản gốc**.

| Tài liệu | Dùng khi | Người chịu trách nhiệm |
|---|---|---|
| [dpia.md](dpia.md) — Hồ sơ đánh giá tác động xử lý dữ liệu cá nhân | Trước khi bắt đầu xử lý; cập nhật khi thay đổi | Bên kiểm soát dữ liệu (đơn vị tổ chức thi) |
| [privacy-notice.md](privacy-notice.md) — Thông báo xử lý dữ liệu cá nhân | Gửi thí sinh/phụ huynh trước kỳ thi; niêm yết tại điểm thi | Đơn vị tổ chức thi |
| [consent-forms.md](consent-forms.md) — Mẫu đồng ý (chung, sinh trắc riêng, người giám hộ) | Đăng ký dự thi / trước khi lấy mẫu khuôn mặt | Đơn vị tổ chức thi |
| [dsr-process.md](dsr-process.md) — Quy trình thực hiện quyền của chủ thể dữ liệu | Khi nhận yêu cầu xem, sửa, xóa, rút đồng ý, phản đối | Đầu mối bảo vệ dữ liệu + quản trị ARGUS |
| [breach-response.md](breach-response.md) — Ứng phó sự cố lộ lọt dữ liệu | Khi phát hiện/nghi ngờ vi phạm | Đầu mối bảo vệ dữ liệu + đội vận hành |

## Căn cứ chính

- **Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15** — Quốc hội thông qua 26/6/2025, hiệu lực 01/01/2026
  (Công báo số 971+972 ngày 24/7/2025). Dữ liệu sinh trắc học là dữ liệu cá nhân nhạy cảm. Có nghĩa vụ lập hồ sơ đánh
  giá tác động xử lý dữ liệu cá nhân và **thông báo vi phạm cho cơ quan chuyên trách chậm nhất 72 giờ** sau khi phát
  hiện vi phạm có thể gây tổn hại (theo các bản phân tích: Điều 21, 22, 23).
- **Nghị định 356/2025/NĐ-CP** (31/12/2025) hướng dẫn thi hành — thời hạn xử lý yêu cầu của chủ thể dữ liệu (theo các
  bài phân tích Điều 5): xác nhận đã nhận yêu cầu hợp lệ trong 2 ngày làm việc; xem/chỉnh sửa/cung cấp 10 ngày (15 ngày
  nếu có bên xử lý hoặc bên thứ ba); xóa 20 ngày (30 ngày); rút đồng ý/hạn chế/phản đối 15 ngày (20 ngày); được gia hạn
  một lần có giải trình.
- Quy chế thi của cơ quan quản lý giáo dục áp dụng cho kỳ thi (căn cứ cho việc giám sát phòng thi và lưu hồ sơ thi).

## Cam kết thiết kế của ARGUS (có thể kiểm chứng trong mã nguồn)

| Nguyên tắc | Hiện thực |
|---|---|
| Giới hạn mục đích | Chỉ phục vụ liêm chính thi cử; không có nhận diện cảm xúc; không dùng dữ liệu để chấm điểm học sinh ngoài kỳ thi |
| Tối thiểu hóa | Tín hiệu từng khung hình ở lại Edge, Core chỉ nhận sự kiện + tổng hợp theo phút; không lưu âm thanh thô; RF băm MAC |
| Con người quyết định | Hệ thống chỉ đề xuất; mọi kết luận vi phạm do người có thẩm quyền đưa ra, có nhật ký kiểm toán |
| Bảo mật | Mã hóa trường dữ liệu nhạy cảm (khóa ngoài CSDL), RLS theo tổ chức, MFA, mTLS Edge↔Core, nhật ký chuỗi băm — xem `docs/security/` |
| Lưu giữ có thời hạn | Mặc định: video liên tục 30 ngày; bằng chứng vụ bị bác 30 ngày; bằng chứng vụ xác nhận 5 năm; mẫu sinh trắc 1 năm; nhật ký kiểm toán 5 năm — chỉnh được theo đơn vị, xóa tự động có chứng nhận |
| Quyền chủ thể | API xuất dữ liệu của thí sinh, xóa/ẩn danh có kiểm tra giữ pháp lý, rút đồng ý sinh trắc ⇒ xóa mẫu |
| Chia sẻ bằng chứng | Bản xuất làm mờ khuôn mặt người không liên quan; bản gốc giữ nguyên, có niêm phong Merkle |

## Nguồn

- [Luật 91/2025/QH15 — Công báo](https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2025/6/45578/57730-1-2025971-97291-2025-qh15.pdf)
- [Luật 91/2025/QH15 — Thư viện Pháp luật](https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Luat-Bao-ve-du-lieu-ca-nhan-2025-so-91-2025-QH15-625628.aspx)
- [Nghị định 356/2025/NĐ-CP — Thư viện Pháp luật](https://thuvienphapluat.vn/van-ban/Quyen-dan-su/Nghi-dinh-356-2025-ND-CP-huong-dan-Luat-Bao-ve-du-lieu-ca-nhan-687428.aspx)
- [Phân tích thời hạn xử lý yêu cầu (Điều 5 NĐ 356/2025)](https://www.abs.vn/ap-dung-thoi-han-cu-the-de-xu-ly-yeu-cau-cua-chu-the-du-lieu-ca-nhan/)
- [Điểm mới NĐ 356/2025 so với NĐ 13/2023 — Luật Việt An](https://luatvietan.vn/diem-moi-cua-nghi-dinh-356-2025-so-voi-nghi-dinh-13-2023-ve-huong-dan-bao-ve-du-lieu-ca-nhan.html)
