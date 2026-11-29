# Hướng dẫn gán nhãn ARGUS-EXAM v1

Nhãn là **khoảng thời gian** [bắt đầu, kết thúc] (giây, theo đồng hồ video) gắn với **một hành vi** và
**một chỗ ngồi** (hoặc "toàn phòng"). Gán theo những gì **nhìn thấy được** trong video, không suy đoán
ý định. Khi nghi ngờ, đánh dấu `difficulty: hard` thay vì bỏ qua.

## Quy tắc chung

1. **Bắt đầu** = khung hình đầu tiên hành vi đã rõ (vd điện thoại xuất hiện trong tay, đầu đã quay hẳn).
   **Kết thúc** = khung hình cuối cùng hành vi còn rõ. Không cộng thêm thời gian "dự phòng".
2. Hai lần cùng hành vi cách nhau **< 2 giây** gộp thành một nhãn; ≥ 2 giây là hai nhãn.
3. Nhãn **tối thiểu 0,5 giây**; ngắn hơn bỏ qua (trừ V10 chuyền vật: tối thiểu 0,3 s).
4. Mỗi nhãn ghi `seat` (vd `B4`) nếu gắn với một thí sinh; hành vi cấp phòng (V16) để trống.
5. Đoạn **không đánh giá được** (camera bị che do người đứng sát, mất hình) gán `IGNORE` — cảnh báo
   trong đoạn này không tính đúng/sai.
6. Không gán nhãn hành vi gây nhầm (uống nước, vươn vai…). Chúng là "âm tính" có chủ đích.

## Định nghĩa từng hành vi

| Mã | Gán khi thấy | KHÔNG gán khi | Ghi chú biên |
|---|---|---|---|
| V01 Sai danh tính | Người ngồi ghế không phải thí sinh được xếp (đối chiếu ảnh đăng ký) | Thí sinh đổi kiểu tóc, đeo kính | Thường cả phiên; bắt đầu từ lúc người lạ ngồi xuống |
| V02 Rời chỗ không phép | Ghế trống sau khi thí sinh đã ngồi ≥ 10 s, không có lệnh "cho ra ngoài" | Chưa từng vào chỗ (vắng thi); ra ngoài có phép | Bắt đầu khi người rời khỏi vùng ghế |
| V03 Người thừa | Người thứ hai ngồi/cúi trong vùng ghế (≤ 0,8 m) | Giám thị đứng cạnh kiểm tra | Phân biệt bằng tư thế: ngồi/cúi sát vs đứng |
| V04 Điện thoại | Điện thoại/máy tính bảng nhìn thấy trong tay hoặc trên bàn | Vật giống điện thoại nhưng là thước, hộp bút | Dưới gầm bàn: gán nếu thấy màn hình/thân máy |
| V05 Thiết bị đeo | Đồng hồ thông minh được nhìn/thao tác, kính thông minh | Đồng hồ thường chỉ đeo, không nhìn | — |
| V06 Tai nghe | Tay áp tai/chạm tai liên tục ≥ 3 s, hoặc thấy tai nghe | Gãi tai < 3 s | Bổ trợ bởi cảm biến RF (V18) |
| V07 Tài liệu, phao | Giấy/sách không phải đề thi được đọc hoặc mở ra | Đề thi, giấy nháp phát kèm | Giấy cuộn trong tay cũng tính |
| V08 Nhìn bài bên cạnh | Đầu quay về phía bàn/bài của người bên cạnh ≥ 1 s, mắt hướng xuống bàn họ | Nhìn đồng hồ, nhìn giám thị, nhìn lên trần | Đầu quay < 20° không tính |
| V09 Trao đổi | Hai người quay vào nhau và nói/thì thầm, hoặc ra hiệu bằng miệng | Hỏi giám thị | Gán cho **cả hai** ghế |
| V10 Chuyền vật | Vật đi từ tay người này sang tay/bàn người kia | Giám thị phát/thu bài | Gán cho cả người đưa và người nhận |
| V12 Chụp đề | Điện thoại giơ lên, hướng về đề thi | Chỉ cầm điện thoại | Luôn kèm một nhãn V04 |
| V16 Phá camera | Ống kính bị che, camera bị xoay/đẩy, tắt đèn có chủ ý | Người đi ngang che thoáng qua < 2 s | `seat` để trống |

## Thuộc tính người (lát cắt công bằng)

Gán **một lần cho mỗi người** trong `subjects[].attributes`: `glasses` (true/false), `head_covering`
(true/false), `skin_tone_monk` (1–10, hai người gán độc lập, lấy trung vị), `distance_level`
(IDENTIFY/RECOGNIZE/OBSERVE theo công cụ DORI). Giới và nhóm tuổi chỉ lấy từ tự khai báo.

## Định dạng `argus.gt.v1`

```json
{
  "schema": "argus.gt.v1",
  "video": "phien-03-c1.mp4",
  "fps": 25,
  "duration_s": 1800,
  "subjects": [{"id": "S014", "seat": "B4", "attributes": {"glasses": true, "skin_tone_monk": 5}}],
  "events": [
    {"behavior": "V04_PHONE_USE", "seat": "B4", "t_start": 412.6, "t_end": 421.0, "difficulty": "normal", "annotator": "A2"}
  ],
  "ignore": [{"t_start": 900.0, "t_end": 905.5, "reason": "giám thị đứng che camera"}]
}
```

## Quy trình

1. Mở video trong Label Studio với cấu hình `label-studio-config.xml` (nhãn dòng thời gian).
2. Gán nhãn từng hành vi; nhập số ghế vào trường văn bản đi kèm nhãn.
3. Xuất JSON → `argus-ml labels import --format label-studio <tệp> --out ml/data/labels/`.
4. Video được gán kép: chạy `argus-ml labels agreement a.json b.json` — κ < 0,7 thì họp thống nhất.
