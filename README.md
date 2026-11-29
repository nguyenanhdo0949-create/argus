# ARGUS — Giám sát thi có kiểm chứng

**ARGUS** là nền tảng liêm chính thi cử: AI chạy **ngay tại phòng thi** phát hiện dấu hiệu gian lận, giám thị nhận
cảnh báo kèm **giải thích và bằng chứng đã niêm phong**, còn **quyết định luôn thuộc về con người**. Toàn bộ hệ thống
chạy trên máy chủ của trường (on-prem), video không rời khỏi trường, thiết kế theo Luật Bảo vệ dữ liệu cá nhân 2025.

Phiên bản 2.0.0 · mã nguồn AGPL-3.0 · Python 3.12 · Next.js 16 · PostgreSQL 16 · ONNX Runtime

> *English summary.* ARGUS is an exam-integrity platform: computer vision runs on edge devices next to the exam-room
> cameras, proctors receive explained alerts with cryptographically sealed evidence (SHA-256 + RFC 9162 Merkle roots
> signed with Ed25519), and humans make every decision. Core runs on-premises (FastAPI, PostgreSQL with row-level
> security, envelope encryption, mTLS for edge devices), with a Next.js console, CP-SAT exam planning, post-exam
> collusion analysis and a one-command installer. All numbers below are measured and reproducible.

![Trung tâm chỉ huy: sơ đồ hai phòng thi, ghế C4 sáng đỏ vì cảnh báo dùng điện thoại, danh sách vụ việc đang mở](docs/img/screens/console-command-center.png)

<sub>Ảnh chụp ARGUS Console với dữ liệu mô phỏng (`scripts/showcase.py`) — tên người là tổ hợp ngẫu nhiên, không có hình
ảnh người thật.</sub>

## Làm được gì

- **Phát hiện tại chỗ** 18 hành vi theo quy chế (V01–V18): thi hộ, rời chỗ, người lạ, điện thoại, thiết bị đeo, tai
  nghe, tài liệu, nhìn bài, trao đổi, chuyền vật, chụp đề, gian lận trên máy thi, giọng nói thứ hai, phá camera,
  phát sóng vô tuyến… YOLO11 pose/detect + vùng quan tâm, theo vết, gán ghế, máy trạng thái theo **giây**, hợp nhất
  bằng chứng **log-odds có bán rã**.
- **Con người trong vòng lặp**: cảnh báo đến đúng giám thị phòng đó trong giờ trực; xác nhận phải mô tả, bỏ qua phải có
  lý do; vụ nghiêm trọng cần **hai người ký**; hội đồng quyết định; thí sinh khiếu nại. Máy trạng thái được CSDL kiểm
  lại bằng trigger.
- **Chuỗi lưu giữ bằng chứng**: clip băm SHA-256 tại Edge, Core tự băm lại khi nhận; niêm phong ca thi bằng gốc Merkle
  ký Ed25519; gói bằng chứng kiểm chứng độc lập; nhật ký kiểm toán nối chuỗi băm, ký gốc hằng ngày.
- **Lập kế hoạch thi**: xếp chỗ + mã đề và phân công giám thị bằng **CP-SAT** (không cùng lớp kề nhau, chống xung đột
  lợi ích), giải thích khi vô nghiệm; sơ đồ phòng PDF; điểm danh kiosk khuôn mặt + liveness.
- **Hậu kiểm**: chỉ số thông đồng ω (Wollack) phi tham số + hiệu chỉnh FDR Benjamini–Hochberg; watermark đề in.
- **Bảo mật & tuân thủ**: mTLS Edge ↔ Core bằng CA riêng, RBAC + ABAC theo khung giờ, Row-Level Security 44 bảng, mã
  hóa trường AES-256-GCM, MFA bắt buộc, OWASP ASVS L2, kiểm thử xâm nhập; DPIA, quyền chủ thể dữ liệu (xuất/xóa có
  chứng nhận), bằng chứng làm mờ người không liên quan.

<table>
<tr>
<td width="62%"><img src="docs/img/screens/console-triage.png" alt="Hàng đợi xử lý: vụ việc xếp theo điểm ưu tiên, chi tiết vụ sử dụng điện thoại với phần Vì sao hệ thống cảnh báo"></td>
<td width="38%"><img src="docs/img/screens/proctor-mobile.png" alt="Chế độ giám thị trên điện thoại: hai cảnh báo của phòng A101"></td>
</tr>
<tr>
<td><sub>Hàng đợi xử lý và lời giải thích của cảnh báo</sub></td>
<td><sub>Điện thoại giám thị: chỉ phòng được phân công</sub></td>
</tr>
</table>

## Kiến trúc

```mermaid
flowchart LR
  subgraph site["Điểm thi"]
    CAM[Camera RTSP] --> EDGE["Edge Agent<br/>YOLO11 · theo vết · gán ghế<br/>hợp nhất log-odds · clip + SHA-256<br/>hàng đợi SQLite lưu-chuyển tiếp"]
    KIOSK[Kiosk điểm danh]
    PHONE[Điện thoại giám thị]
  end
  subgraph core["Core on-prem (Docker Compose)"]
    CADDY[Caddy · TLS · mTLS]
    API["API FastAPI<br/>RBAC+ABAC · RLS · mã hóa trường"]
    WEB[Console Next.js]
    WORK[Worker nền]
    DB[(PostgreSQL)]
    S3[(Kho bằng chứng)]
    BUS[(NATS)]
    MTX[MediaMTX]
  end
  EDGE -- "sự kiện + clip băm (mTLS :8443)" --> CADDY
  KIOSK & PHONE -- ":443" --> CADDY
  CADDY --> API & WEB
  API & WORK --- DB & S3 & BUS
  EDGE -- RTSP --> MTX -- "WHEP qua /media" --> PHONE
```

| Thành phần | Công nghệ |
|---|---|
| Edge Agent (`apps/edge-agent`) | Python 3.12, ONNX Runtime (DirectML / CUDA / CPU), OpenCV, MediaPipe, SQLite WAL |
| Core API (`apps/api`) | FastAPI, SQLAlchemy async, Alembic, PostgreSQL 16 (RLS), Valkey, NATS JetStream, S3 (SeaweedFS) |
| Console (`apps/web`) | Next.js 16, React 19, Tailwind v4, shadcn/Base UI, TanStack Query, WebRTC (WHEP) |
| Tối ưu & phân tích (`packages/optimizer`, `packages/analytics`) | OR-Tools CP-SAT, NumPy/SciPy |
| Âm thanh, vô tuyến (`packages/audio-core`, `packages/rf-core`, `apps/rf-sensor`) | Silero VAD, SRP-PHAT, ESP32 |
| Bản cài (`deploy/`) | Docker Compose, Caddy, trình cài bash/PowerShell, image Edge CUDA/CPU |

## Số liệu đã đo

Đo trên laptop i7-13620H + RTX 4050 Laptop, 23–29/11/2026; lệnh tái lập có trong từng báo cáo.

| Hạng mục | Kết quả | Nguồn |
|---|---|---|
| Suy luận tư thế trên GPU (CUDA, FP16) | **6,9 ms**/khung (DirectML: 12,4 ms) | [performance.md](docs/evaluation/performance.md) |
| Sức chứa một máy Edge | tuyến tính tới **6 camera × 7,3 khung/s**, phòng 9 người, 1080p | [performance.md](docs/evaluation/performance.md) |
| Core API (4 worker) | **480 người dùng, 182 yêu cầu/s, 0 lỗi** | [performance.md](docs/evaluation/performance.md) |
| Mất mạng / tắt máy chủ giữa ca | **0 sự kiện mất, 0 trùng**; gửi bù xong 5,5 s sau khi có mạng | [reliability.md](docs/ops/reliability.md) |
| Xác thực khuôn mặt (LFW, 6.000 cặp) | ROC AUC **0,995**; FAR 0,1% / FRR 2,1% ở ngưỡng vận hành | [report.md](docs/evaluation/report.md) |
| Xếp chỗ CP-SAT | **1.000 thí sinh / 43 phòng trong 1,9 s**, 43/43 tối ưu, 0 vi phạm | [optimizer.md](docs/evaluation/optimizer.md) |
| Phân công giám thị | 258 phòng-buổi, 141 giám thị trong **13 s**, 0 vi phạm ràng buộc cứng | [optimizer.md](docs/evaluation/optimizer.md) |
| Cài máy chủ từ mã nguồn | build không cache 142 s + cài 34 s; **nghiệm thu 30/30** | [onprem.md](docs/install/onprem.md) |
| Sao lưu / khôi phục | dump 51 MB trong 5,8 s, khôi phục 10,3 s, toàn bộ niêm phong + chuỗi kiểm toán hợp lệ | [backup-restore.md](docs/ops/backup-restore.md) |

**Chưa đo** (cần thí điểm có văn bản cho phép và đồng ý của người tham gia — [kế hoạch](docs/pilot/plan.md)): độ chính
xác điện thoại/tài liệu/nhìn bài/trao đổi trên video phòng thi thật có nhãn; cảnh báo sai mỗi giờ ngoài thực tế; SUS
với giám thị; soak 8 giờ; Edge Jetson; phân công giám thị > 1.000 thí sinh trong một lần giải.

## Cài đặt

**Máy chủ** (Linux hoặc Windows có Docker ≥ 25, Compose ≥ 2.24) — trình cài tự sinh mọi bí mật, khởi tạo CSDL, tạo quản
trị viên đầu tiên với mật khẩu dùng một lần và tự kiểm tra 15 mục bảo mật; không có tài khoản mặc định:

```bash
git clone <địa chỉ kho mã> argus && cd argus/deploy/onprem
./install.sh            # Windows: .\install.ps1
```

**Edge** (máy tại điểm thi): Windows — `deploy/edge/install-edge.ps1` (DirectML, tác vụ chạy nền); Linux —
`deploy/edge/compose.yml` (image CUDA hoặc CPU). Hướng dẫn đầy đủ: [docs/install](docs/install/onprem.md).

### Môi trường phát triển

```powershell
docker compose -f infra/compose/dev.yml up -d           # PostgreSQL, Valkey, NATS, S3, MediaMTX, Mailpit
py -3.12 -m uv sync                                     # Core (uv workspace)
py -3.12 -m uv run argus db upgrade; py -3.12 -m uv run argus seed demo
py -3.12 -m uv run argus serve                          # API :8000
pnpm --dir apps/web install; pnpm --dir apps/web dev    # Console :3000
py -3.12 -m uv sync --project apps/edge-agent           # Edge (môi trường riêng)
py -3.12 -m uv run pytest                               # kiểm thử Core (cần hạ tầng dev cho phần tích hợp)
```

## Cấu trúc repo

```text
apps/
  api/            Core API (FastAPI) + CLI `argus` (setup, keys, db, seed, serve, worker)
  web/            Console Next.js: chỉ huy, xử lý vụ việc, kế hoạch thi, quản trị, PWA giám thị, kiosk
  edge-agent/     Edge Agent: thị giác, hợp nhất bằng chứng, lưu-chuyển tiếp, ghi clip, mTLS
  exam-agent/     tác tử máy thi (phòng máy)
  rf-sensor/      firmware cảm biến vô tuyến ESP32
  landing/        trang giới thiệu tĩnh
packages/         contracts · vision-core · audio-core · rf-core · optimizer · analytics · watermark
deploy/           onprem/ (compose, Caddy, trình cài) · edge/ (bộ cài Windows, compose Linux)
infra/            hạ tầng dev, cấu hình PostgreSQL/NATS/MediaMTX
ml/               dữ liệu, đánh giá, hiệu chỉnh, tối ưu mô hình (môi trường PyTorch riêng)
docs/             tài liệu MkDocs: cài đặt, hướng dẫn, vận hành, bảo mật, tuân thủ, đánh giá, thí điểm
scripts/ tests/   tải mô hình, chuỗi cung ứng, sao lưu, benchmark, nghiệm thu, tải, chaos
legacy/v1/        mã nguồn v1 (thẻ v1.0-legacy)
```

## Tài liệu

Trang tài liệu MkDocs (`mkdocs.yml`): `uvx --with-requirements docs/requirements.txt --from mkdocs mkdocs serve`.
Điểm vào: [cài máy chủ](docs/install/onprem.md) · [cài Edge](docs/install/edge.md) ·
[hướng dẫn quản trị](docs/guides/admin.md) · [hướng dẫn giám thị](docs/guides/proctor.md) ·
[mô hình mối đe dọa](docs/security/threat-model.md) · [DPIA](docs/compliance/dpia.md) ·
[báo cáo đánh giá](docs/evaluation/report.md) · [kế hoạch thí điểm](docs/pilot/plan.md) ·
[bài viết kỹ thuật](docs/articles/argus-ky-thuat.md) · [nhật ký thay đổi](CHANGELOG.md).

## Giấy phép

Mã nguồn: **GNU AGPL-3.0** ([LICENSE](LICENSE)) — triển khai ARGUS như một dịch vụ mạng cho người khác dùng thì phải
cung cấp mã nguồn (kể cả phần đã sửa) cho người dùng đó. Mô hình YOLO11 của Ultralytics cũng theo AGPL-3.0: bản thương
mại đóng mã cần giấy phép Enterprise của Ultralytics hoặc thay detector Apache-2.0. Thành phần bên thứ ba:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Hồ sơ tuân thủ trong `docs/compliance` là mẫu tham khảo, cần pháp chế
của đơn vị rà soát trước khi áp dụng.
