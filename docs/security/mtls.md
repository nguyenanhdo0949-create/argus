# mTLS Edge ↔ Core — thiết kế, vận hành và kết quả kiểm thử (P6.2)

> Phạm vi: kênh giữa **Edge Agent** (máy cạnh camera trong phòng thi) và **Core** (máy chủ trung tâm).
> Console (trình duyệt) và MediaMTX không đi qua cổng này.

## 1. Kiến trúc

```
Edge Agent ──TLS 1.2/1.3 + chứng chỉ client──▶ Caddy (cổng Edge :8443) ──HTTP nội bộ──▶ Core API
  mtls.key  (khóa riêng, sinh tại Edge)          client_auth verify_if_given            ARGUS_EDGE_MTLS=required
  mtls.crt  (CA Edge của Core ký)                trust_pool = edge-ca.crt               ARGUS_TRUSTED_PROXIES=[IP Caddy]
  edge.key  (khóa API, X-Edge-Key)               header_up X-Client-Cert-SHA256 ──▶     so dấu vân tay với bản ghi Edge
```

Hai yếu tố độc lập cho mỗi yêu cầu của Edge:

| Yếu tố | Kiểm ở đâu | Khi bị lộ riêng lẻ |
|---|---|---|
| Khóa API `edge_…` (header `X-Edge-Key`, Core chỉ lưu băm) | Core | Vô dụng nếu không có khóa riêng mTLS của đúng thiết bị đó |
| Chứng chỉ client + khóa riêng `mtls.key` | Caddy (chuỗi CA, hạn) + Core (dấu vân tay SHA-256 ghim theo từng Edge) | Vô dụng nếu không có khóa API của đúng thiết bị đó |

- **CA Edge** nằm trong Core (`security/edge_ca.py`): EC P-256, hạn 10 năm, `pathlen 0`; khóa CA được mã hóa
  AES-GCM bằng khóa dẫn xuất (HKDF) từ KEK của Core (`edge-ca.key.enc`), tệp quyền 600.
- **Chứng chỉ Edge**: Core tự đặt chủ thể (`CN=edge:<id>`, `O=<mã tổ chức>`, SAN `urn:argus:edge:<org>:<edge>`),
  `EKU=clientAuth`, `CA=false`, hạn `ARGUS_EDGE_CERT_DAYS` (mặc định 365). Chỉ chấp nhận CSR EC P-256/P-384 có chữ ký hợp lệ.
- **Ghim dấu vân tay**: Core lưu `cert_fingerprint`/`cert_serial`/`cert_not_after` trên bản ghi Edge (migration 0004,
  chỉ mục duy nhất). Gia hạn ⇒ dấu vân tay mới thay thế, chứng chỉ cũ mất hiệu lực **ngay** (không cần CRL/OCSP).
- **Thu hồi**: nút "Thu hồi" trên Console vô hiệu cả khóa API lẫn chứng chỉ của Edge.

### Chế độ `ARGUS_EDGE_MTLS`

| Giá trị | Hành vi | Dùng khi |
|---|---|---|
| `off` (mặc định dev) | Không đòi chứng chỉ; CSR gửi kèm vẫn được cấp chứng chỉ | Phát triển, demo một máy |
| `optional` | Có dấu vân tay thì phải khớp; không có thì vẫn cho qua | Giai đoạn chuyển đổi, Edge cũ chưa có chứng chỉ |
| `required` (mặc định `ARGUS_ENV=prod`) | Thiếu chứng chỉ ⇒ 401; kích hoạt bắt buộc gửi CSR | Vận hành thật |

### Tin header từ proxy — vì sao an toàn

- Caddy **ghi đè** `X-Client-Cert-SHA256` (`header_up`), nên máy khách không tự chèn được. Khi máy khách không trình
  chứng chỉ, Caddy để nguyên chuỗi placeholder — Core chỉ nhận đúng 64 ký tự hex, mọi giá trị khác coi như **thiếu**.
- Core chỉ đọc header khi **kết nối TCP trực tiếp** đến từ `ARGUS_TRUSTED_PROXIES` (`security/proxy.py`,
  `TrustedProxyMiddleware`). ARGUS tắt `proxy_headers` của uvicorn vì uvicorn ghi đè IP kết nối bằng IP trong
  `X-Forwarded-For` — khi đó phép kiểm sẽ xét IP Edge thay vì IP proxy.
- **Bắt buộc ở production**: cổng HTTP của Core chỉ nghe trên mạng nội bộ giữa Caddy và Core; Edge/người dùng không
  được tới thẳng. `ARGUS_TRUSTED_PROXIES` chỉ chứa IP của Caddy — **không** thêm dải mạng của Edge.
- Cổng Edge chỉ mở `/api/v1/edge/*` (mọi đường dẫn khác trả 404). Log truy cập của Caddy lọc bỏ `X-Edge-Key`
  (Caddy chỉ tự ẩn `Authorization`/`Cookie`).

## 2. Triển khai production

1. **Tạo CA Edge** trên Core (production không tự tạo ngầm):
   ```powershell
   argus keys edge-ca-init
   argus keys edge-ca-show   # in chứng chỉ CA (công khai) + dấu vân tay để đối chiếu
   ```
   Thư mục `ARGUS_PKI_DIR` (image Docker: `/var/lib/argus/pki`) phải là volume được sao lưu cùng KEK.
2. **Cổng Edge (Caddy)**: dùng `infra/caddy/Caddyfile.edge` với các biến:
   `EDGE_SITE` (vd `https://edge-gw.truong.edu.vn:8443`), `TLS_CERT`/`TLS_KEY` (chứng chỉ máy chủ từ ACME hoặc CA
   doanh nghiệp), `EDGE_CA` (bản sao `edge-ca.crt`), `CORE_UPSTREAM` (địa chỉ nội bộ của Core).
3. **Core**: `ARGUS_ENV=prod` (tự bật `ARGUS_EDGE_MTLS=required`), `ARGUS_TRUSTED_PROXIES=["<IP Caddy>/32"]`,
   Core nghe trên giao diện nội bộ.
4. **Edge**: kích hoạt bằng mã một lần từ Console; khóa riêng sinh tại máy, chỉ CSR rời máy:
   ```powershell
   $env:ARGUS_EDGE_SERVER_CA_FILE = "C:\ARGUS\server-ca.crt"   # chỉ khi chứng chỉ máy chủ do CA riêng cấp
   argus-edge activate XXXX-XXXX-XXXX --core https://edge-gw.truong.edu.vn:8443
   argus-edge doctor
   ```
   Thư mục dữ liệu Edge chứa `edge.key` (khóa API), `mtls.key`, `mtls.crt`, `mtls-ca.crt` — nên đặt trên ổ được mã
   hóa (BitLocker/LUKS); mất máy ⇒ thu hồi Edge trên Console.

## 3. Vận hành

| Việc | Cách làm |
|---|---|
| Gia hạn chứng chỉ | Tự động: Edge kiểm tra mỗi giờ, còn < `ARGUS_EDGE_CERT_RENEW_BEFORE_DAYS` (30) ngày ⇒ sinh khóa MỚI + CSR, gọi `POST /api/v1/edge/cert`, thay tệp nguyên tử. Nhật ký kiểm toán `edge.cert_renewed` (serial cũ/mới). |
| Kiểm tra hạn | `argus-edge doctor` (dòng "chứng chỉ mTLS"); Console/DB: `edge_node.cert_not_after`. |
| Edge bị mất/nghi lộ | Console → Edge → **Thu hồi**; tạo Edge mới, kích hoạt lại. |
| Edge quá hạn chứng chỉ (tắt máy > 1 năm) | Thu hồi và kích hoạt lại bằng mã mới (gia hạn đòi chứng chỉ còn hiệu lực). |
| Xoay vòng CA Edge | (1) tạo CA mới ở thư mục khác; (2) `EDGE_CA` của Caddy = tệp ghép **cả CA cũ và mới**; (3) chuyển `ARGUS_PKI_DIR` của Core sang CA mới; (4) đặt tạm `ARGUS_EDGE_CERT_RENEW_BEFORE_DAYS=400` cho các Edge ⇒ gia hạn trong ≤ 1 giờ bằng chứng chỉ cũ (vẫn được tin) và nhận chứng chỉ của CA mới; (5) khi mọi `cert_serial` đã đổi, bỏ CA cũ khỏi Caddy. |

**Quyết định so với kế hoạch (step-ca)**: kế hoạch ghi step-ca; ARGUS dùng CA tích hợp trong Core vì (a) cấp chứng
chỉ gắn chặt với kích hoạt/thu hồi/kiểm toán của từng Edge, (b) bớt một dịch vụ phải vận hành on-prem, (c) ghim dấu
vân tay theo thiết bị thay cho CRL/OCSP. Có thể thay bằng step-ca/ACME sau này mà không đổi phía Edge (Edge chỉ gửi CSR).

## 4. Môi trường thử ở máy dev

```powershell
py -3.12 -m uv run python scripts/dev_mtls.py          # CA Edge + chứng chỉ máy chủ localhost trong var/pki
py -3.12 -m uv run python scripts/serve_mtls_dev.py    # Core thứ hai: cổng 8010, ARGUS_EDGE_MTLS=required
```
```powershell
docker run -d --name argus-caddy-mtls -p 127.0.0.1:8443:8443 -v "D:/DU-AN-CAMERA/var/pki:/pki:ro" -v "D:/DU-AN-CAMERA/infra/caddy/Caddyfile.edge:/etc/caddy/Caddyfile:ro" --add-host host.docker.internal:host-gateway caddy:2.10.0
```
Edge thử: `ARGUS_EDGE_DATA_DIR=var/edge-mtls`, `ARGUS_EDGE_SERVER_CA_FILE=var/pki/server/ca.crt`,
`ARGUS_EDGE_CORE_URL=https://localhost:8443`. Dọn dẹp: thu hồi Edge thử trên Console, `docker rm -f argus-caddy-mtls`,
xóa `var/edge-mtls`.

## 5. Kết quả kiểm thử (23/11/2026)

**Tự động** (chạy trong CI):
- Core `tests/integration/test_edge_mtls.py`: kích hoạt thiếu CSR ⇒ 422; chứng chỉ chuỗi đúng CA; thiếu chứng chỉ ⇒ 401;
  placeholder/giá trị rác ⇒ coi như thiếu; dấu vân tay dạng `AA:BB:…` được chuẩn hóa; dấu vân tay lạ ⇒ 401; header từ
  máy không phải proxy ⇒ bỏ qua; qua proxy với `X-Forwarded-For` là IP Edge ở mạng khác ⇒ chấp nhận; máy trong mạng
  Edge gọi thẳng Core kèm header giả ⇒ 401; gia hạn vô hiệu chứng chỉ cũ; thu hồi ⇒ 401; nhật ký kiểm toán.
- Core `tests/unit/test_edge_ca.py`, `tests/unit/test_proxy.py` (XFF, X-Forwarded-Proto, IPv4-mapped IPv6, proxy giả).
- Edge `tests/test_pki.py`, `tests/test_client_tls.py` — **máy chủ HTTPS thật** đòi chứng chỉ client: Edge trình đúng
  chứng chỉ khi dùng CA máy chủ riêng; nạp lại chứng chỉ sau gia hạn; chứng chỉ CA lạ bị cắt ở tầng TLS; CA máy chủ
  sai bị từ chối.

**Đầu-cuối qua Caddy thật** (Edge CLI → Caddy 2.10 :8443 → Core :8010, `ARGUS_EDGE_MTLS=required`,
`ARGUS_TRUSTED_PROXIES` chỉ loopback):

| Kịch bản | Kết quả |
|---|---|
| `argus-edge activate` qua cổng mTLS (CSR → chứng chỉ 365 ngày) | ✓ |
| `argus-edge doctor` — kết nối Core bằng chứng chỉ của chính Edge | ✓ 200 |
| Không trình chứng chỉ, khóa API đúng | ✓ 401 "Thiếu chứng chỉ client (mTLS)" |
| Không chứng chỉ + tự gửi header dấu vân tay đúng | ✓ 401 (Caddy ghi đè header) |
| Chứng chỉ hợp lệ của Edge **khác** + khóa API của Edge này | ✓ 401 "Chứng chỉ client không thuộc thiết bị này" |
| Chứng chỉ do CA lạ ký | ✓ Caddy cắt bắt tay TLS (`unknown ca`) |
| `/api/v1/auth/login`, `/api/v1/media/auth`, `/docs` qua cổng Edge | ✓ 404 |
| Gia hạn sống (ép sớm): chứng chỉ mới dùng được, chứng chỉ cũ | ✓ 200 / ✓ 401 |
| Log Caddy sau khi thêm bộ lọc không còn `X-Edge-Key` | ✓ |

### Lỗi phát hiện nhờ kiểm thử đầu-cuối (đã sửa, có test hồi quy)

| # | Lỗi | Mức | Sửa |
|---|---|---|---|
| M1 | Khóa riêng mTLS và khóa API cùng tên `edge.key` ⇒ kích hoạt xong mất khóa API | Cao (Edge không chạy được) | Tệp mTLS đổi thành `mtls.key/.crt`, `mtls-ca.crt`; test `test_mtls_files_do_not_clobber_api_key` |
| M2 | httpx 0.28 bỏ qua `cert=` khi `verify=<đường dẫn CA>` ⇒ Edge không trình chứng chỉ | Cao (mTLS không hoạt động với CA riêng) | Edge tự dựng `ssl.SSLContext` + `load_cert_chain`; test với máy chủ TLS thật |
| M3 | Log truy cập Caddy ghi nguyên `X-Edge-Key` | Trung bình (lộ bí mật vào log) | Bộ lọc log `request>headers>X-Edge-Key delete` |
| M4 | Không có chứng chỉ ⇒ placeholder Caddy tới Core như một dấu vân tay "lạ" | Thấp (thông báo sai) | Core chỉ nhận 64 ký tự hex |
| M5 | Kiểm tra proxy tin cậy xét IP trong `X-Forwarded-For` (do uvicorn ghi đè) thay vì kết nối trực tiếp | Cao (production: Edge bị từ chối; "chữa" bằng cách thêm mạng Edge ⇒ giả mạo được header) | `TrustedProxyMiddleware`, tắt `proxy_headers` của uvicorn; test cả hai chiều |
