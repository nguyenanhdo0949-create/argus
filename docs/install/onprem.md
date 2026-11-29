# Cài máy chủ ARGUS (on-prem)

Bản cài on-prem là một stack Docker Compose (`deploy/onprem/`) và một trình cài đặt hỏi–đáp. Người cài không cần
biết Python hay PostgreSQL: trình cài tự sinh mọi bí mật, khởi tạo cơ sở dữ liệu, tạo quản trị viên đầu tiên và tự
kiểm tra. **Thời gian đo được trên máy sạch: dưới 6 phút** (mục [Thời gian cài đặt](#thoi-gian-cai-at)).

```mermaid
flowchart LR
  subgraph lan["LAN điểm thi"]
    B[Trình duyệt / kiosk / điện thoại giám thị]
    E[Máy Edge + camera]
  end
  subgraph core["Máy chủ Core — Docker Compose"]
    C[Caddy<br/>TLS · mTLS]
    W[Web Console]
    A[API ×4 worker]
    K[Worker nền]
    M[MediaMTX]
    subgraph net["Mạng nội bộ (không ra Internet)"]
      P[(PostgreSQL<br/>RLS)]
      V[(Valkey)]
      N[(NATS)]
      S[(Kho bằng chứng S3)]
    end
  end
  B -- ":443" --> C
  B -- ":9443 URL ký" --> C
  E -- ":8443 mTLS" --> C
  E -- ":8554 RTSP" --> M
  C --> W & A
  C -- "/media (WHEP)" --> M
  C --> S
  M -- "hook xác thực" --> A
  A & K --> P & V & N & S
```

## 1. Chuẩn bị máy chủ

1. Máy đạt [yêu cầu](requirements.md); đặt IP tĩnh, đồng bộ giờ (NTP), khai báo tên miền nội bộ trỏ về máy (nếu có).
2. Cài Docker theo hướng dẫn chính thức: Linux — [Docker Engine](https://docs.docker.com/engine/install/) (gói
   `docker-ce`, `docker-compose-plugin`); Windows — [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
   (WSL2, cấp ≥ 8 GB RAM trong *Settings → Resources*).
3. Kiểm tra:

```bash
docker version --format '{{.Server.Version}}'   # ≥ 25
docker compose version --short                    # ≥ 2.24
```

## 2. Lấy bộ cài

```bash
git clone <địa chỉ kho mã ARGUS> argus && cd argus/deploy/onprem
```

Hoặc giải nén gói phát hành `argus-onprem-2.0.0` (cùng cấu trúc thư mục). Máy không có Internet: dùng gói offline
(image đã `docker save` + mô hình) — tùy chọn `--images load:<tệp.tar>` và `--models <thư mục>` bên dưới.

## 3. Chạy trình cài đặt

=== "Linux"

    ```bash
    ./install.sh
    ```

=== "Windows (PowerShell quản trị)"

    ```powershell
    .\install.ps1
    ```

Trình cài hỏi: tên miền/IP truy cập, chế độ chứng chỉ, mã và tên tổ chức, tên đăng nhập quản trị. Chạy không hỏi
(tự động hóa, CI):

```bash
./install.sh --domain argus.truong.edu.vn --org-code THPT-ND --org-name "Trường THPT Nguyễn Du" --yes
```

```powershell
.\install.ps1 -Domain argus.truong.edu.vn -OrgCode THPT-ND -OrgName "Trường THPT Nguyễn Du" -Yes
```

Trình cài làm lần lượt:

| Bước | Việc | Ghi chú |
|---|---|---|
| Kiểm tra | Docker ≥ 25, Compose ≥ 2.24, RAM, đĩa, cổng trống | dừng sớm với hướng dẫn cụ thể nếu thiếu |
| Image | `auto`: dùng image có sẵn → build từ mã nguồn → tải từ registry | `--images build|pull|load:<tệp>` |
| `.env` | `argus setup env`: sinh **mọi** mật khẩu dịch vụ, khóa JWT, KEK (AES-256), khóa ký Ed25519, bí mật hook media bằng CSPRNG | chỉ quản trị đọc được; **không bao giờ ghi đè** .env đã có |
| Mô hình | `argus setup models`: tải mô hình khuôn mặt từ nguồn chính thức, kiểm SHA-256 ghim sẵn | `--models <thư mục>` cho gói offline |
| Khởi động | `docker compose up -d --wait`; dịch vụ `setup` chạy `argus setup init`: chờ CSDL → migration → CA của Edge → bucket | api/worker chỉ chạy sau khi `setup` thành công |
| Quản trị viên | `argus setup admin`: tạo tổ chức + tài khoản quản trị với **mật khẩu tạm in ra một lần** | không có tài khoản mặc định |
| Kiểm tra | `argus setup check`: 15 mục — prod, cookie Secure, MFA bắt buộc, mTLS, RLS, kết nối, khóa, mô hình | mã thoát ≠ 0 nếu có mục bắt buộc chưa đạt |
| Root CA | xuất `argus-root-ca.crt` (chế độ `internal`) kèm dấu vân tay SHA-256 | phát cho máy giám thị và Edge |

!!! danger "Sao lưu `.env` ngay sau khi cài"
    `.env` chứa **KEK** — khóa mã hóa họ tên, số CCCD, mẫu khuôn mặt và khóa CA của Edge. Mất KEK là mất vĩnh viễn
    các dữ liệu đó, kể cả khi còn bản sao CSDL. Lưu bản sao `.env` **tách biệt** với bản sao dữ liệu (két, KMS, hai
    người giữ). Không gửi qua email/chat, không commit.

## 4. Đăng nhập lần đầu

1. Cài `argus-root-ca.crt` vào kho tin cậy của máy sẽ mở Console (chế độ `internal`):

    === "Windows"
        ```powershell
        Import-Certificate -FilePath argus-root-ca.crt -CertStoreLocation Cert:\LocalMachine\Root
        ```
    === "macOS"
        ```bash
        sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain argus-root-ca.crt
        ```
    === "Ubuntu"
        ```bash
        sudo cp argus-root-ca.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates
        ```
    === "Android / iOS"
        Gửi tệp qua kênh nội bộ → *Cài đặt → Bảo mật → Cài chứng chỉ CA* (Android) hoặc *Cài đặt → Cài đặt chung →
        VPN & Quản lý thiết bị* rồi bật tin cậy đầy đủ ở *Giới thiệu → Cài đặt tin cậy chứng nhận* (iOS).

    Đối chiếu dấu vân tay SHA-256 với dòng trình cài in ra trước khi tin cậy.

2. Mở địa chỉ Console, đăng nhập bằng mã tổ chức, tên quản trị và **mật khẩu tạm**.
3. Hệ thống bắt buộc **đổi mật khẩu**, sau đó bắt buộc **cài xác thực hai lớp** (ứng dụng TOTP: Google
   Authenticator, Microsoft Authenticator, 2FAS…) với mọi vai trò đặc quyền. Trước khi xong hai bước này, phiên bị hạn
   chế — không xem được dữ liệu nào.
4. Tiếp tục theo [Hướng dẫn quản trị](../guides/admin.md): người dùng, điểm thi, phòng, camera, Edge.

## 5. Nghiệm thu sau cài đặt (khuyến nghị)

Bộ nghiệm thu tự động chạy 30 bước trên bản cài thật: TLS, chuyển hướng HTTPS, CSP; đăng nhập bằng mật khẩu tạm →
phiên hạn chế → đổi mật khẩu → bắt buộc MFA → đăng nhập hai lớp; tạo điểm thi/phòng/camera/Edge; kích hoạt Edge qua
mTLS; từ chối Edge thiếu chứng chỉ hoặc chứng chỉ do CA lạ ký; chặn API Edge ở cổng 443; MediaMTX nhận luồng bằng
khóa Edge và từ chối khóa sai; tải lên/tải về qua URL ký ở cổng 9443 và từ chối URL bị sửa.

```powershell
$env:ARGUS_E2E_PASSWORD = "<mật khẩu tạm>"   # không truyền qua dòng lệnh
apps\edge-agent\.venv\Scripts\python tests\e2e\onprem_acceptance.py --url https://argus.truong.edu.vn `
    --ca deploy\onprem\argus-root-ca.crt --org THPT-ND --user admin --compose-dir deploy\onprem
```

!!! note
    Bộ nghiệm thu đổi mật khẩu và bật MFA cho tài khoản dùng để chạy — chỉ chạy trên bản cài mới, sau đó cấp lại mật
    khẩu bằng `docker compose exec api argus setup admin … --reset-password --reset-mfa`.

## Chế độ chứng chỉ

| `ARGUS_TLS` | Khi nào dùng | Máy khách cần |
|---|---|---|
| `internal` | LAN nội bộ, không có Internet (mặc định) | cài `argus-root-ca.crt`; Edge: `-ServerCa` |
| `quantri@truong.edu.vn` | tên miền công khai trỏ về máy chủ, mở cổng 80/443 từ Internet | không cần gì |
| `"/certs/fullchain.pem /certs/privkey.pem"` | đơn vị có CA riêng/chứng chỉ thương mại | tin CA của đơn vị |

Đổi chế độ: sửa `ARGUS_TLS` trong `.env` rồi `docker compose up -d caddy`.

## Vận hành hằng ngày

```bash
docker compose ps                         # trạng thái, sức khỏe từng dịch vụ
docker compose logs -f api                # nhật ký JSON (không chứa mật khẩu, khóa Edge, chữ ký URL)
docker compose exec api argus setup check # kiểm tra cấu hình bất kỳ lúc nào
docker compose restart api worker
docker compose down                       # dừng, GIỮ dữ liệu
```

!!! warning
    `docker compose down -v` **xóa toàn bộ dữ liệu** (CSDL, bằng chứng, CA của Edge). Chỉ dùng khi gỡ hẳn bản cài,
    sau khi đã sao lưu.

**Nâng cấp**: sao lưu ([Sao lưu và khôi phục](../ops/backup-restore.md)) → đổi `ARGUS_VERSION` trong `.env` → lấy image
mới (`./install.sh --images pull` hoặc build) → `docker compose up -d --wait`. Dịch vụ `setup` chạy migration trước
khi API khởi động; nếu migration lỗi, API cũ không bị thay.

**Quên mật khẩu / mất thiết bị MFA của quản trị viên** (cần quyền trên máy chủ, có ghi kiểm toán):

```bash
docker compose exec api argus setup admin --org-code THPT-ND --org-name "Trường THPT Nguyễn Du" \
    --username admin --reset-password --reset-mfa
```

## Bảo mật của bản cài

- Không có tài khoản mặc định; quản trị viên đầu tiên chỉ tạo được bằng lệnh trên máy chủ — không có trang "cài
  đặt lần đầu" trên web (trang như vậy ai vào trước sẽ làm chủ).
- Core từ chối khởi động ở chế độ production nếu thiếu khóa, dùng mật khẩu mặc định của môi trường dev, tắt cookie
  Secure hoặc thiếu bí mật hook media.
- PostgreSQL, Valkey, NATS, kho đối tượng nằm trên mạng Docker `internal` — không có đường ra Internet, không mở cổng
  ra máy chủ. Ứng dụng dùng vai trò CSDL bị Row-Level Security ràng buộc (kiểm bằng `setup check`).
- Container ứng dụng chạy người dùng không đặc quyền, hệ thống tệp chỉ đọc, bỏ mọi capability, `no-new-privileges`;
  image bên thứ ba ghim theo digest.
- Core chỉ tin header chuyển tiếp và dấu vân tay mTLS từ đúng IP cố định của Caddy. API của Edge chỉ mở ở cổng 8443
  (chứng chỉ client bắt buộc); cổng 443 trả 404 cho mọi đường dẫn `/api/v1/edge/*`.
- Kho bằng chứng chỉ nhận yêu cầu có chữ ký SigV4 hợp lệ, còn hạn (mặc định 5 phút), đúng phương thức GET/HEAD/PUT.

Chi tiết: [Mô hình mối đe dọa](../security/threat-model.md), [mTLS](../security/mtls.md),
[Chuỗi cung ứng](../security/supply-chain.md).

## Thời gian cài đặt

Đo 29/11/2026 trên laptop i7-13620H, Docker Desktop (WSL2), bản sao mã nguồn mới, **không dùng bộ đệm build**
(BuildKit riêng: tải lại image nền, mọi gói PyPI/npm):

| Giai đoạn | Thời gian |
|---|---:|
| Build image Core API + Web từ mã nguồn, không cache | 142 s (API 96 s, Web 46 s) |
| Tải image hạ tầng ghim digest (PostgreSQL, Valkey, NATS, SeaweedFS, MediaMTX, Caddy — 476 MB nén) | ~1,5 phút ở 50 Mbit/s (ước tính theo kích thước; đã có sẵn khi đo) |
| Trình cài đặt: `.env`, tải mô hình khuôn mặt, khởi động, migration, CA Edge, quản trị viên, 15 mục kiểm tra, root CA | **34 s** |
| Nghiệm thu tự động 30 bước | 34 s, **30/30 đạt** |
| Cài Edge Windows (bộ đệm trống, tải 654 MB gói Python + Python 3.12) → kích hoạt mTLS → `doctor` | 26 s |

Tổng thời gian máy ≈ 6 phút (đường mạng nhanh). Cộng thời gian cài Docker (5–10 phút, chưa đo trên máy sạch) và
thao tác của người cài, một bản cài mới hoàn tất trong khoảng 15–20 phút — dưới mục tiêu 30 phút của kế hoạch.

## Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `required variable … is missing a value` | chạy `docker compose` ngoài thư mục có `.env` | `cd deploy/onprem` |
| Trình duyệt báo chứng chỉ không tin cậy | chưa cài `argus-root-ca.crt` | mục 4 |
| `setup` thoát lỗi "Không giải mã được khóa CA của Edge" | `.env` không khớp dữ liệu (khôi phục nhầm khóa) | khôi phục đúng `.env` của bản cài — **không** sinh lại |
| Xem trực tiếp quay vòng "Đang kết nối" | UDP 8189 bị chặn hoặc thiếu IP LAN trong `ARGUS_WEBRTC_HOSTS` | mở UDP 8189; thêm IP vào `.env`, `docker compose up -d mediamtx` |
| Edge báo `CoreUnavailable` khi kích hoạt | sai cổng (phải là 8443), thiếu `-ServerCa`, lệch giờ | `argus-edge doctor` trên máy Edge |
| Cổng 80/443 đã bị chiếm | IIS/Apache/Nginx có sẵn | dừng dịch vụ đó hoặc cài với `--http-port/--https-port` khác |
