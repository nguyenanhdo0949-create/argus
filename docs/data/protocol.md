# Giao thức thu thập dữ liệu ARGUS-EXAM v1

> Mục đích: tạo bộ dữ liệu video phòng thi **có nhãn, có đồng ý**, đủ để đo khoa học độ chính xác từng
> hành vi (P/R/F1 kèm khoảng tin cậy), số cảnh báo sai mỗi giờ (FAPH), độ trễ cảnh báo và mức chênh
> lệch giữa các nhóm người (công bằng). Đây là điều kiện để mọi con số hiệu năng của ARGUS có giá trị.
>
> Trạng thái: **đã thiết kế, chưa thực hiện** — cần nhà trường cho phép, tình nguyện viên và người gán nhãn.

## 1. Câu hỏi cần trả lời

| # | Câu hỏi | Chỉ số | Mục tiêu chấp nhận |
|---|---|---|---|
| Q1 | Hệ thống bắt được bao nhiêu hành vi thật? | Recall theo hành vi, CI 95% bootstrap theo phiên | V02, V03, V16 ≥ 0,95; V04, V07 ≥ 0,85; V08–V10 ≥ 0,70 |
| Q2 | Cảnh báo có đúng không? | Precision theo hành vi | ≥ 0,80 cho hành vi CRITICAL/HIGH |
| Q3 | Giám thị bị làm phiền bao nhiêu? | FAPH (cảnh báo sai / giờ / phòng 30 thí sinh) | ≤ 1,0 tổng; ≤ 0,2 cho CRITICAL |
| Q4 | Cảnh báo đến nhanh không? | Trung vị & p95 thời gian từ lúc bắt đầu hành vi tới lúc cảnh báo | Trung vị ≤ t_on + 2 s |
| Q5 | Có thiên lệch theo nhóm người không? | Chênh lệch recall/FAPH giữa các lát cắt | Chênh lệch tuyệt đối ≤ 0,05 (hoặc CI chồng nhau) |
| Q6 | Xác thực khuôn mặt tin cậy đến đâu? | TAR@FAR, EER, APCER/BPCER của liveness | TAR ≥ 0,99 @ FAR 1e-3 trên ảnh kiosk |

## 2. Đạo đức và pháp lý

- Căn cứ: Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (hiệu lực 01/01/2026), Nghị định 356/2025/NĐ-CP;
  khuôn mặt là **dữ liệu sinh trắc học — dữ liệu nhạy cảm**.
- Chỉ người **từ đủ 18 tuổi**, tự nguyện, ký phiếu đồng ý riêng cho từng mục đích:
  (a) ghi hình để huấn luyện/đánh giá, (b) dùng khuôn mặt để đánh giá xác thực, (c) xuất hiện trong
  ảnh minh họa đã làm mờ. Có thể rút đồng ý bất cứ lúc nào; dữ liệu của người rút bị xóa trong 30 ngày.
- Hội đồng đạo đức/khoa học của trường duyệt giao thức trước khi ghi hình; có bản đánh giá tác động
  xử lý dữ liệu cá nhân (DPIA) kèm theo.
- **Không** dùng dữ liệu kỳ thi thật. Mọi "gian lận" là diễn theo kịch bản; vật dụng là đồ giả
  (điện thoại tắt nguồn, phao in sẵn nội dung vô hại).
- Lưu trữ mã hóa (AES-256), truy cập theo vai trò, nhật ký truy cập; thời hạn lưu 24 tháng; không công
  bố khuôn mặt; mã hóa định danh người tham gia bằng mã giả `S001…`; bảng đối chiếu tên ↔ mã giữ riêng.

## 3. Thiết kế phiên ghi hình

- **Bố trí**: phòng học thật 5×6 = 30 ghế (lối đi giữa sau cột 3), bàn đơn; 12–30 người/phiên.
- **Camera**: C1 đầu phòng, cao 2,6 m, 4 MP, HFOV 90° (thiết kế bằng công cụ DORI để ≥ 80% ghế đạt
  mức nhận dạng); C2 cuối phòng; tùy chọn webcam bàn cho kịch bản CBT. 25 fps, H.264, đồng bộ giờ NTP.
- **Điều kiện**: ánh sáng ban ngày, đèn huỳnh quang, chiều tối thiếu sáng; có/không người đi lại.
- **Kịch bản**: mỗi phiên 30 phút = 3 khối × 10 phút. Mỗi người nhận một **thẻ lịch** riêng (sinh ngẫu
  nhiên có hạt giống, lưu lại) ghi thời điểm và hành vi cần diễn; người gán nhãn không biết thẻ lịch.
- **Hành vi gây nhầm (confusers)** — bắt buộc để đo FAPH thật: uống nước, vươn vai, gãi tai, chỉnh
  kính, nhìn đồng hồ treo tường, cúi nhặt bút, giơ tay hỏi giám thị, giám thị đi lại và đứng cạnh ghế,
  đọc đề sát mặt, che miệng ho.

### 3.1 Ma trận kịch bản (mỗi người, mỗi phiên)

| Hành vi | Số lần | Thời lượng | Biến thể bắt buộc |
|---|---|---|---|
| V04 dùng điện thoại | 2 | 5–20 s | trên bàn / dưới gầm bàn / giơ lên chụp (V12) |
| V07 tài liệu, phao | 2 | 5–30 s | giấy nhỏ trong lòng bàn tay / sách mở |
| V08 nhìn bài bên cạnh | 3 | 2–8 s | trái / phải / chéo trên |
| V09 trao đổi | 1 (theo cặp) | 3–10 s | quay mặt vào nhau / thì thầm che miệng |
| V10 chuyền vật | 1 (theo cặp) | 1–4 s | giấy / bút / điện thoại |
| V02 rời chỗ | 1 | 15–60 s | có xin phép (giám thị bấm "cho ra ngoài") / không xin phép |
| V03 người thừa | 0–1 | 5–20 s | người khác ngồi sát / ngồi thay |
| V06 tay áp tai | 1 | 5–15 s | — |
| V16 phá camera | 1/phiên (điều phối viên) | 5–20 s | che bằng tay / xoay camera / tắt đèn |
| Hành vi gây nhầm | ≥ 6 | 2–20 s | danh sách ở trên |

## 4. Cỡ mẫu (tính theo độ rộng khoảng tin cậy, không đoán)

- Recall ≈ 0,90 với nửa độ rộng CI 95% ±0,05 cần **n ≈ 139** sự kiện dương/hành vi
  (n = z²·p(1−p)/h²); ±0,07 cần 71. Với 20 người × 10 phiên × 2–3 lần ⇒ 400–600 sự kiện cho các hành vi
  thường gặp — đủ cho ±0,05.
- FAPH ≈ 0,5/giờ với nửa độ rộng ±0,25 cần **≈ 31 giờ-phòng** quan sát (xấp xỉ Poisson: T = z²·λ/h²);
  ±0,15 cần 86 giờ. Giai đoạn A (thí điểm) đặt mục tiêu ≥ 10 giờ, giai đoạn B ≥ 31 giờ.
- Bootstrap theo **phiên** (cụm), không theo sự kiện, vì sự kiện trong cùng phiên tương quan.

## 5. Chia tập (chống rò rỉ)

- Chia theo **người tham gia** và **phiên**: không người nào của tập kiểm tra xuất hiện trong tập
  huấn luyện/hiệu chỉnh. 60% huấn luyện, 20% hiệu chỉnh ngưỡng (calibration), 20% kiểm tra khóa kín —
  tập kiểm tra chỉ mở một lần cho báo cáo cuối.
- Lát cắt công bằng tự khai báo/ghi nhận: giới, nhóm tuổi, đeo kính, che đầu (mũ/khăn), tông da theo
  thang Monk (10 bậc, hai người gán độc lập), điều kiện ánh sáng, khoảng cách tới camera (DORI).

## 6. Kiểm soát chất lượng gán nhãn

- Hướng dẫn: `docs/data/labeling-guide.md`; công cụ: Label Studio (`docs/data/label-studio-config.xml`)
  hoặc CSV; chuyển về định dạng `argus.gt.v1` bằng `argus-ml labels import`.
- ≥ 20% video được **gán nhãn kép** độc lập; đo κ Cohen theo từng hành vi trên lưới 1 giây
  (`argus-ml labels agreement`); mục tiêu κ ≥ 0,7 — dưới ngưỡng thì sửa hướng dẫn và gán lại.
- Bất đồng được trọng tài (người thứ ba) phân xử; lưu cả nhãn gốc để tính độ khó.
- Thẻ lịch kịch bản dùng để **kiểm tra chéo** nhãn (bỏ sót, lệch thời gian), không thay cho nhãn.

## 7. Lưu trữ và phiên bản dữ liệu

```
ml/data/raw/<phiên>/        video gốc (không commit, mã hóa khi lưu ngoài máy trạm)
ml/data/labels/<phiên>.json nhãn argus.gt.v1 (không chứa tên thật)
ml/data/manifest.json       SHA-256 từng tệp + phiên bản nhãn ⇒ mọi báo cáo trỏ về đúng phiên bản dữ liệu
```

Datasheet của bộ dữ liệu: `docs/data/datasheet-argus-exam-v1.md`.
