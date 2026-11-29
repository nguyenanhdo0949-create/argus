# Chất lượng phần mềm: kiểm thử, hợp đồng API, độ phủ

> Đo ngày 30/11/2026 trên máy phát triển (Windows 11, Python 3.12). CI chạy cùng các bộ kiểm thử trên Ubuntu
> (`.github/workflows/ci.yml`). Lệnh tái lập ở mục 5.

## 1. Các bộ kiểm thử

| Bộ | Số lượng | Nội dung | Lệnh |
|---|---:|---|---|
| Core — đơn vị | 138 | miền nghiệp vụ, mật mã, Merkle, PDF, proxy, thiết lập, bus NATS (không treo khi NATS vắng), tác tử máy thi, watermark đề thi, chấm SUS thí điểm | `uv run just test-unit` |
| Core — thuộc tính (Hypothesis) | trong bộ trên | xếp chỗ, phân công giám thị (đối chiếu bộ kiểm độc lập), fusion | — |
| Core — tích hợp | 54 | PostgreSQL RLS + S3 thật: luồng thi, Edge, mTLS, bảo mật (10 kịch bản tấn công), quyền riêng tư, worker, sơ đồ ghế, liveness đăng ký, lệch giờ Edge | `uv run just test` |
| Core — hợp đồng API | 1 test × **115 thao tác** | Schemathesis sinh yêu cầu đúng/sai lược đồ từ OpenAPI cho mọi thao tác | `uv run just test -k contract` |
| Edge | 127 | pipeline thị giác, tín hiệu, fusion, ghi clip, ghi liên tục + cắt đa góc (ffmpeg thật), hàng đợi gửi bù, đồng hồ, âm thanh, vô tuyến | `uv run just test-edge` |
| ML | 13 | bộ đánh giá, hiệu chỉnh, gán nhãn | `uv run just test-ml` |
| Console — đầu-cuối (Playwright) | 22 | đăng nhập/đăng xuất, Trung tâm chỉ huy, hàng đợi phím tắt, biên bản PDF, lập kế hoạch + phân công giám thị, báo cáo, quản trị, kiểm toán; phát đồng bộ hai góc quay; kéo-thả sơ đồ ghế; chụp đăng ký 3 bước; kiosk quét QR CCCD (Việt/Anh); trang thi tiếng Anh; PWA giám thị ngoại tuyến và kiosk trên điện thoại (Pixel 7); phát camera WHIP (bật riêng); **axe WCAG 2.1 AA ở mọi màn hình được kiểm**; 4 ảnh chuẩn hồi quy hình ảnh (đăng nhập, lưu giữ, thư viện giao diện tối/sáng) | `uv run just e2e` |
| Hỗn loạn / tải / sao lưu | script | mất mạng Edge↔Core, 480 người dùng, diễn tập khôi phục | `tests/chaos`, `tests/load`, `scripts/backup_restore_drill.py` |

## 2. Kiểm thử hợp đồng API (Schemathesis)

`apps/api/tests/integration/test_contract.py` chạy Core thật (uvicorn, cổng ngẫu nhiên) trên CSDL kiểm thử, đăng nhập
bằng quản trị viên của một tổ chức riêng, rồi cho Schemathesis sinh yêu cầu — cả hợp lệ lẫn sai lược đồ — cho **mọi**
thao tác trong đặc tả. Bốn kiểm tra: không lỗi máy chủ (5xx); phản hồi khớp lược đồ đã khai báo; kiểu nội dung khớp;
dữ liệu sai lược đồ bị từ chối bằng 4xx. Mặc định 6 ví dụ/thao tác (CI); chạy sâu `ARGUS_CONTRACT_EXAMPLES=50`
(~5.600 yêu cầu).

Lỗi tìm thấy và đã sửa:

| # | Phát hiện | Mức | Sửa |
|---|---|---|---|
| 1 | Đặc tả khai báo lỗi 422 là `application/json` + lược đồ mặc định FastAPI; API thật trả `application/problem+json` (RFC 9457) | Hợp đồng sai — client sinh từ đặc tả mang kiểu lỗi sai | Đặc tả khai báo lược đồ `Problem` cho 422 và mọi mã lỗi khác (`default`) |
| 2 | `POST /devices` với điểm thi/phòng không tồn tại → **500** (vi phạm khóa ngoại) | Lỗi máy chủ | Kiểm tồn tại → 404; phòng khác điểm thi → 422 |
| 3 | `GET /audit?before_seq=2^63` → **500** (tràn BIGINT) | Lỗi máy chủ | Giới hạn tham số `1 ≤ before_seq ≤ 2^63−1` |
| 4 | Chuỗi chứa ký tự NUL (`\u0000`) ở body/tham số → **500** ở 3 thao tác (PostgreSQL không lưu được NUL) | Lỗi máy chủ | Từ chối NUL ở mọi mô hình (`ApiModel`) và ở đường dẫn/tham số (middleware) → 422 |
| 5 | `false` được nhận cho trường số, `0` cho trường bool (Pydantic chế độ lỏng tự ép kiểu) | Nhận dữ liệu sai lược đồ | `ApiModel` (lớp nền chung của 83 mô hình) giữ đúng kiểu JSON cho số và bool; không nhận NaN/Infinity |
| 6 | Tọa độ cực lớn khi hiệu chuẩn camera → tràn số; hiệu chuẩn suy biến cho sai số **NaN**, mà `NaN > 0,3` luôn sai ⇒ hiệu chuẩn hỏng **được nhận** | Lỗi logic | Giới hạn miền tọa độ; sai số suy biến trả `+inf`, điều kiện viết `not err ≤ 0,3` |

Lưới an toàn thêm: lỗi CSDL do dữ liệu đầu vào được phân loại theo SQLSTATE (lớp 22 → 422, lớp 23 → 409) thay vì 500
— driver asyncpg chỉ được SQLAlchemy gói thành `DBAPIError` chung cho nhiều lỗi dữ liệu.

Kết quả sau sửa: **113/113 thao tác đạt** ở cả mức 6 và 50 ví dụ/thao tác; lần đo lại 30/11/2026 sau khi thêm API sơ đồ ghế và liveness đăng ký: **115/115 thao tác đạt** ở cả hai mức.

## 2b. Kiểm thử đầu-cuối Console và trợ năng

`apps/web/e2e` (Playwright) tự dựng Core (cổng 8030) trên CSDL `argus_e2e` từ kịch bản trình diễn tổng hợp và Console
bản production (cổng 3030), dùng Chrome có sẵn. Mỗi màn hình chính được quét bằng axe-core theo WCAG 2.1 A/AA; vi phạm
mức serious/critical làm test thất bại.

Lần quét đầu tìm thấy và đã sửa:

| Phát hiện | Ảnh hưởng | Sửa |
|---|---|---|
| Nút chính khi rê chuột: tương phản 4,02:1 (cả hai giao diện) | mọi nút chính của Console | token `--primary-hover` (7,1–7,4:1) thay cho làm mờ nền |
| Huy hiệu mức độ: chữ đỏ trên nền đỏ mờ 3,64:1 (tối), 4,17:1 (sáng); "Thấp" 4,48:1 | huy hiệu, hàng đợi, PWA | token chữ riêng `--sev-*-text` cho nền tô màu (≥ 4,6:1), đỏ cơ bản nền tối sáng hơn |
| Nhãn không chứa chữ hiển thị (WCAG 2.5.3): logo, đồng hồ ca thi, nút tài khoản | mọi trang | tên truy cập chứa đúng chữ hiển thị (người dùng điều khiển bằng giọng nói gọi được) |
| Ô chọn tệp ẩn không có tên; ô chọn "Phạm vi so sánh" không có tên | báo cáo, vụ việc, PWA, thí sinh | thêm tên, bỏ khỏi thứ tự Tab (đã có nút có chữ mở hộp chọn tệp) |
| Chấm trạng thái của PWA dùng `aria-label` trên phần tử không có vai trò | PWA giám thị | `role="img"` |
| Nhãn "Realtime đang kết nối" hiển thị khi **đã** kết nối | thanh trên cùng | "Realtime đã kết nối" / "Đang kết nối realtime" / "Mất kết nối realtime" |

Kết quả: 13/13 test đạt; 0 vi phạm serious/critical ở 9 màn hình được quét.

Lần chạy trước phát hành (30/11/2026, dữ liệu dựng lại từ đầu, bản build production): **22/22 test đạt** — 21 trong
lượt mặc định (desktop, kiosk quét QR, điện thoại Pixel 7) + kịch bản phát camera WHIP bật riêng
(`ARGUS_E2E_MEDIA=1`, cần MediaMTX dev + Core cổng 8000); 0 vi phạm serious/critical ở mọi màn hình được quét,
gồm bản tiếng Anh của kiosk và trang thi.

## 3. Độ phủ kiểm thử

Mục tiêu kế hoạch (P1.12): lớp nghiệp vụ (domain) ≥ 80%. Đo bằng `pytest-cov` (dòng + nhánh).

**Core** (161 test + 113 thao tác hợp đồng, đo 29/11/2026):

| Tầng | Độ phủ |
|---|---:|
| Nghiệp vụ lõi `argus_api/domain` | **97,7%** |
| Hợp đồng sự kiện `argus_contracts` | **98,1%** |
| Phân tích thông đồng `argus_analytics` | **97,5%** |
| Tối ưu CP-SAT `argus_optimizer` | **91,3%** |
| Bảo mật + nhật ký kiểm toán | 87,4% |
| Dịch vụ (`services`) | 75,0% |
| Router API (`modules`) | 66,9% |
| Khác (CLI, seed, thiết lập, CSDL) | 71,2% |
| **Tổng** | **70,5%** |

**Edge** (119 test, đo 29/11/2026): các gói nghiệp vụ đều trên 80% — tín hiệu 97%, hợp nhất bằng chứng 100%, tracking 97%, gán ghế
92%, đặc trưng hành vi 93%, nhận diện 87%, âm thanh 84–100%, vô tuyến 96–98%. Tổng Edge 79%.

Phần độ phủ thấp và cách đang kiểm:

| Mã | Độ phủ | Kiểm bằng |
|---|---:|---|
| `argus_api/realtime.py` (WebSocket) | 14% | e2e Console (cảnh báo realtime trên Trung tâm chỉ huy) |
| `argus_api/modules/analytics.py` | 19% | thuật toán ω-index ở `argus_analytics` phủ 97,5%; router mỏng |
| `argus_edge/agent.py`, `camera.py`, `cli.py` | 25–45% | `scripts/e2e_edge.py`, chaos test, nghiệm thu on-prem 30 bước (điều phối luồng, phần cứng) |

## 4. Kiểm tra tĩnh

| Công cụ | Phạm vi | Kết quả |
|---|---|---|
| ruff format + check | toàn bộ Python | sạch |
| mypy `--strict` | Core 102 tệp, Edge 49 tệp | 0 lỗi |
| ESLint + `tsc --noEmit` | Console | sạch |
| Bandit (Medium+) | Core, Edge, tác tử máy thi, packages | 0 (2 dương tính giả có chú thích lý do) |
| pip-audit (theo băm lockfile) | Core, Edge | 0 lỗ hổng đã biết |
| pnpm audit `--prod` | Console | 0 |
| gitleaks | toàn bộ lịch sử git | 0 |
| Trivy config (HIGH/CRITICAL) | Dockerfile, compose, IaC | 0 |
| actionlint | workflow GitHub Actions | sạch |

## 5. Tái lập

```bash
uv run just up                                   # PostgreSQL, Valkey, S3…
uv run just test                                 # Core: đơn vị + tích hợp + hợp đồng (6 ví dụ/thao tác)
ARGUS_CONTRACT_EXAMPLES=50 uv run pytest apps/api/tests/integration/test_contract.py   # fuzz sâu
uv run pytest --cov=argus_api --cov=argus_contracts --cov=argus_optimizer --cov=argus_analytics --cov-report=term
uv run --directory apps/edge-agent --with pytest-cov pytest --cov=argus_edge --cov=argus_vision --cov=argus_audio --cov=argus_rf
uv run just typecheck && uv run just audit
```
