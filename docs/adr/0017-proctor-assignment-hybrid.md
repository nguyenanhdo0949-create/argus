# ADR-0017 — Phân công giám thị lai: tham lam + cận dưới + CP-SAT

**Trạng thái:** Đã chấp nhận (sau P7)

## Bối cảnh

Mô hình CP-SAT đầu tiên viết ràng buộc "không ở hai nơi cùng lúc" cho từng cặp phòng × từng người: 3.000 thí sinh thành ~19 triệu mệnh đề, CP-SAT không ra lời giải sau 145 giây.

## Quyết định

(1) Lịch ca là đồ thị khoảng ⇒ một AtMostOne cho mỗi nhóm ca cùng chứa một thời điểm. (2) Tham lam theo thời gian + cân bằng cục bộ; qua bộ kiểm ràng buộc cứng độc lập và đạt cận dưới số học của độ chênh tải ⇒ tối ưu, không gọi CP-SAT. (3) Còn lại: CP-SAT, gợi ý đầy đủ mọi biến, presolve nhẹ cho mô hình lớn, tối đa 8 luồng; ràng buộc lặp cặp thêm lười. (4) Vô nghiệm: dựng lại mô hình có biến giả định để giải thích.

## Phương án đã cân nhắc

- Phân rã theo điểm thi: đúng thực tế nhưng không giải quyết gốc rễ là cách viết mô hình.

## Hệ quả

- (+) 3.000 thí sinh tối ưu trong 0,3 s; 10.000 trong 3,7 s; vẫn giải thích được khi vô nghiệm.
- (−) Kết quả có thể khác nhau giữa hai lần chạy ở chế độ nhiều luồng (mọi kết quả đều hợp lệ và được lưu kèm seed).

## Kiểm chứng trong mã

- `packages/optimizer/src/argus_optimizer/proctors.py`
- `docs/evaluation/optimizer.md`
