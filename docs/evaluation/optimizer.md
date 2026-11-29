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

Đo lại sau khi viết lại mô hình phân công giám thị (xem mục 3). Xếp chỗ chạy 4 tiến trình song song.

| N thí sinh | Phòng | Chia phòng | Xếp chỗ + mã đề (4 tiến trình) | Mỗi phòng (trung vị / tối đa) | Vi phạm | Cùng lớp kề nhau | Mã đề trùng kề | Chênh mã đề/phòng |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.000 | 43 | 0,03 s | **1,8 s** (43/43 OPTIMAL) | 0,09 / 0,11 s | 0 | 0 | 0 | ≤ 1 |
| 3.000 | 126 | 0,31 s | **3,3 s** (126/126 OPTIMAL) | 0,08 / 0,11 s | 0 | 0 | 0 | ≤ 1 |
| 10.000 | 418 | 4,0 s | **9,9 s** (418/418 OPTIMAL) | 0,09 / 0,12 s | 0 | 0 | 0 | ≤ 1 |

Phân công giám thị (giới hạn thời gian như Console: 10 s; kịch bản chặt cho 30 s):

| N thí sinh | Phòng-buổi | Giám thị (dư so với tối thiểu) | Thời gian | Trạng thái | Chênh tải (buổi) | Vi phạm ràng buộc cứng | Cách ra lời giải |
|---:|---:|---:|---:|---|---:|---:|---|
| 1.000 | 258 | 141 (60%) | **0,03 s** | OPTIMAL | 1 | 0 | tham lam + cân bằng, đạt cận dưới |
| 3.000 | 756 | 407 (60%) | **0,32 s** | OPTIMAL | 1 | 0 | tham lam + cân bằng, đạt cận dưới |
| 10.000 | 2.508 | 1.341 (60%) | **3,7 s** | OPTIMAL | 1 | 0 | tham lam + cân bằng, đạt cận dưới |
| 1.000 | 258 | 98 (10%, chặt) | **6,4 s** | OPTIMAL | 2 | 0 | CP-SAT 8 luồng, 1 vòng thêm ràng buộc lặp cặp |
| 3.000 | 756 | 281 (10%, chặt) | 31 s (giới hạn 30 s) | FEASIBLE | 2 | 0 | CP-SAT 8 luồng |

Trước khi viết lại (P7, cùng máy): 1.000 thí sinh FEASIBLE sau 13,4 s với chênh tải 5; 3.000 thí sinh **không tìm được
lời giải sau 145 s**.

## 3. Đọc kết quả

- **Xếp chỗ** không phải nút thắt: mỗi phòng giải tối ưu dưới 0,2 s; tổng thời gian tăng gần tuyến tính theo số phòng
  và chia đều cho số lõi.
- **Phân công giám thị** trước đây chậm vì cách viết mô hình, không phải vì bài toán: ràng buộc "không ở hai nơi cùng
  lúc" được viết thành một mệnh đề cho **từng cặp phòng × từng giám thị** — 3.000 thí sinh là ~19 triệu mệnh đề, riêng
  bước presolve của CP-SAT đã quá thời gian. Mô hình mới:
    1. Lịch ca là **đồ thị khoảng**: mọi cặp ca chồng lấn cùng chứa thời điểm bắt đầu của ca muộn hơn ⇒ chỉ cần một
       ràng buộc AtMostOne cho mỗi nhóm "cùng chứa một thời điểm" (≈ 2.400 ràng buộc thay cho 19 triệu mệnh đề).
       Khoảng nghỉ đổi tòa nhà viết theo nhóm (ngày, giờ, tòa) thay cho từng cặp phòng.
    2. **Tham lam + cân bằng cục bộ** trước: gán theo thời gian, người ít việc trước, rồi chuyển lượt coi từ người tải
       cao sang người tải thấp khi không vi phạm gì. Lời giải qua **bộ kiểm ràng buộc cứng độc lập** và đạt **cận dưới**
       độ chênh tải (0 nếu tổng lượt chia hết cho số người, ngược lại 1) thì đã là tối ưu — trả ngay, khỏi gọi CP-SAT.
       Đây là trường hợp thường gặp khi đủ người.
    3. Không đạt cận dưới (thiếu người, nhiều xung đột): **CP-SAT** với mọi ràng buộc là cứng, lời giải bước 2 làm gợi
       ý **đầy đủ** mọi biến, presolve nhẹ cho mô hình lớn, tối đa 8 luồng. Ràng buộc lặp cặp giám thị thêm dần đúng
       các cặp vi phạm (sinh ràng buộc lười) khi có trên 80 giám thị.
    4. **Vô nghiệm**: dựng lại mô hình có biến giả định để chỉ ra nhóm ràng buộc gây mâu thuẫn (như trước).
- Kịch bản chặt (chỉ dư 10% giám thị) vẫn khó hơn hẳn: 3.000 thí sinh cần ~30 s và chưa chứng minh được tối ưu. Khi hết
  giờ mà chưa có lời giải, Console báo rõ "hết thời gian giải" thay vì trả kết quả sai; người lập lịch có thể tăng
  giới hạn thời gian (tối đa 120 s) hoặc bổ sung giám thị.
- Kiểm thử: 24 test đơn vị, trong đó kiểm thử thuộc tính (Hypothesis) đối chiếu mọi lời giải với bộ kiểm độc lập; chạy
  thêm 400 bài toán ngẫu nhiên khi đổi mô hình — 0 vi phạm.

## 4. Tái lập

```bash
uv run python scripts/bench_optimizer.py --candidates 1000 --seed 1 --out var/bench/opt-1000.json
uv run python scripts/bench_optimizer.py --candidates 3000 --seed 2 --out var/bench/opt-3000.json
uv run python scripts/bench_optimizer.py --candidates 10000 --seed 4 --out var/bench/opt-10000.json
uv run python scripts/bench_optimizer.py --candidates 3000 --seed 2 --proctor-slack 1.1 --proctor-limit-s 30 --out var/bench/opt-3000-tight.json
```
