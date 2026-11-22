# System card — Pipeline phát hiện hành vi bất thường ARGUS

## Hệ thống làm gì
Hỗ trợ giám thị phát hiện **dấu hiệu** gian lận trong phòng thi, xếp hàng ưu tiên và lưu bằng chứng có thể
kiểm chứng. **Không** tự kết luận vi phạm hay xử lý thí sinh: mọi cảnh báo phải được người xem xét;
vụ việc nghiêm trọng cần hai người độc lập xác nhận; quyết định do hội đồng; thí sinh có quyền khiếu nại.

## Chuỗi quyết định (giải thích được ở từng bước)
1. **Tín hiệu hình học theo ghế** mỗi khung (vd "đầu lệch 38° so với tư thế thường của chính thí sinh, về phía
   ghế B4 đang có người"; "điện thoại trong tay, độ tin cậy 0,71").
2. **Máy trạng thái theo giây** có trễ (θ_on/θ_off, t_on/t_off) — lọc dao động ngắn; giai đoạn phát/thu bài
   tắt các hành vi dễ nhầm (chuyền giấy, đứng dậy).
3. **Hợp nhất log-odds** có bán rã theo thời gian → P_c(t) theo thí sinh; hệ số riêng cho thí sinh có nhu cầu đặc biệt.
4. **Core** gộp sự kiện thành vụ việc; hành vi "mềm" (V06, V08, V09, V11, V14, V18) chỉ mở vụ việc khi
   P_c ≥ ngưỡng cảnh báo; chống bão cảnh báo (tối đa N vụ/thí sinh/5 phút).
5. **Người xem xét** thấy video bằng chứng (SHA-256 do Core tự tính lại), lý do bằng lời và lịch sử xử lý.

## Trạng thái đánh giá (trung thực)
| Nhóm hành vi | Đã đo | Kết quả | Ghi chú |
|---|---|---|---|
| V16 phá camera (che, tắt đèn, xoay, mất nét, đóng băng) | Bộ tổng hợp ARGUS-SYNTH | `docs/evaluation/report.md` mục 1 | Kiểm chứng tính đúng, ít video |
| V02 rời chỗ | Bộ tổng hợp | như trên | Có kịch bản rời ngắn dưới ân hạn (phải không cảnh báo) |
| V01 sai danh tính | Thành phần khuôn mặt trên LFW | mục 2 | Chưa đo trên ảnh camera phòng thi |
| V04, V07 (vật thể) | Thành phần detector trên coco128 | mục 3 | Chưa đo đầu–cuối |
| V03, V06, V08, V09, V10 | **Chưa đo** | — | Cần dữ liệu quay thật có nhãn (`docs/data/protocol.md`) |

Tham số hiện tại là **giá trị khởi điểm do chuyên gia đặt**; công cụ hiệu chỉnh từ dữ liệu đã sẵn
(`ml/src/argus_ml/calibration.py`: isotonic/Platt, LLR bằng hồi quy logistic, chọn ngưỡng theo ngân sách FAPH).

## Rủi ro đã biết và biện pháp
| Rủi ro | Biện pháp |
|---|---|
| Báo oan làm thí sinh căng thẳng/bị nghi oan | Không thông báo cho thí sinh từ máy; con người quyết định; giải thích + bằng chứng; khiếu nại |
| Chênh lệch theo nhóm người | Đo theo lát cắt (giao thức Q5); đường cơ sở tư thế cá nhân thay cho ngưỡng tuyệt đối |
| Người khuyết tật/vận động không tự chủ | Hệ số điều chỉnh theo thí sinh (accommodation) giảm trọng số hành vi liên quan |
| Giám sát quá mức | Không nhận diện cảm xúc; video không rời điểm thi; chỉ clip sự kiện được tải lên; thời hạn lưu |
| Kẻ gian phá camera | V16 cấp phòng (che, tắt đèn, xoay, mất nét, đóng băng hình) |

## Khung pháp lý tham chiếu
Luật BVDLCN 91/2025/QH15 & NĐ 356/2025/NĐ-CP (dữ liệu sinh trắc là nhạy cảm — đồng ý riêng, DPIA);
EU AI Act: hệ thống giám sát thi thuộc nhóm **rủi ro cao** (Phụ lục III) — yêu cầu quản trị dữ liệu, ghi nhật
ký, minh bạch, giám sát của con người, độ chính xác/vững chắc được công bố; nhận diện cảm xúc trong giáo dục bị cấm.
