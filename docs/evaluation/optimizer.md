# Bộ tối ưu lập kế hoạch thi (CP-SAT) — đo trên kỳ thi cỡ thật (P7)

> Ngày đo: 29/11/2026, máy phát triển i7-13620H (10 lõi/16 luồng), Windows 11, Python 3.12, OR-Tools CP-SAT.
> Dữ liệu **tổng hợp** (không có người thật), sinh bởi `scripts/bench_optimizer.py` với hạt giống cố định — tái lập
> được bằng lệnh ở mục 4.

## 1. Kịch bản

Một điểm thi THPT: N thí sinh thuộc 24 lớp; phòng 24 chỗ (lưới 4 × 6, bàn cách 1,2 m × 1,1 m, 2 ghế hỗ trợ đầu
phòng); 4 mã đề; 2% thí sinh cần chỗ hỗ trợ; 20 cặp "phải ngồi xa" (anh chị em, nghi vấn cũ). Lịch 3 ngày × 2 buổi,
mỗi phòng 2 giám thị; ~25% giáo viên dạy đúng môn thi của buổi (xung đột lợi ích), 10% bận một buổi, chủ nhiệm
không coi lớp mình, tối đa 2 buổi/ngày.

Ba bài toán, giải tuần tự như trên Console:

1. **Chia phòng** — rải các lớp sang nhiều phòng, cân bằng sĩ số, ưu tiên ghế hỗ trợ (tham lam có xen kẽ).
2. **Xếp chỗ + mã đề từng phòng** — CP-SAT: hai thí sinh cùng lớp không ngồi kề (8 hướng), hai ghế kề không cùng
   mã đề, các cặp cần tách cách ≥ 2,5 m, chia đều mã đề. Các phòng độc lập ⇒ giải song song.
3. **Phân công giám thị toàn kỳ** — CP-SAT: đủ người mỗi phòng-buổi, không trùng buổi, không xung đột lợi ích, giới
   hạn buổi/ngày, khoảng cách đổi tòa nhà, hạn chế lặp cặp giám thị, cân bằng tải.

Mọi lời giải được kiểm lại bằng bộ kiểm **độc lập** với bộ giải (`check_solution` cho xếp chỗ; kiểm ràng buộc cứng
viết riêng trong script cho phân công).

## 2. Kết quả

| N thí sinh | Phòng | Chia phòng | Xếp chỗ + mã đề (4 tiến trình) | Mỗi phòng (trung vị / tối đa) | Vi phạm | Cùng lớp kề nhau | Mã đề trùng kề | Chênh mã đề/phòng |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.000 | 43 | 0,04 s | **1,9 s** (43/43 OPTIMAL) | 0,09 / 0,17 s | 0 | 0 | 0 | ≤ 1 |
| 3.000 | 126 | — | **3,0 s** | 0,08 / 0,11 s | 0 | 0 | 0 | ≤ 1 |

| N thí sinh | Phòng-buổi | Giám thị | Giới hạn CP-SAT | Thời gian (gồm dựng mô hình) | Trạng thái | Chênh tải (buổi) | Vi phạm ràng buộc cứng |
|---:|---:|---:|---:|---:|---|---:|---:|
| 1.000 | 258 | 141 | 10 s | **13,4 s** | FEASIBLE | 5 | 0 |
| 1.000 | 258 | 141 | 30 s | 33,4 s | FEASIBLE | 4 | 0 |
| 1.000 | 258 | 141 | 60 s | 63,8 s | FEASIBLE | 4 | 0 |
| 3.000 | 756 | 407 | 60 s | 145 s | **UNKNOWN** (không tìm được lời giải) | — | — |

## 3. Đọc kết quả

- **Xếp chỗ** không phải nút thắt: mỗi phòng giải tối ưu (OPTIMAL) dưới 0,2 s; tổng thời gian tăng gần tuyến tính
  theo số phòng và chia đều cho số lõi. 3.000 thí sinh xếp xong trong 3 giây, không vi phạm ràng buộc nào.
- **Phân công giám thị** là bài toán toàn kỳ (ràng buộc tải và lặp cặp nối mọi buổi với nhau) nên khó hơn nhiều:
  ở quy mô một điểm thi điển hình (≈ 1.000 thí sinh, 258 phòng-buổi) có lời giải hợp lệ sau ~13 s và cải thiện
  cân bằng tải khi cho thêm thời gian; CP-SAT không chứng minh được tối ưu trong 60 s (trạng thái FEASIBLE).
- **Giới hạn đã biết**: gộp 3.000 thí sinh (756 phòng-buổi) vào **một** mô hình thì CP-SAT không tìm được lời giải
  trong 60 s. Kỳ thi lớn cần **phân rã theo điểm thi/ngày** (mỗi điểm thi có đội giám thị riêng — đúng thực tế tổ
  chức) — chưa làm, ghi ở lộ trình. Console hiện báo rõ "hết thời gian giải — tăng time_limit hoặc giảm quy mô" thay
  vì trả kết quả sai.

## 4. Tái lập

```bash
uv run python scripts/bench_optimizer.py --candidates 1000 --seed 1 --proctor-limit-s 10 --out var/bench/opt-1000.json
uv run python scripts/bench_optimizer.py --candidates 3000 --seed 2 --proctor-limit-s 60 --out var/bench/opt-3000.json
```
