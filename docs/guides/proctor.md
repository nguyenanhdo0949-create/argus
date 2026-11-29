# Hướng dẫn giám thị

Dành cho giám thị (`PROCTOR`) và trưởng điểm thi (`CHIEF_PROCTOR`). Bạn chỉ thấy **phòng được phân công**, trong
**khung giờ trực** (từ 30 phút trước giờ thi đến 15 phút sau giờ kết thúc).

!!! tip "ARGUS giúp bạn nhìn, không thay bạn quyết định"
    Cảnh báo là **gợi ý có bằng chứng**, không phải kết luận. Luôn quan sát trực tiếp trước khi xác nhận. Bỏ qua cảnh
    báo sai không có hại gì — hệ thống dùng chính phản hồi đó để giảm báo nhầm về sau.

## Trước giờ thi

1. Đăng nhập Console trên máy tính phòng giám thị hoặc mở **Chế độ giám thị** trên điện thoại (thêm vào màn hình chính
   để dùng như ứng dụng). Lần đầu: đổi mật khẩu tạm.
2. Kiểm tra trên **Trung tâm chỉ huy**: camera phòng mình *lên hình*, Edge *ACTIVE*. Camera mất tín hiệu, bị che hoặc
   lệch góc sẽ hiện cảnh báo **V16 — phá hoại/giả mạo camera**; báo kỹ thuật viên ngay.
3. Mở **kiosk điểm danh** ở cửa phòng (máy tính bảng/laptop có camera, đăng nhập bằng tài khoản giám thị rồi chọn ca).

## Điểm danh

**Kiosk** (thí sinh tự làm, giám thị đứng cạnh):

1. Thí sinh nhập **số báo danh**.
2. Nhìn thẳng vào camera, rồi quay mặt sang **phải**, sang **trái** theo hướng dẫn (chống dùng ảnh in/màn hình).
3. Kết quả: **Điểm danh thành công** kèm số ghế; hoặc **Cần giám thị xác nhận** — so mặt người với ảnh hồ sơ và giấy
   tờ, rồi xác nhận/từ chối trên Console.

**Điểm danh thủ công** (thí sinh không đồng ý sinh trắc, kiosk hỏng): trang ca thi → *Điểm danh thủ công* — **bắt
buộc ghi lý do**, thao tác luôn được ghi kiểm toán.

Trong giờ thi, Edge định kỳ so khớp lại khuôn mặt ở ghế (mặc định 10 phút/lần); chỉ báo **V01 — sai danh tính** sau
nhiều lần không khớp liên tiếp có biên an toàn.

## Khi có cảnh báo

Điện thoại rung/kêu (bấm **Bật âm báo** một lần sau khi mở trang). Mỗi thẻ cảnh báo cho biết: phòng, ghế, hành vi,
mức độ, thời điểm, clip ngắn.

| Nút | Khi nào | Ghi chú |
|---|---|---|
| **Đã nhận — đến kiểm tra ghế** | ngay khi thấy cảnh báo | dừng đếm giờ chuyển cấp; người khác biết bạn đang xử lý |
| **Chụp ảnh hiện trường** | khi có vật chứng (điện thoại, tài liệu…) | ảnh lưu kèm mã băm SHA-256, gắn vào vụ việc |
| **Xác nhận vi phạm** | đã tận mắt thấy | **bắt buộc** mô tả ngắn điều bạn thấy; đánh dấu *giám thị chứng kiến* |
| **Bỏ qua cảnh báo** | báo nhầm, hành vi được phép | **bắt buộc** lý do: hệ thống nhận nhầm, hành vi được phép, trùng vụ việc khác… |

Vụ **nghiêm trọng** (ví dụ điện thoại, thi hộ, chụp đề) cần **người thứ hai đồng ký**: sau khi bạn xác nhận, vụ việc
chờ trưởng điểm thi đồng ký — màn hình báo "đã ghi xác nhận; chờ người thứ hai đồng ký". Cảnh báo không ai nhận trong
60 giây (mặc định) tự **chuyển cấp** lên trưởng điểm thi.

Xử lý tại phòng theo đúng quy chế thi (lập biên bản, thu vật chứng…). ARGUS không thay biên bản giấy; trang vụ việc
xuất được **biên bản PDF** kèm mã băm bằng chứng để đính kèm.

## Xem trực tiếp

**Trung tâm chỉ huy → chọn phòng**: video WebRTC độ trễ dưới 1 giây, chỉ phòng của bạn, chỉ trong khung giờ trực.
Không quay màn hình, không chụp lại video bằng thiết bị khác — dữ liệu hình ảnh thí sinh là dữ liệu cá nhân được bảo
vệ, mọi lần xem đều được ghi nhật ký.

## Hàng đợi xử lý (trưởng điểm thi)

**Hàng đợi xử lý** xếp mọi vụ việc mở theo **điểm ưu tiên** (mức độ × xác suất × thời gian chờ). Trưởng điểm thi
theo dõi vụ việc chuyển cấp, đồng ký vụ nghiêm trọng, điều giám thị hành lang tới phòng cần hỗ trợ.

**Xem lại nhiều góc quay.** Khi Edge bật ghi liên tục, vụ việc kèm clip của **mọi camera trong phòng** cho cùng
khoảnh khắc. Trang vụ việc mặc định **Đồng bộ N góc quay**: các clip đặt cạnh nhau trên một trục thời gian theo giờ
thực — một nút phát, thanh thời gian (phím mũi tên, Home/End), lùi/tới 1 giây, tốc độ 0,5×/1×/2×. Góc nào ngoài
khoảng ghi được làm mờ và ghi rõ; chọn **Từng bằng chứng** để xem riêng clip, ảnh và kiểm tra lại mã băm.

## Kết thúc ca

1. Thu bài theo quy chế; trưởng điểm thi chuyển ca sang **Kết thúc** — Edge gửi nốt sự kiện và bằng chứng còn trong
   hàng đợi (kể cả phần tích lại khi mất mạng).
2. Trưởng điểm thi bấm **Niêm phong bằng chứng**: từ đây mọi bằng chứng của ca có gốc Merkle được ký số; ai sửa một
   byte cũng bị phát hiện.
3. Vụ việc đã xác nhận chuyển hội đồng xét ([Hướng dẫn quản trị](admin.md#8-xet-vu-viec-va-khieu-nai-hoi-ong)).

## Câu hỏi thường gặp

**Mất mạng giữa giờ thi thì sao?** Edge vẫn giám sát và lưu mọi sự kiện, bằng chứng tại chỗ; gửi bù đầy đủ khi có
mạng (đã thử: mất mạng 30 giây và tắt hẳn máy chủ — không mất, không trùng sự kiện nào).

**Thí sinh cúi nhặt bút có bị cảnh báo không?** Không: vắng mặt chỉ tính sau 8 giây liên tục; các hành vi "mềm" (nhìn
bài bên cạnh, thì thầm) chỉ mở vụ việc khi xác suất hợp nhất từ nhiều tín hiệu đủ cao.

**Tôi có xem được phòng khác không?** Không — quyền xem gắn với phân công và khung giờ trực (ABAC), kể cả khi biết
đường dẫn.
