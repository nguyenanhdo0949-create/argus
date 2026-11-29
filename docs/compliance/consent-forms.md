# Mẫu đồng ý

Nội dung đồng ý được lưu trong hệ thống theo **mục đích + phiên bản + băm văn bản + thời điểm + kênh** (bảng `consent`,
API `POST /api/v1/candidates/{id}/consents`, văn bản hiện hành: `GET /api/v1/candidates/consent-texts/current`). Khi sửa
câu chữ dưới đây phải tăng phiên bản trong `CONSENT_TEXTS` (apps/api/src/argus_api/modules/candidates.py) để bản ghi đồng
ý cũ vẫn chứng minh được thí sinh đã đồng ý với văn bản nào.

Nguyên tắc: **tự nguyện, cụ thể, tách riêng** cho dữ liệu sinh trắc; không gộp với việc đăng ký dự thi; từ chối không làm
mất quyền dự thi; rút đồng ý dễ như khi đồng ý.

## Mẫu A — Xác nhận đã được thông báo (giám sát phòng thi)

Mục đích trong hệ thống: `VIDEO_MONITORING` (phiên bản v1), `AUDIO_MONITORING` (v1).

> Tôi, [họ tên], mã thí sinh [mã], xác nhận đã đọc Thông báo xử lý dữ liệu cá nhân của [đơn vị] ngày […]: phòng thi có
> ghi hình và phân tích hành vi bằng AI để bảo đảm liêm chính; âm thanh được phân tích tại chỗ và không lưu âm thanh gốc
> trừ khi có vụ việc; mọi kết luận vi phạm do con người đưa ra và tôi có quyền khiếu nại.
>
> Ngày […] · Chữ ký / xác nhận điện tử […]

## Mẫu B — Đồng ý riêng xử lý dữ liệu sinh trắc (khuôn mặt)

Mục đích trong hệ thống: `BIOMETRIC_VERIFICATION` (phiên bản v1).

> Tôi đồng ý để [đơn vị] xử lý dữ liệu khuôn mặt của tôi (dữ liệu sinh trắc học) **chỉ nhằm xác thực danh tính tại kỳ
> thi**. Mẫu khuôn mặt được mã hóa, không chia sẻ cho bên thứ ba và bị xóa khi hết thời hạn lưu trữ ([1 năm]) hoặc khi tôi
> rút lại sự đồng ý. Tôi có quyền từ chối và chọn **xác thực thủ công bằng giấy tờ**; việc từ chối không ảnh hưởng quyền dự
> thi của tôi.
>
> ☐ Tôi đồng ý  ☐ Tôi không đồng ý — tôi chọn xác thực thủ công
>
> Ngày […] · Chữ ký / xác nhận điện tử […]

**Rút đồng ý:** gửi yêu cầu theo [dsr-process.md](dsr-process.md). Cán bộ ghi nhận bằng
`POST /api/v1/candidates/{id}/consents` với `{"purpose": "BIOMETRIC_VERIFICATION", "granted": false}` — hệ thống ghi thời
điểm rút và **xóa ngay mẫu khuôn mặt**; các lần xác thực trước đó vẫn hợp lệ.

## Mẫu C — Cha mẹ / người giám hộ (thí sinh là trẻ em)

Dùng kèm Mẫu B khi thí sinh là trẻ em theo quy định pháp luật về bảo vệ dữ liệu cá nhân của trẻ em (đơn vị xác định độ
tuổi áp dụng theo văn bản hiện hành; với trẻ đủ tuổi theo luật định, cần **cả** sự đồng ý của trẻ).

> Tôi, [họ tên], là [cha/mẹ/người giám hộ] của thí sinh [họ tên], mã [mã], ngày sinh […], đã đọc Thông báo xử lý dữ liệu
> cá nhân và:
> ☐ đồng ý  ☐ không đồng ý — để [đơn vị] xử lý dữ liệu khuôn mặt của con/người được giám hộ chỉ nhằm xác thực danh tính
> tại kỳ thi, theo các điều kiện ở Mẫu B.
>
> Số điện thoại liên hệ […] · Ngày […] · Chữ ký […]
>
> Ý kiến của thí sinh (nếu thuộc diện phải lấy ý kiến): ☐ đồng ý ☐ không đồng ý · Chữ ký […]

## Lưu hồ sơ

- Bản giấy: lưu theo hồ sơ thi; bản điện tử: bảng `consent` (mục đích, phiên bản, băm văn bản, thời điểm, kênh, IP).
- Không lấy mẫu khuôn mặt (`POST /candidates/{id}/enrollment`) khi chưa có bản ghi đồng ý `BIOMETRIC_VERIFICATION` còn hiệu
  lực — hệ thống kiểm tra điều này.
