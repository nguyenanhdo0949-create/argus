# ADR-0012 — Chiến lược giấy phép mô hình; mã nguồn AGPL-3.0

**Trạng thái:** Đã chấp nhận (P2, P7)

## Bối cảnh

Bộ phát hiện và tư thế dùng YOLO11 của Ultralytics (AGPL-3.0); phân phối kèm mô hình AGPL ràng buộc giấy phép của sản phẩm.

## Quyết định

Phát hành ARGUS dưới AGPL-3.0, ghi đủ thành phần bên thứ ba và giấy phép mô hình. Bản thương mại đóng mã cần đổi sang mô hình Apache-2.0 (ví dụ RT-DETR/D-FINE) hoặc mua giấy phép doanh nghiệp của Ultralytics.

## Phương án đã cân nhắc

- Đóng mã ngay: vi phạm AGPL khi dùng mô hình Ultralytics.

## Hệ quả

- (+) Hợp lệ pháp lý cho bản mã nguồn mở, minh bạch thành phần.
- (−) Doanh nghiệp muốn đóng mã phải thay mô hình hoặc mua giấy phép (có model card ghi rõ).

## Kiểm chứng trong mã

- `LICENSE`
- `THIRD_PARTY_NOTICES.md`
- `docs/model-cards/yolo11-detect-pose.md`
