# Kế hoạch thí điểm ARGUS (P7.3)

> **Điều kiện bắt buộc trước mọi thí điểm có người thật:** (1) văn bản cho phép của người có thẩm quyền tổ chức thi
> (hiệu trưởng/sở) — mẫu đề nghị ở [Đơn đề nghị thí điểm](permission-request.md); (2) DPIA đã được pháp chế của đơn vị
> rà soát và phê duyệt ([DPIA](../compliance/dpia.md)); (3) thông báo xử lý dữ liệu tới thí sinh/phụ huynh và giáo
> viên; (4) **đồng ý bằng văn bản, tự nguyện** của từng người tham gia — với học sinh chưa thành niên cần đồng ý của
> cha mẹ/người giám hộ theo quy định ([Phiếu đồng ý](consent.md)). Thiếu một trong bốn điều kiện ⇒ **không** thí điểm.
> Tài liệu này là khung kế hoạch; mọi con số mục tiêu phải được đơn vị chốt trước khi bắt đầu (đăng ký trước).

## 1. Mục tiêu

1. **Độ chính xác thực tế**: precision/recall theo hành vi và số cảnh báo sai mỗi giờ mỗi phòng (FAPH) trên video phòng
   thi thật có nhãn — điều P4 chưa đo được ([báo cáo đợt 1](../evaluation/report.md)).
2. **Khả dụng**: điểm SUS của giám thị và trưởng điểm thi; thời gian từ cảnh báo tới khi có người tiếp nhận.
3. **Vận hành**: độ trễ cảnh báo, tỷ lệ Edge trực tuyến, sự cố camera/mạng, thời gian cài đặt và hỗ trợ.
4. **Quy trình**: điểm danh, xử lý cảnh báo, niêm phong, xuất bằng chứng, khiếu nại chạy đúng trong điều kiện thật.

## 2. Thiết kế: "chế độ bóng" (shadow mode)

- Kỳ thi vẫn tổ chức **đúng quy chế hiện hành**; giám thị coi thi như bình thường.
- ARGUS chạy song song; **cảnh báo không được dùng để xử lý thí sinh** trong thời gian thí điểm. Một giám thị quan sát
  (không coi phòng) ghi nhận cảnh báo và đối chiếu thực tế để đo; vi phạm thật (nếu có) xử lý theo quy chế như khi
  không có ARGUS.
- Hai giai đoạn: **(A) thi thử có kịch bản** với tình nguyện viên (diễn lại hành vi theo [giao thức dữ liệu](../data/protocol.md),
  có nhãn chuẩn) → **(B) bài kiểm tra định kỳ** (ít rủi ro) ở chế độ bóng. Không thí điểm ở kỳ thi tốt nghiệp/tuyển sinh.

## 3. Phạm vi

| Hạng mục | Đề xuất |
|---|---|
| Điểm thi / phòng | 1 điểm thi, 2–4 phòng (mỗi phòng 2 camera), 1 kiosk điểm danh |
| Thời gian | 4–6 tuần: chuẩn bị 2 tuần · lắp đặt + UAT 1 tuần · giai đoạn A 1 tuần · giai đoạn B 1–2 tuần · đánh giá 1 tuần |
| Người tham gia | 6–10 giám thị/trưởng điểm thi; tình nguyện viên giai đoạn A; học sinh các phòng giai đoạn B (đã đồng ý) |
| Hạ tầng | 1 máy chủ Core on-prem, 1–2 máy Edge (GPU), mạng LAN riêng cho camera |

## 4. Vai trò

| Vai trò | Trách nhiệm |
|---|---|
| Đơn vị chủ trì (nhà trường) | cho phép, chỉ định đầu mối, phê duyệt DPIA, quyết định dừng/tiếp tục |
| Đầu mối bảo vệ dữ liệu | rà soát đồng ý, giám sát quyền truy cập, tiếp nhận yêu cầu của chủ thể dữ liệu, xử lý sự cố |
| Nhóm ARGUS | cài đặt, nghiệm thu, hỗ trợ tại chỗ, thu thập chỉ số, gán nhãn theo hướng dẫn, viết báo cáo |
| Giám thị quan sát | đối chiếu cảnh báo với thực tế, ghi phiếu quan sát |
| Giám thị/trưởng điểm thi | dùng ARGUS theo kịch bản, trả lời bảng SUS và phỏng vấn |

## 5. Chỉ số và ngưỡng thành công (đơn vị chốt trước — gợi ý)

| Chỉ số | Cách đo | Gợi ý ngưỡng |
|---|---|---|
| FAPH (cảnh báo sai/giờ/phòng) | cảnh báo bị đánh giá sai ÷ giờ giám sát (khoảng tin cậy 95% Poisson) | ≤ 0,5 |
| Recall theo hành vi (giai đoạn A) | so với nhãn chuẩn, khoảng Wilson 95% | V02, V16 ≥ 0,9; V04, V07 ≥ 0,7 |
| Độ trễ cảnh báo p95 | từ đầu hành vi (nhãn) tới lúc cảnh báo hiện trên điện thoại | ≤ 10 s |
| Thời gian tiếp nhận trung vị | từ cảnh báo tới "Đã nhận" | ≤ 60 s |
| SUS | [bảng hỏi SUS](sus.md), ≥ 8 người trả lời | ≥ 70 (mức "tốt") |
| Edge trực tuyến | thời gian heartbeat đều ÷ thời gian ca thi | ≥ 99% |
| An toàn dữ liệu | sự cố lộ/truy cập trái phép | 0 |

## 6. Dữ liệu

- **Thu**: sự kiện, clip bằng chứng, nhật ký vận hành (mặc định của ARGUS); **riêng giai đoạn A** ghi video liên tục
  để gán nhãn — chỉ với tình nguyện viên đã đồng ý mục này.
- **Lưu giữ**: video gán nhãn xóa sau khi hoàn thành đánh giá (tối đa 90 ngày, đơn vị chốt); dữ liệu vận hành theo
  chính sách lưu giữ của ARGUS; có chứng nhận xóa.
- **Truy cập**: chỉ nhóm được chỉ định, qua tài khoản cá nhân có MFA; mọi lần xem ghi kiểm toán.
- **Công bố**: chỉ số liệu tổng hợp; không công bố hình ảnh người tham gia; khuôn mặt làm mờ trong mọi minh họa.

## 7. Rủi ro và giảm thiểu

| Rủi ro | Giảm thiểu |
|---|---|
| Thí sinh lo lắng vì bị "AI giám sát" | thông báo rõ chế độ bóng, cảnh báo không dùng để xử lý; giải đáp trước buổi thi |
| Cảnh báo sai gây gián đoạn | giám thị coi thi không nhận cảnh báo trong giai đoạn B; chỉ giám thị quan sát xem |
| Lộ dữ liệu hình ảnh | mạng LAN riêng, mã hóa, MFA, kiểm toán; quy trình [ứng phó sự cố](../compliance/breach-response.md) (thông báo 72 giờ) |
| Hỏng thiết bị trong giờ thi | Edge lưu-chuyển tiếp; giám thị coi thi không phụ thuộc ARGUS |
| Thiên lệch theo đặc điểm người (ánh sáng, màu da, kính…) | phân tích lỗi theo nhóm trong báo cáo; ngưỡng khuôn mặt điều chỉnh có kiểm soát |

## 8. Điều kiện dừng

Dừng ngay và báo đơn vị chủ trì khi: có sự cố lộ dữ liệu; người tham gia hoặc phụ huynh rút đồng ý hàng loạt hay khiếu
nại; ARGUS gây gián đoạn buổi thi; phát hiện thiên lệch nghiêm trọng. Người tham gia rút đồng ý bất kỳ lúc nào mà
không chịu hệ quả gì — dữ liệu của họ bị xóa theo [quy trình](../compliance/dsr-process.md).

## 9. Sản phẩm đầu ra

- [Biên bản nghiệm thu kỹ thuật (UAT)](uat-scenarios.md) có chữ ký.
- Bộ dữ liệu có nhãn giai đoạn A (nội bộ, theo [datasheet](../data/datasheet-argus-exam-v1.md)).
- [Báo cáo thí điểm](report-template.md): chỉ số mục 5 kèm khoảng tin cậy, SUS, phản hồi định tính, sự cố, khuyến nghị.
