# ADR-0020 — Hợp nhất bằng chứng log-odds; con người quyết định

**Trạng thái:** Đã chấp nhận (P2)

## Bối cảnh

v1 cộng điểm vi phạm thô và tắt bớt cảnh báo vì quá nhiều báo động giả. Hệ thống không được tự xử lý thí sinh.

## Quyết định

Mỗi hành vi là một tỷ số hợp lý log (LLR) có trọng số chính sách, hệ số cho thí sinh có nhu cầu đặc biệt và độ phai theo chu kỳ bán rã; tổng log-odds bị chặn. Hệ thống chỉ mở vụ việc kèm lời giải thích "vì sao cảnh báo" và bằng chứng; giám thị xác nhận, hội đồng quyết định (bốn mắt với vụ nghiêm trọng).

## Phương án đã cân nhắc

- Cộng điểm như v1.
- Tự động kết luận vi phạm: trái nguyên tắc con người quyết định và quy định thi.

## Hệ quả

- (+) Hiệu chỉnh được bằng dữ liệu thật (Platt/isotonic, chọn ngưỡng theo ngân sách báo động giả mỗi giờ).
- (−) Trọng số hiện là giá trị khởi tạo có cơ sở; cần dữ liệu thí điểm để hiệu chỉnh (P4.5).

## Kiểm chứng trong mã

- `packages/vision-core/src/argus_vision/fusion.py`
- `ml/src/argus_ml/calibration.py`
- `docs/evaluation/report.md`
