# Mẫu báo cáo thí điểm ARGUS

> Điền **chỉ bằng số đo thật** của đợt thí điểm, kèm khoảng tin cậy. Ô nào chưa đo được ghi "chưa đo" và lý do —
> không ước đoán. Số liệu kỹ thuật lấy từ Console (Báo cáo), `argus-edge`/`setup check`, `scripts/sus_score.py`.

## 0. Thông tin chung

| | |
|---|---|
| Đơn vị chủ trì / văn bản cho phép | số …, ngày … |
| Thời gian | từ …/…/20… đến …/…/20… |
| Phạm vi | … điểm thi, … phòng, … camera, … máy Edge (GPU: …) |
| Người tham gia | … giám thị, … trưởng điểm thi; … tình nguyện viên (giai đoạn A); … thí sinh đồng ý (giai đoạn B) |
| Phiên bản | ARGUS …, hồ sơ chính sách … (phiên bản …) |

## 1. Tóm tắt kết quả

| Chỉ số | Mục tiêu (đã chốt trước) | Kết quả (KTC 95%) | Đạt? |
|---|---|---|---|
| FAPH — cảnh báo sai/giờ/phòng | | | |
| Recall V02 / V16 (giai đoạn A) | | | |
| Recall V04 / V07 (giai đoạn A) | | | |
| Độ trễ cảnh báo p95 | | | |
| Thời gian tiếp nhận trung vị | | | |
| SUS | | | |
| Edge trực tuyến | | | |
| Sự cố an toàn dữ liệu | 0 | | |

## 2. Độ chính xác theo hành vi (giai đoạn A — có nhãn)

| Hành vi | Số lần diễn | TP | FP | FN | Precision | Recall [Wilson 95%] | Độ trễ trung vị / p95 |
|---|---:|---:|---:|---:|---:|---|---|
| | | | | | | | |

Phân tích lỗi: liệt kê từng FN/FP quan trọng — nguyên nhân (góc camera, che khuất, ánh sáng, ngưỡng), đề xuất sửa.
**Phân tích theo nhóm**: kết quả có khác nhau theo vị trí ghế, ánh sáng, đeo kính/khẩu trang… không?

## 3. Vận hành (giai đoạn B — chế độ bóng)

| Chỉ số | Giá trị |
|---|---|
| Tổng giờ giám sát (phòng × giờ) | |
| Số cảnh báo / xác nhận / bỏ qua / chuyển cấp | |
| Lý do bỏ qua phổ biến | |
| Sự cố camera/mạng/Edge (số lần, thời gian khắc phục) | |
| Sự kiện gửi bù sau mất mạng (mất/trùng) | |
| Thời gian điểm danh trung vị qua kiosk; tỷ lệ phải xác nhận tay | |

## 4. Khả dụng

- SUS: bảng từ `scripts/sus_score.py` (n, trung bình, KTC 95%, theo vai trò).
- Tổng hợp câu hỏi mở và phỏng vấn: điều hữu ích, điều gây phiền, thông tin còn thiếu, lo ngại về quyền riêng tư.

## 5. Bảo vệ dữ liệu

| Hạng mục | Kết quả |
|---|---|
| Số người được mời / đồng ý từng mục / rút đồng ý | |
| Yêu cầu của chủ thể dữ liệu (loại, thời gian xử lý) | |
| Kiểm toán truy cập: số lần xem video/bằng chứng, có bất thường? | |
| Xóa dữ liệu sau thí điểm: ngày, chứng nhận xóa số | |

## 6. Kết luận và khuyến nghị

- Đạt/không đạt từng mục tiêu; điều kiện để triển khai rộng hơn.
- Thay đổi cần làm (ngưỡng, vị trí camera, quy trình, giao diện) — xếp theo mức ưu tiên.
- Rủi ro còn lại.

| | Họ tên | Chữ ký | Ngày |
|---|---|---|---|
| Người lập báo cáo | | | |
| Đại diện đơn vị chủ trì | | | |
