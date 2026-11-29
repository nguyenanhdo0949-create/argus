# Kịch bản video demo ARGUS (3 phút)

Video quay **màn hình** Console và điện thoại giám thị với dữ liệu trình diễn tổng hợp — không quay người thật. Nếu
muốn thêm cảnh phòng thi thật, chỉ quay khi có đồng ý bằng văn bản của mọi người xuất hiện trong khung hình
([Phiếu đồng ý](../pilot/consent.md)) và làm mờ khuôn mặt trước khi công bố.

## Video tự động (không cần quay tay)

Một lệnh dựng lại toàn bộ video từ Console thật chạy trên dữ liệu trình diễn tổng hợp:

```powershell
uv run just up            # hạ tầng dev
uv run just demo-video    # ghi khung hình (Playwright + CDP) rồi ghép MP4 → dist/demo/argus-demo.mp4
```

- `apps/web/e2e/demo/record.demo.ts` điều khiển 4 vai trong 7 cảnh (Trung tâm chỉ huy → điện thoại giám thị A101 →
  hàng đợi xử lý với xác nhận cần người thứ hai → vụ báo nhầm đã bỏ qua → niêm phong vỡ trên trang giới thiệu →
  thanh tra xác minh chuỗi kiểm toán → lập kế hoạch và phân công giám thị), ghi khung hình bằng CDP screencast kèm mốc
  thời gian; con trỏ chuột vẽ bằng phần tử phủ.
- `scripts/make_demo_video.py` ghép 1920×1080, 30 khung/giây, H.264 (`-crf 20`), phụ đề tiếng Việt in sẵn, khung
  điện thoại, nhãn "Dữ liệu mô phỏng — không có người thật" ở mọi cảnh, màn mở đầu và kết.
- Bản dựng ngày 29/11/2026: **1 phút 43 giây, 3,6 MB**. Phụ đề chỉ dùng số đã đo (xếp chỗ 1.000 thí sinh 1,8 s,
  phân công giám thị 3.000 thí sinh 0,3 s); bỏ các con số chỉ có trong dữ liệu trình diễn (ví dụ tốc độ khung hình
  Edge mô phỏng).
- Video không nằm trong git (`dist/` bị bỏ qua) — đính kèm vào bản phát hành hoặc chia sẻ riêng.

Bản có lời dẫn và cảnh điện thoại thật vẫn quay theo kịch bản tay dưới đây.

## Chuẩn bị (10 phút)

```powershell
docker compose -f infra/compose/dev.yml up -d                 # hạ tầng dev
py -3.12 -m uv run python scripts/showcase.py                 # ca thi đang diễn ra, Edge trực tuyến, 3 vụ việc mở
py -3.12 -m uv run python scripts/showcase.py --serve         # Core cổng 8000 trên dữ liệu trình diễn
pnpm --dir apps/web dev                                       # Console cổng 3000
py -3.12 -m http.server 8090 --directory apps/landing         # trang giới thiệu (cảnh niêm phong)
```

Tài khoản trình diễn: tổ chức `DEMO`, các tài khoản `truongdiem`, `gt05` (giám thị phòng A101), `khaothi`, `hoidong`,
`thanhtra` — mật khẩu chung ở `apps/api/src/argus_api/seed.py` (chỉ máy phát triển). Ghi màn hình 1920×1080, 30 khung
hình/giây (OBS); điện thoại: Chrome DevTools chế độ thiết bị 390×844 hoặc điện thoại thật trong mạng LAN.

## Kịch bản

| Thời điểm | Hình | Lời dẫn (gợi ý) | Chữ trên màn hình |
|---|---|---|---|
| 0:00–0:12 | Logo chữ ARGUS trên nền mực đêm, con dấu đỏ ấn xuống | "Phòng thi có hai giám thị cho ba mươi thí sinh. ARGUS giúp họ nhìn thấy điều mắt thường bỏ sót — và để họ quyết định." | Giám sát thi có kiểm chứng |
| 0:12–0:35 | **Trung tâm chỉ huy** (`truongdiem`): sơ đồ 2 phòng, ghế C4 nhấp nháy đỏ, danh sách vụ việc | "Máy Edge đặt cạnh camera xử lý hình ảnh ngay trong phòng. Về máy chủ của trường chỉ có sự kiện và clip đã băm — video không rời khỏi trường." | Edge: CUDA · 4 camera · 7,8 khung/giây |
| 0:35–1:00 | Điện thoại giám thị (`gt05`): thẻ "C4 · Sử dụng điện thoại · Nghiêm trọng"; bấm **Đã nhận — đến kiểm tra ghế** | "Cảnh báo đến đúng giám thị phòng A101, trong giờ trực. Giám thị tới tận ghế để xem." | Chỉ phòng được phân công |
| 1:00–1:30 | **Hàng đợi xử lý**: chi tiết vụ C4, phần *Vì sao hệ thống cảnh báo*; bấm **Xác nhận vi phạm** → bắt buộc mô tả → thông báo "chờ người thứ hai đồng ký" | "Mỗi cảnh báo nói rõ vì sao: vật thể, tư thế, thời gian, xác suất. Xác nhận phải mô tả điều đã thấy; vụ nghiêm trọng cần người thứ hai đồng ký." | Con người quyết định |
| 1:30–1:50 | Vụ V16 đã bỏ qua với lý do "giám thị đi ngang che camera" | "Báo nhầm thì bỏ qua kèm lý do — dữ liệu đó giúp hệ thống bớt báo nhầm về sau." | Bỏ qua cũng cần lý do |
| 1:50–2:20 | Trang giới thiệu, phần **Sửa một chữ, niêm phong vỡ**: gõ thêm một chữ vào biên bản → lá đỏ, con dấu "ĐÃ VỠ" → **Khôi phục bản gốc** | "Hết ca, ARGUS niêm phong mọi bằng chứng bằng gốc Merkle và chữ ký số. Sửa một chữ thôi — niêm phong vỡ, ai cũng kiểm chứng được." | SHA-256 · Merkle · Ed25519 |
| 2:20–2:40 | **Nhật ký kiểm toán** (`thanhtra`): bấm **Xác minh toàn bộ chuỗi** | "Mọi thao tác nhạy cảm nối thành chuỗi băm; cơ sở dữ liệu chặn sửa và xóa." | Kiểm toán không sửa được |
| 2:40–2:52 | Trang ca thi của **Phòng Khảo thí**: sơ đồ ghế, nút tải sơ đồ PDF | "Trước giờ thi: xếp 1.000 chỗ ngồi trong 2 giây, bạn cùng lớp không ngồi cạnh nhau." | 1.000 thí sinh · 1,9 giây |
| 2:52–3:00 | Màn kết: con dấu, lời mời thí điểm | "Chạy trên máy chủ của trường, đúng Luật Bảo vệ dữ liệu cá nhân 2025. Mời trường bạn thí điểm." | [liên hệ] |

## Lưu ý khi dựng

- Mọi tên thí sinh trong dữ liệu trình diễn là tổ hợp ngẫu nhiên; ghi phụ đề góc dưới: "Dữ liệu mô phỏng".
- Không quay thanh địa chỉ có mật khẩu, tệp `.env` hay cửa sổ terminal có khóa.
- Số liệu trong lời dẫn lấy từ [Hiệu năng](../evaluation/performance.md) và [Bộ tối ưu CP-SAT](../evaluation/optimizer.md) —
  không thêm số chưa đo.
- Thời lượng mỗi cảnh là gợi ý; bản 60 giây cho mạng xã hội: giữ các cảnh 0:12, 0:35, 1:50 và màn kết.
