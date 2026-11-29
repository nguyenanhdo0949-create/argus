# Xây ARGUS: giám sát thi có kiểm chứng bằng AI tại chỗ

*Bài viết kỹ thuật về thiết kế, những quyết định khó và các con số đã đo của ARGUS 2.0 — nền tảng liêm chính thi cử
chạy trên máy chủ của trường.*

## Bài toán thật không phải là "phát hiện gian lận"

Phiên bản đầu của dự án là một ứng dụng quen thuộc: camera, một mô hình nhận dạng, một danh sách "vi phạm" kèm ảnh.
Nó chạy được trong buổi demo và gục ngay khi nghĩ tới một kỳ thi thật. Ai được xem video? Cảnh báo sai thì sao — thí
sinh bị nghi oan có quyền gì? Bằng chứng trình hội đồng có chứng minh được là chưa bị sửa không? Mất mạng giữa giờ thi
thì mất gì? Hai giám thị cho ba mươi thí sinh có thời gian xử lý bao nhiêu cảnh báo một giờ?

ARGUS 2.0 bắt đầu từ các câu hỏi đó và chốt bốn nguyên tắc trước khi viết dòng mã nào:

1. **Xử lý tại chỗ.** Hình ảnh được phân tích trên máy Edge đặt cạnh camera. Về máy chủ chỉ có sự kiện (vài trăm
   byte) và clip bằng chứng đã băm. Video không rời khỏi trường.
2. **Con người quyết định.** Máy cảnh báo và giải thích; giám thị xác nhận hoặc bỏ qua; hội đồng ra quyết định; thí
   sinh khiếu nại. Không có đường tắt nào để AI tự "kết luận".
3. **Bằng chứng kiểm chứng được.** Mọi tệp được băm từ lúc sinh ra, mọi thao tác nhạy cảm được ghi vào chuỗi không
   sửa được, mỗi ca thi được niêm phong bằng chữ ký số.
4. **Đo trước khi nói.** Con số nào xuất hiện trong tài liệu đều có lệnh tái lập; điều chưa đo thì ghi là chưa đo.

## Kiến trúc: hai nửa với hai nhịp khác nhau

**Edge Agent** chạy ở điểm thi, nhịp vài chục mili giây: đọc luồng RTSP, suy luận YOLO11 (tư thế + vật thể), theo vết
người bằng ByteTrack hai tầng, gán mỗi vết vào một ghế bằng ghép Hungary trên sơ đồ ghế đã hiệu chuẩn, tính tín hiệu
giải thích được (hướng đầu so với tư thế thường của chính thí sinh đó, vật thể trong tay, ghế trống…), rồi đưa qua máy
trạng thái và bộ hợp nhất bằng chứng. Sự kiện và clip được ghi vào hàng đợi SQLite trước khi gửi — mất mạng là trạng
thái bình thường, không phải lỗi.

**Core** chạy trên máy chủ của trường, nhịp của con người: FastAPI + PostgreSQL với Row-Level Security trên 44 bảng,
NATS cho thời gian thực, kho đối tượng S3 cho bằng chứng, worker nền cho chuyển cấp, lưu giữ và ký gốc kiểm toán. Console
Next.js cho trung tâm chỉ huy, hàng đợi xử lý, lập kế hoạch thi, quản trị; điện thoại giám thị là một PWA.

Ranh giới giữa hai nửa là một hợp đồng dữ liệu có phiên bản (`argus.detection_event.v1`) và một kênh mTLS. Edge không
bao giờ được tin chỉ vì nó nói nó là Edge.

## Từ khung hình tới vụ việc

### Ngưỡng tính bằng giây, không bằng khung hình

Lỗi kinh điển của phiên bản đầu là đếm khung hình: "nhìn ngang 15 khung liên tiếp thì cảnh báo" có nghĩa khác hẳn nhau
ở 30 khung/giây và 5 khung/giây. ARGUS đặt mọi ngưỡng theo giây, với **hysteresis**: tín hiệu đã làm mượt phải vượt
ngưỡng bật trong `t_on` giây mới bắt đầu một giai đoạn, và xuống dưới ngưỡng tắt (thấp hơn) trong `t_off` giây mới kết
thúc. Vắng mặt chỉ tính sau 8 giây liên tục — cúi nhặt bút không phải vi phạm. Hồ sơ chính sách được **chốt vào ca thi
lúc bắt đầu**, nên khi có khiếu nại luôn tái lập được đúng cấu hình đã chạy.

### Hợp nhất bằng chứng log-odds có bán rã

Một cái liếc không nói lên gì; mười cái liếc về cùng một hướng trong năm phút thì có. Bộ hợp nhất cộng dồn bằng chứng
trong không gian log-odds:

```text
logit P_c(t) = logit(π) + Σ_i  w_b · a_c,b · LLR_b · g(conf_i) · 2^(−(t − t_i)/h_b)
```

trong đó π là tỷ lệ nền, `LLR_b` là tỷ số hợp lý log của hành vi b, `w_b` trọng số chính sách, `a_c,b` hệ số điều chỉnh
cho thí sinh có nhu cầu đặc biệt (ví dụ người hay cử động do bệnh lý), `g(conf)` độ tin cậy của giai đoạn, và mỗi bằng
chứng phai dần theo chu kỳ bán rã riêng của hành vi. Giai đoạn kéo dài được cộng thêm có giới hạn; tổng bị chặn để một
nguồn nhiễu không đẩy xác suất lên vô hạn.

Hành vi tín hiệu yếu (nhìn bài, thì thầm, tai nghe, phát sóng) được đánh dấu "mềm": sự kiện vẫn được lưu để cộng dồn,
nhưng **chỉ mở vụ việc khi P_c(t) vượt ngưỡng** (mặc định 0,5). Hành vi rõ ràng (điện thoại trong tay, phá camera) mở
ngay. Mỗi đóng góp được giữ lại kèm đặc trưng gốc để Console trình bày "vì sao hệ thống cảnh báo" bằng ngôn ngữ nghiệp
vụ: *phát hiện vật thể điện thoại; vật nằm trong tay; độ tin cậy 88%; kéo dài 4,6 giây; cúi đầu 32°*.

### Từ sự kiện tới quyết định

Core nhận sự kiện **idempotent** theo `(event_id, ts_start)`: gửi lại bao nhiêu lần cũng không tạo trùng — điều kiện
để Edge được phép gửi bù mạnh tay. Sự kiện cùng thí sinh, cùng nhóm hành vi gần nhau được gom thành một vụ việc; có
chống "bão cảnh báo" theo cửa sổ 5 phút. Vụ việc không ai tiếp nhận sau 60 giây tự chuyển cấp trưởng điểm thi.

Vòng đời vụ việc là một máy trạng thái được kiểm **hai lớp**: ở API và bằng trigger trong PostgreSQL. Không thể nhảy
từ "mới" sang "đã quyết định" kể cả khi ghi thẳng vào cơ sở dữ liệu. Xác nhận phải mô tả điều đã thấy; bỏ qua phải có
lý do; vụ nghiêm trọng cần người thứ hai đồng ký (nguyên tắc bốn mắt); quyết định của hội đồng phải nêu căn cứ; khiếu
nại có trạng thái riêng.

## Chuỗi lưu giữ bằng chứng

Một clip bằng chứng đi qua ba lần băm. Edge băm SHA-256 khi ghi xong tệp; tệp được tải thẳng lên kho qua URL ký sẵn
(Core không phải chuyển tiếp hàng trăm megabyte); Core **tự đọc lại và băm** bản trên kho, chỉ đánh dấu "đã xác minh"
khi khớp. Sau đó Edge mới xóa bản cục bộ — trước bản 2.0, bản cục bộ không bao giờ bị xóa và đĩa đầy dần qua các ca.

Khi ca thi kết thúc, Core tính **gốc Merkle** theo RFC 9162 trên mọi bằng chứng của ca (lá = SHA-256(0x00 ‖ dữ liệu),
nút = SHA-256(0x01 ‖ trái ‖ phải) — tách miền lá/nút để chống tấn công tiền ảnh thứ hai) và ký gốc bằng Ed25519. Gói
bằng chứng xuất ra kèm manifest và chữ ký, kiểm chứng được bằng công cụ bất kỳ, không cần ARGUS. Trang giới thiệu của dự
án cho người đọc tự sửa một chữ trong biên bản mẫu và thấy niêm phong vỡ — trình duyệt tính lại đúng thuật toán của máy
chủ (đã đối chiếu: cùng dữ liệu cho cùng gốc).

Nhật ký kiểm toán là chuỗi băm theo từng tổ chức; PostgreSQL chặn `UPDATE`/`DELETE` trên bảng nhật ký bằng trigger; mỗi
ngày một gốc Merkle được ký. Diễn tập sao lưu/khôi phục tự động kiểm lại **toàn bộ** chuỗi kiểm toán và mọi niêm phong
trên bản khôi phục: dump 51 MB trong 5,8 giây, khôi phục 10,3 giây, tất cả hợp lệ.

## Lập kế hoạch thi bằng CP-SAT

Xếp chỗ là bài toán tô màu đồ thị có ràng buộc: hai thí sinh cùng lớp không ngồi kề theo tám hướng, hai ghế kề khác mã
đề, các cặp cần tách cách xa ≥ 2,5 m, chia đều mã đề, ưu tiên ghế hỗ trợ. Mỗi phòng là một mô hình CP-SAT độc lập nên
giải song song được. Đo với 1.000 thí sinh tổng hợp: chia 43 phòng trong 0,04 giây, xếp chỗ toàn bộ trong **1,9 giây**
với 4 tiến trình, 43/43 lời giải tối ưu, 0 vi phạm theo một bộ kiểm độc lập với bộ giải.

Phân công giám thị khó hơn vì ràng buộc nối mọi buổi với nhau: đủ người mỗi phòng-buổi, không coi môn mình dạy, không
coi lớp chủ nhiệm hay người thân, giới hạn buổi/ngày, thời gian đổi tòa nhà, hạn chế lặp cặp, cân bằng tải. Bản đầu
viết ràng buộc "không ở hai nơi cùng lúc" cho từng cặp phòng × từng người, nên 3.000 thí sinh thành ~19 triệu mệnh đề và
CP-SAT không ra lời giải sau 145 giây. Lịch ca là đồ thị khoảng — hai ca chồng lấn luôn cùng chứa thời điểm bắt đầu của
ca muộn hơn — nên một ràng buộc AtMostOne cho mỗi thời điểm là đủ. Thêm một bước tham lam có cân bằng cục bộ: khi lời
giải đó qua bộ kiểm độc lập và đạt cận dưới số học của độ chênh tải thì đã tối ưu, khỏi gọi CP-SAT. Kết quả: 3.000 thí
sinh (756 phòng-buổi, 407 giám thị) tối ưu trong **0,3 giây**, 10.000 thí sinh trong 3,7 giây; kịch bản chỉ dư 10% giám
thị thì CP-SAT 8 luồng mất ~30 giây. Khi vô nghiệm, hệ thống nói ràng buộc nào vướng thay vì trả về một lời giải sai.

## Hậu kiểm thông đồng

Sau thi, bài làm trắc nghiệm được phân tích bằng biến thể đối xứng của chỉ số ω (Wollack, 1997): số câu chọn trùng
phương án được so với kỳ vọng nếu hai người làm độc lập, với xác suất chọn từng phương án ước lượng **có điều kiện theo
năng lực của chính thí sinh** bằng đường cong phương án làm trơn kernel (kiểu TestGraf), loại chính người đó ra khỏi ước
lượng. p-value được hiệu chỉnh Benjamini–Hochberg để kiểm soát tỷ lệ phát hiện sai. Mô phỏng cho thấy kiểm định đồng
thời mọi cặp đòi z rất cao, nên kiểm định được giới hạn vào các cặp ngồi gần nhau — có giả thuyết không gian, số phép
kiểm giảm hàng chục lần. Kết quả luôn là **danh sách để con người xem xét**, không phải kết luận.

## Bảo mật: giả định máy chủ bị nhòm ngó

- **mTLS cho Edge** bằng một CA nhúng trong Core: Edge sinh khóa riêng tại chỗ, gửi CSR khi kích hoạt bằng mã dùng một
  lần; Core ký chứng chỉ, ghim dấu vân tay vào bản ghi Edge, gia hạn tự động, thu hồi tức thì. Caddy xác minh chứng chỉ
  ở tầng TLS và chuyển dấu vân tay cho Core — chỉ tin header đó từ đúng IP cố định của Caddy; cổng công khai trả 404 cho
  mọi API của Edge nên không thể giả header vân tay.
- **Dữ liệu nhạy cảm** (họ tên, số định danh, mẫu khuôn mặt, địa chỉ camera) mã hóa từng trường bằng AES-256-GCM theo
  mô hình phong bì; tìm kiếm qua chỉ mục mù; xóa theo yêu cầu bằng cách hủy khóa.
- **Phân quyền** RBAC kết hợp ABAC theo khung giờ: giám thị chỉ thấy phòng được phân công, từ 30 phút trước tới 15 phút
  sau ca. Ứng dụng kết nối CSDL bằng vai trò bị RLS ràng buộc; vai trò sở hữu bảng chỉ dùng cho migration và tác vụ hệ
  thống.
- **Phiên hạn chế**: mật khẩu tạm hoặc chưa cài MFA bắt buộc thì phiên chỉ làm được đúng việc đó. CSP có nonce theo từng
  yêu cầu. Core từ chối khởi động ở chế độ production nếu thiếu khóa hay dùng mật khẩu mặc định của môi trường dev.
- **Kiểm chứng**: mô hình mối đe dọa STRIDE, đối chiếu OWASP ASVS L2, kiểm thử xâm nhập (25 phát hiện, các mục nghiêm
  trọng và cao đã xử lý), SBOM, quét lỗ hổng, ký image.

## Hiệu năng: nút thắt không nằm ở chỗ tưởng

Hai phát hiện đáng kể nhất đến từ việc đo chứ không từ suy đoán:

1. **FP16 miễn phí, INT8 thì không.** Mô hình FP16 trên GPU cho mAP và độ khớp tư thế gần như y hệt FP32, nhanh hơn
   3–10% và nửa bộ nhớ — nên là mặc định khi có GPU. INT8 nhanh hơn 28–37% trên CPU nhưng mất 1–3 điểm mAP, chỉ bật khi
   chọn rõ. Phần giải mã của đầu YOLO luôn giữ FP32: lượng tử chung một thang cho tọa độ 0–640 và xác suất 0–1 phá điểm
   tin cậy.
2. **GPU mới bận 55% khi hệ thống đã bão hòa.** Với sáu camera, một tiến trình Edge dừng ở ~55 khung/giây vì phần Python
   (GIL), không vì GPU. Bộ lập lịch khung hình "đổ nước" chia ngân sách thời gian suy luận cho các camera theo nhu cầu,
   đo **thời gian phục vụ** thay vì thời gian chờ (đo sai cái này làm lịch lệch), và dùng phản hồi AIMD để phát hiện nút
   thắt ẩn; phòng đang có nghi vấn được ưu tiên thêm khung. Hai tiến trình đạt 64,7 khung/giây với GPU bận ~97%.

Image Edge Linux bản CUDA (onnxruntime-gpu, CUDA 13, cuDNN 9 dạng wheel ghim băm) suy luận tư thế **6,9 ms**/khung trên
cùng RTX 4050, nhanh hơn DirectML ~1,8×. Core với 4 worker phục vụ 480 người dùng mô phỏng ở 182 yêu cầu/giây không
lỗi; đo tải còn lộ ra một deadlock khi nhiều Edge cùng gửi sự kiện của một phòng (sửa bằng khóa tư vấn theo thứ tự cố
định) và pool kết nối vượt `max_connections` (sửa bằng ngân sách pool theo số worker).

## Độ tin cậy: mất mạng là trạng thái bình thường

Một chaos test chạy đúng mã của Edge gửi 5 sự kiện/giây tới Core thật qua một proxy có thể cắt: 30 giây mất mạng, rồi
tắt hẳn Core 25 giây. Kết quả: **543 sự kiện sinh ra, 543 nhận, 543 khác nhau** — không mất, không trùng. Lượt đầu lộ ra
một vấn đề tinh tế: mỗi sự kiện chờ gửi lại theo backoff mũ riêng (tới 300 giây), nên sau khi có mạng hàng đợi cũ phải
chờ hết thời gian của chính nó — cảnh báo tới hội đồng trễ hàng chục giây. Sửa: khi mất kết nối, cứ 5 giây thăm dò nhẹ;
ngay khi có phản hồi thật, đặt lại backoff cho cả hàng đợi. Thời gian gửi bù giảm từ 19 giây xuống **5,5 giây**.

Mất GPU giữa chừng (driver sập, "device removed") khiến mỗi mô hình tự tạo lại phiên suy luận trên CPU đúng một lần,
heartbeat báo trạng thái suy giảm; đĩa sắp đầy thì ngừng ghi clip nhưng vẫn gửi sự kiện.

## Cài đặt: sản phẩm bắt đầu từ lệnh đầu tiên

Một trường học không có đội DevOps. Bản cài on-prem là một stack Docker Compose (Caddy, API, worker, Console, PostgreSQL,
Valkey, NATS, SeaweedFS, MediaMTX) với các mạng nội bộ không ra Internet, container chỉ đọc và không đặc quyền, image ghim
digest — và một trình cài hỏi–đáp. Trình cài sinh **mọi** bí mật bằng CSPRNG, không bao giờ ghi đè tệp khóa đã có (ghi
đè = đổi KEK = mất dữ liệu đã mã hóa), tải mô hình có kiểm băm, chạy migration, khởi tạo CA cho Edge, tạo quản trị viên
đầu tiên với mật khẩu dùng một lần — **không có tài khoản mặc định, không có trang "cài đặt lần đầu" trên web** — rồi tự
kiểm tra 15 mục. Một bộ nghiệm thu tự động chạy 30 bước trên bản cài thật, từ đăng nhập bắt buộc đổi mật khẩu và MFA tới
kích hoạt Edge qua mTLS và URL ký sẵn ở cổng kho.

Đo trên một bản sao mã nguồn mới với BuildKit không bộ đệm: build 142 giây, cài 34 giây, nghiệm thu 30/30 trong 34
giây; cài một máy Edge Windows từ bộ đệm trống 26 giây.

## Đánh giá trung thực

Đây là phần dễ bị bỏ qua nhất trong các dự án AI. Bộ kiểm chứng tổng hợp (9 video, 10,8 phút) xác nhận đường xử lý chạy
đúng đầu–cuối: 6/6 hành vi tái tạo được (phá camera, rời chỗ) được phát hiện, 0 cảnh báo sai, kể cả kịch bản "rời chỗ 4
giây" đúng thiết kế là **không** cảnh báo. Nhưng 0 cảnh báo sai trên 0,18 giờ chỉ cho cận trên 95% là 16,6 cảnh báo sai
mỗi giờ — muốn khẳng định ≤ 0,5/giờ cần ít nhất 6 giờ âm tính. Xác thực khuôn mặt trên LFW đạt ROC AUC 0,995, tỷ lệ nhận
nhầm 0,1% ở ngưỡng vận hành — nhưng LFW là ảnh báo chí chất lượng cao, ảnh camera phòng thi nhỏ và nghiêng hơn.

Độ chính xác của các hành vi tinh — điện thoại, tài liệu, nhìn bài, trao đổi — **chưa được đo trên video phòng thi thật
có nhãn**. Dự án có sẵn giao thức thu thập, hướng dẫn gán nhãn và một kế hoạch thí điểm "chế độ bóng": kỳ thi vẫn theo
quy chế, cảnh báo không dùng để xử lý ai, chỉ đo — và chỉ diễn ra khi có văn bản cho phép của nhà trường cùng đồng ý của
từng người tham gia.

## Bài học

- **Viết hợp đồng dữ liệu trước mô hình.** Phần lớn độ bền của hệ thống đến từ những thứ nhàm chán: sự kiện idempotent,
  máy trạng thái kiểm hai lớp, ngưỡng theo giây, chính sách chốt theo ca.
- **Giải thích được rẻ hơn chính xác hơn.** Một cảnh báo 80% có giải thích rõ hữu ích hơn một cảnh báo 90% không ai hiểu
  vì sao — và nó tạo ra dữ liệu phản hồi để mô hình tốt dần.
- **Đo lật ngược trực giác.** Nút thắt là GIL chứ không phải GPU; độ trễ gửi bù đến từ backoff chứ không từ mạng;
  deadlock chỉ hiện ra dưới tải đồng thời. Không bài đo nào trong số đó có thể thay bằng suy luận.
- **"Chưa đo" là một câu trả lời hợp lệ.** Nó rẻ hơn rất nhiều so với một con số đẹp bị bác bỏ trong buổi thí điểm đầu
  tiên.

---

*Mã nguồn: AGPL-3.0. Số liệu: [báo cáo đánh giá](../evaluation/report.md), [hiệu năng](../evaluation/performance.md),
[độ tin cậy](../ops/reliability.md), [bộ tối ưu](../evaluation/optimizer.md), [cài đặt](../install/onprem.md).*
