# Datasheet — bộ dữ liệu ARGUS-EXAM v1 (theo Gebru et al., "Datasheets for Datasets")

> Trạng thái: **kế hoạch** — các câu trả lời mô tả bộ dữ liệu sẽ được tạo theo `protocol.md`.
> Cập nhật tệp này khi dữ liệu thật được thu thập (số liệu, phân bố lát cắt, phiên bản nhãn).

## Động cơ
- **Vì sao tạo?** Không có bộ dữ liệu công khai nào về hành vi gian lận trong phòng thi Việt Nam với góc
  camera phòng thật, có đồng ý và có nhãn theo thời gian — cần để đo và hiệu chỉnh ARGUS một cách khoa học.
- **Ai tạo/tài trợ?** Nhóm dự án ARGUS cùng đơn vị đào tạo chủ quản (điền khi có văn bản cho phép).

## Thành phần
- Video phòng học 25 fps từ 2–3 camera/phiên; mỗi phiên 30 phút; mục tiêu giai đoạn A ≥ 10 giờ, giai đoạn B ≥ 31 giờ.
- Nhãn `argus.gt.v1`: khoảng thời gian × hành vi × ghế; vùng bỏ qua; thuộc tính người cho lát cắt công bằng.
- **Có dữ liệu nhạy cảm**: khuôn mặt (sinh trắc học). Không có tên thật trong nhãn (mã giả S001…).
- Mọi "gian lận" là diễn theo kịch bản; không có bài thi/điểm số thật.

## Quy trình thu thập
- Tình nguyện viên ≥ 18 tuổi, ký đồng ý riêng từng mục đích, có quyền rút; thẻ lịch kịch bản ngẫu nhiên có
  hạt giống; hành vi gây nhầm bắt buộc. Chi tiết: `protocol.md` mục 2–3.

## Tiền xử lý và gán nhãn
- Không chỉnh sửa video gốc; nhãn theo `labeling-guide.md`; ≥ 20% gán kép, κ ≥ 0,7; trọng tài phân xử.

## Mục đích sử dụng
- Đánh giá và hiệu chỉnh ARGUS; huấn luyện detector vật thể chuyên biệt.
- **Không** dùng để: nhận diện danh tính ngoài phạm vi đánh giá V01, suy luận cảm xúc, chia sẻ cho bên thứ ba.

## Phân phối
- Không công bố công khai (dữ liệu sinh trắc). Có thể chia sẻ đặc trưng đã ẩn danh/hình bóng (pose) cho nghiên cứu
  khi có thỏa thuận và đồng ý bổ sung.

## Bảo trì
- Phiên bản hóa bằng `ml/data/manifest.json` (SHA-256 tệp + phiên bản nhãn); xóa dữ liệu người rút đồng ý trong
  30 ngày; hết hạn 24 tháng thì xóa video gốc, giữ nhãn và đặc trưng không định danh.
