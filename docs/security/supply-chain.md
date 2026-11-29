# Chuỗi cung ứng phần mềm — image, SBOM, quét lỗ hổng, ký số (P6.2)

> Mục tiêu: bên vận hành (trường, hội đồng thi) **kiểm chứng được** thứ họ chạy đúng là bản ARGUS phát hành,
> biết rõ bên trong có gì, và không chạy thành phần có lỗ hổng đã có bản vá.

## 1. Kết quả (23/11/2026, phiên bản 0.1.0)

| Thành phần | Dạng phát hành | SBOM | Quét lỗ hổng (Trivy) | Ký |
|---|---|---|---|---|
| Core API | Image `argus/api` — Python 3.12, Debian 13 slim, 1,33 GB | CycloneDX 1.6 + SPDX, 166 thành phần (Debian + PyPI) | **0 CRITICAL · 0 lỗ hổng có bản sửa · 0 bí mật**. Còn 50 HIGH / 74 MEDIUM ở gói Debian **chưa có bản vá upstream** (mục 5) | cosign + chứng thực SBOM |
| Web Console | Image `argus/web` — Node 24 Alpine 3.24, Next.js standalone, 316 MB | CycloneDX 1.6 + SPDX, 91 thành phần | **0 lỗ hổng** · 0 bí mật | cosign + chứng thực SBOM |
| Edge Agent | Gói Python (image Edge: P7.1) | CycloneDX 1.6, 55 gói PyPI + thư viện nhị phân | **0 lỗ hổng** | cosign `sign-blob` (bundle) |
| Dockerfile | `apps/api/Dockerfile`, `apps/web/Dockerfile` | — | Trivy misconfig: 28/28 kiểm tra đạt mỗi tệp | — |

Xác minh chữ ký và chứng thực: **đạt** cho cả hai image và SBOM Edge. Kiểm thử giả mạo: 3/3 bị từ chối (mục 4.3).

## 2. Gia cố image

| Biện pháp | Core API | Web |
|---|---|---|
| Image nền ghim theo digest (`python:3.12-slim-trixie@sha256:…`, `node:24-alpine@sha256:…`, `uv:0.13.9@sha256:…`) | ✓ | ✓ |
| Phụ thuộc cài đúng lockfile (`uv sync --frozen`, `pnpm install --frozen-lockfile`) ⇒ build tái lập, khớp SBOM | ✓ | ✓ |
| Build nhiều tầng: công cụ build không vào image chạy | ✓ | ✓ |
| Chạy người dùng không đặc quyền (`argus` uid 10001 / `node`), mã thuộc root — tiến trình không ghi được | ✓ | ✓ |
| Gỡ trình quản lý gói lúc chạy (pip / npm, npx, corepack, yarn) | ✓ | ✓ |
| Bỏ mọi bit setuid/setgid (kiểm tra: 0 tệp) | ✓ | ✓ |
| Vá gói hệ điều hành đã có bản sửa lúc build (`apt-get upgrade` / `apk upgrade`) | ✓ | ✓ |
| `.dockerignore` dạng **danh sách cho phép** — `.env`, `var/` (PKI, khóa ký), `models/`, dữ liệu không lọt vào ngữ cảnh build | ✓ | ✓ |
| `HEALTHCHECK`; nhãn OCI (title, version) | ✓ | ✓ |
| Cấu hình "fail-closed": `ARGUS_ENV=prod` thiếu `ARGUS_KEK_B64`/`ARGUS_SIGNING_KEY_B64`… ⇒ từ chối khởi động | ✓ | — |

Khi chạy (Compose P7.1) nên thêm: `security_opt: [no-new-privileges:true]`, `read_only: true` + `tmpfs` cho thư
mục tạm, `cap_drop: [ALL]`.

## 3. Quy trình — `scripts/supply-chain.sh`

```powershell
docker build -f apps/api/Dockerfile -t localhost/argus/api:2.0.0 .
docker build -t localhost/argus/web:2.0.0 --build-arg ARGUS_CORE_URL=http://api:8000 apps/web
bash scripts/supply-chain.sh all      # hoặc từng bước: sbom | scan | sign | verify
```

| Bước | Công cụ (chạy trong container, ghim digest) | Đầu ra (`var/supply-chain/`, không commit) |
|---|---|---|
| `sbom` | Syft 1.18.1 | `api|web.cdx.json`, `api|web.spdx.json`, `edge.cdx.json` |
| `scan` | Trivy 0.58.1 (CVE + bí mật trong image; gói Python Edge; cấu hình Dockerfile) | `trivy-*.json` (đầy đủ mọi mức), `trivy-*-gate.txt` |
| `sign` | cosign 2.4.1 + registry cục bộ `registry:2.8.3` | chữ ký + chứng thực SBOM trong registry; `edge.cdx.json.bundle` |
| `verify` | cosign | `verify-*.json` |

**Cổng chặn phát hành** (`scan` trả mã lỗi ⇒ CI dừng): mọi CVE **CRITICAL/HIGH đã có bản sửa**, mọi bí mật trong
image, mọi cấu hình Dockerfile sai mức HIGH trở lên. CVE chưa có bản vá vẫn được ghi đủ trong JSON để theo dõi —
không chặn, vì không có hành động khắc phục nào ngoài chờ upstream (mục 5). Dương tính giả chỉ được bỏ qua qua
`infra/security/trivy-secret.yaml`, có lý do.

**Ký ở máy dev**: cặp khóa cosign sinh tại `var/signing/` (khóa riêng mã hóa bằng mật khẩu ngẫu nhiên, không commit),
**không** ghi lên Rekor công khai (`--tlog-upload=false`) — chỉ để kiểm chứng quy trình.

**Ký bản phát hành** — `.github/workflows/release.yml` (chạy khi đẩy tag `v*`): cùng script `sbom` + `scan` (cổng
chặn) → đẩy GHCR → `cosign sign` **keyless** (OIDC của GitHub Actions → chứng chỉ Fulcio ngắn hạn, ghi Rekor) →
`cosign attest --type cyclonedx` → `sign-blob` SBOM Edge → lưu SBOM/báo cáo làm artifact 90 ngày. Không có khóa
riêng dài hạn nào phải cất giữ. Action ghim theo SHA commit; quyền tối thiểu (`id-token: write` chỉ ở job ký).
Đã kiểm bằng actionlint 1.7.4 và ShellCheck 0.10 (0 cảnh báo). Repo chưa có remote nên workflow chưa chạy thật.

## 4. Xác minh

### 4.1 Bản phát hành chính thức (keyless)

```powershell
cosign verify ghcr.io/<chủ-sở-hữu>/argus-api@sha256:<digest> --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity-regexp "^https://github.com/<chủ-sở-hữu>/<repo>/.github/workflows/release.yml@refs/tags/v"
cosign verify-attestation --type cyclonedx ghcr.io/<chủ-sở-hữu>/argus-api@sha256:<digest> --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity-regexp "^https://github.com/<chủ-sở-hữu>/<repo>/.github/workflows/release.yml@refs/tags/v"
```

Luôn triển khai theo **digest** đã xác minh (không theo tag). Khi lên Kubernetes có thể ép buộc bằng Sigstore
policy-controller hoặc Kyverno `verifyImages`.

### 4.2 Bản dev

```powershell
bash scripts/supply-chain.sh verify
```

### 4.3 Kiểm thử giả mạo

| Kịch bản | Kết quả |
|---|---|
| Xác minh bằng khóa công khai khác | ✓ từ chối — `no matching signatures: invalid signature` |
| Image bị sửa (thêm 1 nhãn ⇒ digest khác), đẩy vào cùng repo | ✓ từ chối — `no signatures found` |
| SBOM Edge bị sửa 1 byte | ✓ từ chối — `invalid signature when validating ASN.1 encoded signature` |

## 5. CVE còn lại trong image Core API (chưa có bản vá upstream)

50 phát hiện HIGH = **12 CVE duy nhất** nằm ở gói hệ điều hành Debian 13; tại ngày quét Debian chưa phát hành bản
sửa (`affected`/`fix_deferred`). Đánh giá khả năng bị khai thác trong ngữ cảnh ARGUS:

| Gói nguồn (số gói nhị phân) | CVE | Nội dung | Khả năng chạm tới trong ARGUS |
|---|---|---|---|
| util-linux (9: mount, login, libmount1, libblkid1, libuuid1…) | CVE-2026-76642, -78408, -78409, -78410 | Hook/bind mount, `nsenter --join-cgroup` | Không: ứng dụng không gọi mount/nsenter; không còn setuid; chạy uid 10001 |
| sqlite (libsqlite3-0) | CVE-2026-119373, -119374, -119379 | FTS5, session changeset | Không: Core dùng PostgreSQL, mã Core không dùng SQLite |
| ncurses (4) | CVE-2025-69720 | Tràn bộ đệm xử lý terminal | Không: dịch vụ không có TTY, không dùng curses/readline |
| openssl (3) | CVE-2026-124709 | Rò bộ nhớ khi xử lý luồng QUIC | Không: không dùng QUIC (uvicorn HTTP/1.1; TLS ra ngoài qua TCP); `cryptography` dùng OpenSSL đóng gói riêng |
| systemd (libsystemd0, libudev1) | CVE-2026-16742 | systemd-homed leo quyền | Không: không chạy systemd/homed trong container |
| acl (libacl1) | CVE-2026-54369 | Duyệt symlink khi thao tác ACL | Không: ứng dụng không thao tác ACL |
| perl (perl-base) | CVE-2026-9538 | Archive::Tar DoS | Không: không chạy Perl |

Hành động: build lại image định kỳ (đề xuất hằng tuần) và khi Debian phát hành bản vá — cổng chặn tự bắt buộc ngay
khi một CVE trong số này có bản sửa. Ở P7.1 đánh giá image nền tối giản hơn (distroless/chiseled) để bỏ hẳn các gói
này (lưu ý: Core cần Python 3.12).

## 6. Hạn chế, việc tiếp theo

- Chưa có **chứng thực nguồn gốc build (SLSA provenance)** — thêm khi CI chạy thật (`actions/attest-build-provenance`
  hoặc buildx `--provenance=mode=max` + ký), hướng tới SLSA Build L2/L3.
- Công cụ quét ghim ở bản đã ổn định (Trivy 0.58.1, Syft 1.18.1, cosign 2.4.1); cơ sở dữ liệu lỗ hổng cập nhật mỗi lần
  chạy. Nâng phiên bản công cụ phải kèm xác minh chữ ký bản phát hành của chính công cụ.
- Image Edge (CUDA/DirectML) và bộ cài on-prem ký số: P7.1. SBOM Edge hiện lập từ môi trường đã cài; Python của Edge
  trên Windows mang thư viện nhị phân riêng (vd SQLite) — sẽ được quét khi Edge có image.
- Image API lớn (opencv, ortools, scipy) — cân nhắc tách worker/tối ưu hóa khỏi API ở P7.
