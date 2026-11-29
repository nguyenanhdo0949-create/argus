# ADR-0024 — Đa ngôn ngữ: tiếng Anh cho màn hình thí sinh, Console cán bộ giữ tiếng Việt

**Trạng thái:** Đã chấp nhận (sau P7) — chốt hạng mục P3.2

## Bối cảnh

Kế hoạch P3.2 có "i18n vi/en". Người dùng ARGUS gồm hai nhóm rất khác nhau:

- **Cán bộ** (giám thị, trưởng điểm thi, thư ký, hội đồng, thanh tra) — làm việc theo quy chế thi, biên bản, quyết
  định bằng tiếng Việt; thuật ngữ nghiệp vụ (vụ việc, đồng ký, niêm phong, khiếu nại) gắn với văn bản pháp lý. Console
  ~15.000 dòng giao diện; dịch toàn bộ mà không có người duyệt thuật ngữ pháp lý dễ sai nghĩa đúng ở chỗ quan trọng nhất.
- **Thí sinh** — chỉ chạm hai màn hình: kiosk điểm danh ở cửa phòng và trang thi trên máy. Trường có chương trình liên
  kết/quốc tế thì có thí sinh không đọc được tiếng Việt; với họ, hiểu sai hiệu lệnh "quay mặt sang trái" hay điều
  khoản ghi nhận trong giờ thi là vấn đề công bằng và minh bạch.

## Quyết định

- **Màn hình thí sinh song ngữ Việt/Anh**: kiosk điểm danh và trang thi (`lib/i18n.ts`, từ điển theo màn hình
  `messages.ts`). Không thêm thư viện; `defineMessages` buộc bản tiếng Anh có **đúng** các khóa của bản tiếng Việt
  (lỗi biên dịch nếu thiếu/thừa); tham số dạng `{ten}`; thuộc tính `lang` của trang đổi theo để trình đọc màn hình đọc
  đúng giọng.
  - Kiosk dùng chung: **không nhớ** lựa chọn — mỗi người tiếp theo bắt đầu bằng tiếng Việt.
  - Trang thi: nhớ trên máy thi (localStorage) — thí sinh tải lại trang không phải chọn lại.
  - Thông điệp do Core trả về (lý do không điểm danh được…) giữ **nguyên văn tiếng Việt**, có nhãn "for the proctor"
    và `lang="vi"` — giám thị đối chiếu đúng câu chữ hệ thống ghi.
- **Console cán bộ giữ tiếng Việt** ở v2. Hạ tầng i18n đã sẵn sàng; mở rộng sang Console khi có nhu cầu thật và người
  duyệt thuật ngữ pháp lý.

## Phương án đã cân nhắc

- **next-intl / i18next cho toàn ứng dụng**: chuẩn và mạnh, nhưng thêm phụ thuộc và định tuyến theo ngôn ngữ cho một
  nhu cầu hiện chỉ có ở hai màn hình; phần lớn công sức là dịch và duyệt thuật ngữ chứ không phải thư viện.
- **Mã lý do từ Core để dịch phía Console**: đúng hướng về lâu dài (đổi API trả `reason_code`), để dành khi Console cán
  bộ cần đa ngôn ngữ.

## Hệ quả

- (+) Thí sinh quốc tế tự làm được thủ tục điểm danh và làm bài; không thêm phụ thuộc; kiểm thử e2e cả hai ngôn ngữ
  (gồm axe ở bản tiếng Anh).
- (−) Cán bộ không đọc tiếng Việt chưa dùng được Console; lý do từ Core chưa dịch.

## Kiểm chứng trong mã

- `apps/web/lib/i18n.ts`
- `apps/web/app/kiosk/[sessionId]/messages.ts`, `apps/web/app/exam/messages.ts`
- `apps/web/e2e/kiosk-qr.spec.ts`, `apps/web/e2e/exam.spec.ts`
