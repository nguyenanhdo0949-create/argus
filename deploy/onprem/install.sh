#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════
#  ARGUS on-prem — trình cài đặt cho máy chủ Linux (Docker Engine ≥ 25 + Compose v2 ≥ 2.24)
#
#    ./install.sh              hỏi từng bước
#    ./install.sh --help       các tùy chọn để chạy không hỏi (tự động hóa)
#
#  Các bước: kiểm tra điều kiện → chuẩn bị image (build / pull / load) → sinh .env (MỘT lần) → mô hình khuôn
#  mặt → khởi động stack → quản trị viên đầu tiên → kiểm tra → xuất root CA cho máy giám thị và Edge.
#  Chạy lại an toàn: .env đã có không bao giờ bị ghi đè (ghi đè = đổi KEK = mất dữ liệu đã mã hóa).
#  Tài liệu: docs/install/onprem.md
# ═══════════════════════════════════════════════════════════
set -euo pipefail
cd "$(dirname "$0")"
START=$(date +%s)

VERSION="2.0.0"
PREFIX="localhost/argus"
DOMAIN=""
TLS="internal"
LAN_HOSTS=()
ORG_CODE=""
ORG_NAME=""
ADMIN_USER="admin"
ADMIN_NAME="Quản trị hệ thống"
IMAGES="auto"      # auto | build | pull | load:<tệp .tar>
MODELS="download"  # download | skip | <thư mục chứa mô hình>
ASSUME_YES=0
ENV_ARGS=()

usage() {
  cat <<'EOF'
Cách dùng: ./install.sh [tùy chọn]

  --domain TÊN            tên miền hoặc IP người dùng gõ vào trình duyệt (vd argus.truong.edu.vn)
  --tls CHẾ_ĐỘ            internal (mặc định) | email nhận chứng chỉ ACME | "/certs/cert.pem /certs/key.pem"
  --lan-ip IP             IP LAN của máy chủ cho WebRTC (lặp lại được; mặc định tự dò)
  --org-code MÃ           mã tổ chức, vd THPT-NGUYEN-DU
  --org-name TÊN          tên tổ chức
  --admin TÊN_ĐĂNG_NHẬP   tài khoản quản trị đầu tiên (mặc định admin)
  --admin-name HỌ_TÊN     họ tên hiển thị
  --images CÁCH           auto | build (từ mã nguồn) | pull (registry) | load:<tệp.tar> (gói offline)
  --image-prefix TIỀN_TỐ  vd ghcr.io/<tổ-chức>/argus (mặc định localhost/argus — image tự build)
  --version PHIÊN_BẢN     mặc định 2.0.0
  --models NGUỒN          download (mặc định) | skip | <thư mục chứa mô hình> (gói offline)
  --https-port, --http-port, --edge-port, --s3-port, --rtsp-port, --webrtc-udp-port, --subnet, --api-workers
  --project TÊN           tên dự án compose (mặc định argus)
  -y, --yes               không hỏi; dùng giá trị đã truyền / mặc định
EOF
}

die() { echo "✗ $*" >&2; exit 1; }
step() { printf '\n\033[1m▶ %s\033[0m\n' "$*"; }
ok() { echo "  ✓ $*"; }
warn() { echo "  ! $*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN="$2"; shift 2 ;;
    --tls) TLS="$2"; shift 2 ;;
    --lan-ip) LAN_HOSTS+=("$2"); shift 2 ;;
    --org-code) ORG_CODE="$2"; shift 2 ;;
    --org-name) ORG_NAME="$2"; shift 2 ;;
    --admin) ADMIN_USER="$2"; shift 2 ;;
    --admin-name) ADMIN_NAME="$2"; shift 2 ;;
    --images) IMAGES="$2"; shift 2 ;;
    --image-prefix) PREFIX="$2"; shift 2 ;;
    --version) VERSION="$2"; shift 2 ;;
    --models) MODELS="$2"; shift 2 ;;
    --http-port|--https-port|--edge-port|--s3-port|--rtsp-port|--webrtc-udp-port|--subnet|--api-workers|--project)
      ENV_ARGS+=("$1" "$2"); shift 2 ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "Tùy chọn không hợp lệ: $1" ;;
  esac
done

ask() {  # ask BIẾN "Câu hỏi" "mặc định"
  local __var=$1 __q=$2 __def=${3:-} __ans
  if [ "$ASSUME_YES" = 1 ]; then printf -v "$__var" '%s' "${!__var:-$__def}"; return; fi
  [ -n "${!__var:-}" ] && __def=${!__var}
  read -r -p "  $__q${__def:+ [$__def]}: " __ans || true
  printf -v "$__var" '%s' "${__ans:-$__def}"
}

env_get() { sed -n "s/^$1=//p" .env | head -n1 | sed 's/^"\(.*\)"$/\1/'; }
compose() { docker compose "$@"; }

# ── 1. Điều kiện ────────────────────────────────────────────
step "Kiểm tra điều kiện"
command -v docker >/dev/null || die "Chưa cài Docker Engine — https://docs.docker.com/engine/install/"
docker info >/dev/null 2>&1 || die "Không kết nối được Docker daemon (chạy bằng sudo hoặc thêm người dùng vào nhóm docker)"
ENGINE=$(docker version --format '{{.Server.Version}}' 2>/dev/null || echo 0)
[ "${ENGINE%%.*}" -ge 25 ] 2>/dev/null || die "Cần Docker Engine ≥ 25 (đang có $ENGINE)"
CV=$(docker compose version --short 2>/dev/null || echo 0)
CV_MAJOR=${CV%%.*}; CV_MINOR=$(echo "$CV" | cut -d. -f2)
if [ "${CV_MAJOR:-0}" -lt 2 ] || { [ "$CV_MAJOR" -eq 2 ] && [ "${CV_MINOR:-0}" -lt 24 ]; }; then
  die "Cần Docker Compose v2 ≥ 2.24 (đang có $CV)"
fi
ok "Docker Engine $ENGINE, Compose $CV"
MEM_GB=$(awk '/MemTotal/ {printf "%d", $2/1048576}' /proc/meminfo 2>/dev/null || echo 0)
if [ "$MEM_GB" -lt 4 ]; then die "Cần tối thiểu 4 GB RAM (khuyến nghị 8 GB), máy có ${MEM_GB} GB"; fi
[ "$MEM_GB" -lt 8 ] && warn "RAM ${MEM_GB} GB — khuyến nghị ≥ 8 GB cho kỳ thi nhiều phòng" || ok "RAM ${MEM_GB} GB"
ROOT_DIR=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)
FREE_GB=$(df -Pk "$ROOT_DIR" 2>/dev/null | awk 'NR==2 {printf "%d", $4/1048576}' || echo 0)
[ "${FREE_GB:-0}" -lt 20 ] && warn "Còn ${FREE_GB} GB trống ở $ROOT_DIR — khuyến nghị ≥ 20 GB (+ dung lượng bằng chứng)" || ok "Đĩa trống ${FREE_GB} GB"
[ "$(uname -m)" = "x86_64" ] || [ "$(uname -m)" = "aarch64" ] || warn "Kiến trúc $(uname -m) chưa được kiểm thử"

FIRST_INSTALL=1
[ -f .env ] && FIRST_INSTALL=0
if [ "$FIRST_INSTALL" = 1 ] && command -v ss >/dev/null; then
  for p in 80 443 8443 9443 8554; do
    if ss -Hltn "sport = :$p" 2>/dev/null | grep -q .; then warn "Cổng TCP $p đang bị chiếm — giải phóng hoặc đổi bằng --http-port/--https-port/--edge-port/--s3-port/--rtsp-port"; fi
  done
fi

# ── 2. Thông tin bản cài ────────────────────────────────────
if [ "$FIRST_INSTALL" = 1 ]; then
  step "Thông tin bản cài"
  GUESS=$(hostname -f 2>/dev/null || hostname)
  ask DOMAIN "Tên miền hoặc IP để truy cập ARGUS" "$GUESS"
  [ -n "$DOMAIN" ] || die "Thiếu --domain"
  ask TLS "Chứng chỉ TLS (internal | email ACME | \"/certs/cert.pem /certs/key.pem\")" "$TLS"
  if [ ${#LAN_HOSTS[@]} -eq 0 ] && command -v ip >/dev/null; then
    # IPv4 của card mạng thật (bỏ cầu nối Docker, ảo hóa, VPN)
    read -r -a LAN_HOSTS <<<"$(ip -4 -o addr show scope global 2>/dev/null \
      | awk '$2 !~ /^(docker|br-|veth|virbr|cni|flannel|tun|wg|tailscale)/ {split($4, a, "/"); print a[1]}' \
      | head -n3 | tr '\n' ' ')" || true
  fi
  ok "IP LAN quảng bá cho WebRTC: ${LAN_HOSTS[*]:-(không có — chỉ dùng tên miền)}"
else
  step "Đã có .env — giữ nguyên cấu hình và khóa của bản cài này"
  VERSION=$(env_get ARGUS_VERSION); PREFIX=$(env_get ARGUS_IMAGE_PREFIX); DOMAIN=$(env_get ARGUS_DOMAIN); TLS=$(env_get ARGUS_TLS)
  ok "ARGUS $VERSION · $DOMAIN"
fi
API_IMG="$PREFIX/api:$VERSION"
WEB_IMG="$PREFIX/web:$VERSION"

# ── 3. Image ────────────────────────────────────────────────
step "Chuẩn bị image ($IMAGES)"
if [ "$IMAGES" = auto ]; then
  if docker image inspect "$API_IMG" >/dev/null 2>&1 && docker image inspect "$WEB_IMG" >/dev/null 2>&1; then IMAGES=present
  elif [ -f ../../apps/api/Dockerfile ]; then IMAGES=build
  else IMAGES=pull; fi
fi
case "$IMAGES" in
  present) ok "Đã có $API_IMG và $WEB_IMG" ;;
  build)
    docker build -f ../../apps/api/Dockerfile --build-arg VERSION="$VERSION" -t "$API_IMG" ../..
    docker build --build-arg VERSION="$VERSION" --build-arg ARGUS_CORE_URL=http://api:8000 -t "$WEB_IMG" ../../apps/web
    ok "Đã build từ mã nguồn" ;;
  pull) docker pull "$API_IMG"; docker pull "$WEB_IMG"; ok "Đã tải từ registry" ;;
  load:*) f=${IMAGES#load:}; [ -f "$f" ] || die "Không thấy $f"; docker load -i "$f"; ok "Đã nạp gói offline $f" ;;
  *) die "--images không hợp lệ: $IMAGES" ;;
esac
# ── 4. .env (một lần) ───────────────────────────────────────
if [ "$FIRST_INSTALL" = 1 ]; then
  step "Sinh cấu hình và khóa (.env)"
  args=(setup env --domain "$DOMAIN" --tls "$TLS" --version "$VERSION" --image-prefix "$PREFIX")
  for h in "${LAN_HOSTS[@]}"; do args+=(--lan-host "$h"); done
  args+=("${ENV_ARGS[@]}")
  ( umask 077; docker run --rm "$API_IMG" "${args[@]}" > .env.tmp ) || { rm -f .env.tmp; die "Không sinh được .env"; }
  mv .env.tmp .env && chmod 600 .env
  ok ".env (chmod 600) — SAO LƯU tệp này tách biệt khỏi dữ liệu: mất KEK = mất dữ liệu mã hóa"
fi
# Image hạ tầng (PostgreSQL, Valkey, NATS, SeaweedFS, MediaMTX, Caddy) ghim theo digest trong compose.yml
compose pull --quiet --ignore-buildable --policy missing

# ── 5. Mô hình khuôn mặt ────────────────────────────────────
step "Mô hình khuôn mặt (xác minh danh tính, làm mờ khi xuất bằng chứng)"
case "$MODELS" in
  skip) warn "Bỏ qua — chạy sau: docker compose run --rm --no-deps setup setup models" ;;
  download) compose run --rm --no-deps -T setup setup models ;;
  *) [ -d "$MODELS" ] || die "Không thấy thư mục $MODELS"
     compose run --rm --no-deps -T -v "$(cd "$MODELS" && pwd):/import:ro" setup setup models --from /import ;;
esac

# ── 6. Khởi động ────────────────────────────────────────────
step "Khởi động stack (lần đầu: khởi tạo CSDL, migration, CA của Edge)"
compose up -d --wait --wait-timeout 600 || { compose ps; compose logs --tail 40 setup api; die "Stack chưa sẵn sàng"; }
ok "Mọi dịch vụ đã chạy"

# ── 7. Quản trị viên đầu tiên ───────────────────────────────
step "Quản trị viên đầu tiên"
if [ -n "$ORG_CODE" ] || [ "$ASSUME_YES" = 0 ]; then
  ask ORG_CODE "Mã tổ chức (IN HOA, vd THPT-NGUYEN-DU)" ""
  ask ORG_NAME "Tên tổ chức" ""
  ask ADMIN_USER "Tên đăng nhập quản trị" "$ADMIN_USER"
  if [ -n "$ORG_CODE" ] && [ -n "$ORG_NAME" ]; then
    set +e
    compose exec -T api argus setup admin --org-code "$ORG_CODE" --org-name "$ORG_NAME" --username "$ADMIN_USER" --full-name "$ADMIN_NAME"
    rc=$?
    set -e
    [ $rc -eq 0 ] || warn "Không tạo được (đã có tài khoản này?) — khôi phục: docker compose exec api argus setup admin --help"
  else
    warn "Bỏ qua — tạo sau: docker compose exec api argus setup admin --org-code … --org-name …"
  fi
fi

# ── 8. Kiểm tra ─────────────────────────────────────────────
step "Kiểm tra sau cài đặt"
compose exec -T api argus setup check || warn "Có mục chưa đạt — xem chi tiết ở trên"

# ── 9. Root CA ──────────────────────────────────────────────
if [ "$TLS" = internal ]; then
  step "Root CA nội bộ (cài vào máy giám thị/kiosk và cấu hình cho Edge)"
  for _ in $(seq 1 30); do
    compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./argus-root-ca.crt >/dev/null 2>&1 && break
    sleep 1
  done
  if [ -f argus-root-ca.crt ]; then
    ok "argus-root-ca.crt"
    command -v openssl >/dev/null && openssl x509 -in argus-root-ca.crt -noout -fingerprint -sha256 | sed 's/^/    /'
  else
    warn "Chưa lấy được root CA — thử lại: docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ."
  fi
fi

URL=$(env_get ARGUS_PUBLIC_URL)
step "Hoàn tất sau $(( $(date +%s) - START )) giây"
cat <<EOF
  Console:      $URL
  Edge (mTLS):  $(env_get ARGUS_EDGE_URL)
  Tường lửa:    mở TCP $(env_get ARGUS_HTTP_PORT),$(env_get ARGUS_HTTPS_PORT),$(env_get ARGUS_EDGE_PORT),$(env_get ARGUS_S3_PORT),$(env_get ARGUS_RTSP_PORT) và UDP $(env_get ARGUS_WEBRTC_UDP_PORT) cho LAN điểm thi
  Tiếp theo:    đăng nhập bằng mật khẩu tạm → đổi mật khẩu → cài xác thực hai lớp → tạo điểm thi, phòng, Edge
  Vận hành:     docker compose ps | logs -f api | down (giữ dữ liệu) — sao lưu: docs/ops/backup-restore.md
EOF
