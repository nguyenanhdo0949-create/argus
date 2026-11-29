# Bảng hỏi khả dụng SUS cho giám thị

**System Usability Scale** (SUS — Brooke, 1996) gồm 10 câu, thang 5 mức; cho một điểm 0–100 so sánh được với hàng
nghìn nghiên cứu (trung bình ngành ≈ 68). Bản dịch dưới đây do nhóm ARGUS dịch; chưa có bản tiếng Việt chuẩn hóa — khuyến
nghị dịch xuôi–ngược với người thứ hai trước khi dùng cho công bố.

## Cách thực hiện

- Phát **ngay sau** buổi thi đầu tiên người tham gia dùng ARGUS (và lặp lại sau buổi cuối để so sánh), trước khi thảo
  luận nhóm — tránh bị ảnh hưởng ý kiến người khác.
- Ẩn danh: chỉ ghi vai trò (giám thị / trưởng điểm thi) và số buổi đã dùng.
- Trả lời **mọi** câu; không chắc thì chọn mức 3. Không giải thích nghĩa câu hỏi theo hướng gợi ý.

## Phiếu

Mức: 1 = Hoàn toàn không đồng ý · 2 = Không đồng ý · 3 = Trung lập · 4 = Đồng ý · 5 = Hoàn toàn đồng ý

| # | Câu hỏi | 1 | 2 | 3 | 4 | 5 |
|---|---|:-:|:-:|:-:|:-:|:-:|
| 1 | Tôi nghĩ mình muốn sử dụng hệ thống này thường xuyên. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 2 | Tôi thấy hệ thống phức tạp một cách không cần thiết. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 3 | Tôi thấy hệ thống dễ sử dụng. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 4 | Tôi nghĩ mình cần người hỗ trợ kỹ thuật mới dùng được hệ thống này. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 5 | Tôi thấy các chức năng của hệ thống kết hợp với nhau tốt. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 6 | Tôi thấy hệ thống có quá nhiều điểm thiếu nhất quán. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 7 | Tôi nghĩ hầu hết mọi người sẽ học cách dùng hệ thống này rất nhanh. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 8 | Tôi thấy hệ thống rất rườm rà, khó thao tác. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 9 | Tôi cảm thấy rất tự tin khi sử dụng hệ thống. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 10 | Tôi phải học rất nhiều thứ trước khi có thể bắt đầu dùng hệ thống này. | ☐ | ☐ | ☐ | ☐ | ☐ |

**Câu hỏi mở (không tính điểm SUS):**

1. Lúc nào trong buổi thi bạn thấy ARGUS hữu ích nhất? Lúc nào gây phiền nhất?
2. Có cảnh báo nào bạn thấy không hợp lý? Vì sao?
3. Thông tin nào trên thẻ cảnh báo bạn cần mà chưa có?
4. Bạn có lo ngại gì về quyền riêng tư của thí sinh khi dùng hệ thống?

## Tính điểm

Câu lẻ (tích cực): điểm = mức − 1. Câu chẵn (tiêu cực): điểm = 5 − mức. SUS = tổng × 2,5 (0–100).

```bash
uv run python scripts/sus_score.py var/pilot/sus.csv --out var/pilot/sus-report.md
```

`sus.csv`: cột `respondent,role,q1,…,q10` (mức 1–5). Script báo trung bình, độ lệch chuẩn, khoảng tin cậy 95% (phân
phối t), trung vị, điểm theo vai trò và hạng theo thang Sauro–Lewis (A+ ≥ 84,1 … F < 51,7); loại phiếu thiếu câu hoặc
ngoài thang và ghi rõ số phiếu bị loại. Với < 8 phiếu, khoảng tin cậy rất rộng — báo cáo kèm cảnh báo.

| SUS | Hạng (Sauro–Lewis) | Diễn giải thường dùng |
|---:|---|---|
| ≥ 84,1 | A+ | xuất sắc |
| 80,8 – 84,0 | A | rất tốt |
| 78,9 – 80,7 | A− | rất tốt |
| 77,2 – 78,8 · 74,1 – 77,1 · 72,6 – 74,0 | B+ · B · B− | tốt |
| 71,1 – 72,5 | C+ | khá |
| 65,0 – 71,0 | C | trung bình (≈ 68) |
| 62,7 – 64,9 | C− | dưới trung bình |
| 51,7 – 62,6 | D | kém |
| < 51,7 | F | không chấp nhận được |

Tham khảo: Brooke, J. (1996). *SUS: A "quick and dirty" usability scale*. Sauro, J. & Lewis, J. R. (2016).
*Quantifying the User Experience*, 2nd ed.
