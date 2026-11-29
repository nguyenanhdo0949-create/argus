# ADR-0010 — OR-Tools CP-SAT cho xếp chỗ, mã đề và phân công giám thị

**Trạng thái:** Đã chấp nhận (P1)

## Bối cảnh

Xếp chỗ và phân công là bài toán nhiều ràng buộc cứng (cùng lớp không ngồi kề, mã đề xen kẽ, xung đột lợi ích, tải tối đa); người lập lịch cần biết vì sao vô nghiệm.

## Quyết định

CP-SAT (Apache-2.0) cho cả hai bài toán; mỗi phòng xếp chỗ là một mô hình độc lập chạy song song; khi vô nghiệm, biến giả định chỉ ra nhóm ràng buộc mâu thuẫn bằng câu tiếng Việt. Xem thêm ADR-0017.

## Phương án đã cân nhắc

- Heuristic tự viết: không chứng minh được tối ưu/vô nghiệm.
- MILP: kém hơn với ràng buộc logic rời rạc.

## Hệ quả

- (+) Mọi lời giải qua bộ kiểm độc lập; 10.000 thí sinh xếp chỗ 418/418 phòng tối ưu.
- (−) Phải viết mô hình cẩn thận để không bùng nổ kích thước (bài học ADR-0017).

## Kiểm chứng trong mã

- `packages/optimizer/`
- `docs/evaluation/optimizer.md`
