# Đánh giá watermark đề thi (P5.8 — R&D)

> Sinh tự động bởi `argus-ml bench watermark` lúc 2026-11-23 05:54 (seed 21, 739 s).
> Trang đề tổng hợp A4 ~150 dpi (1240×1754), nội dung giả; khóa bí mật dùng riêng cho đánh giá.

## Phương pháp

Mỗi bản đề phát cho một thí sinh mang **mã bản in 32 bit ngẫu nhiên** (sổ đăng ký ánh xạ về thí sinh/ca/mã
đề) + CRC-32, nhúng ẩn theo hai kênh trong miền DCT khối 8×8 của độ sáng:

1. **Dải giữa** (11 hệ số), trải phổ theo chip của khóa, biên độ theo che lấp thị giác (vùng chữ mạnh, nền yếu);
2. **DC** của khối nền phẳng ±2 mức trên tông giấy 250 — sống sót JPEG vì JPEG lượng tử DC rất mịn.

Tải tin lặp theo ô 128×128 px phủ cả trang ⇒ giải mã mù được từ một mảnh cắt bất kỳ (dò 64 lệch pixel ×
256 pha ô); ảnh bị đổi tỉ lệ được ước lượng tỉ lệ từ chu kỳ lặp của chính ô watermark (tự tương quan),
CRC-32 xác nhận ứng viên đúng. Khóa sai hoặc ảnh không có watermark ⇒ không giải ra mã nào.

## Độ ẩn

PSNR **41.8 dB**, SSIM **0.9758** so với trang gốc ở tông giấy 250. Ở tỉ lệ 1:1 nền giấy có
lấm tấm rất nhẹ khi đặt cạnh bản gốc; ở cỡ xem bình thường không nhận ra.

## Độ bền

| Biến đổi | Truy đúng | Nhận nhầm | Độ tin cậy TB | Thời gian giải TB (s) |
|---|---:|---:|---:|---:|
| Không biến đổi | 6/6 | 0 | 4.76 | 2.4 |
| JPEG chất lượng 90 | 6/6 | 0 | 3.56 | 3.1 |
| JPEG chất lượng 75 | 6/6 | 0 | 3.56 | 3.5 |
| JPEG chất lượng 50 | 6/6 | 0 | 3.59 | 2.7 |
| JPEG chất lượng 30 | 6/6 | 0 | 3.39 | 2.5 |
| Nhiễu Gauss σ = 6 | 6/6 | 0 | 3.09 | 2.8 |
| Đổi tương phản/độ sáng | 6/6 | 0 | 4.38 | 2.5 |
| Thu nhỏ 0,5× (biết khổ gốc) | 6/6 | 0 | 3.22 | 2.5 |
| Phóng 1,5× (biết khổ gốc) | 6/6 | 0 | 4.45 | 2.6 |
| Cắt giữ 50% cạnh (vị trí ngẫu nhiên) | 6/6 | 0 | 4.84 | 0.6 |
| Cắt giữ 25% cạnh (vị trí ngẫu nhiên) | 6/6 | 0 | 4.13 | 0.2 |
| Chụp màn hình lan truyền (tỉ lệ lạ + cắt + JPEG) | 6/6 | 0 | 3.11 | 6.2 |
| In–quét mô phỏng (mờ + nhiễu + JPEG) | 6/6 | 0 | 2.79 | 2.5 |
| Xoay 1° (chưa nắn thẳng) | 0/6 | 0 | — | 2.5 |

**Nhận nhầm trên trang không có watermark:** 0/15 lượt (gồm ảnh gốc, JPEG, chụp màn hình).

## Đọc kết quả và giới hạn

- Bền với các biến đổi **số** điển hình khi đề bị phát tán qua mạng: nén lại JPEG, đổi cỡ, cắt một phần, chụp
  màn hình rồi gửi qua ứng dụng nhắn tin.
- Các trường hợp chưa đạt toàn bộ: Xoay 1° (chưa nắn thẳng).
- **Xoay/chụp nghiêng bằng điện thoại**: lưới khối 8×8 bị phá — cần bước nắn thẳng phối cảnh (tìm 4 góc trang
  rồi biến đổi về khổ gốc) trước khi giải; chưa làm ở bản R&D này.
- **In–quét thật** khác mô phỏng (bán sắc của máy in, độ lệch màu, giấy): cần thử với máy in/máy quét thật của
  đơn vị; đề in giấy nên kết hợp thêm cách đánh dấu theo bố cục (dịch dòng/khoảng chữ) vốn bền hơn với in–quét.
- Truy vết chỉ ra **bản in nào** bị lộ, không tự kết luận ai làm lộ: hội đồng thi xác minh theo quy chế.

## Tái lập

```powershell
ml/.venv/Scripts/argus-ml bench watermark --out ml/runs/watermark
```
