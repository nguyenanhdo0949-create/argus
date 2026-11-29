#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════
#  Chuỗi cung ứng phần mềm ARGUS (P6.2): SBOM → quét lỗ hổng → ký image/artefact → xác minh
#    bash scripts/supply-chain.sh [sbom|scan|sign|verify|all]   (mặc định: all)
#  Yêu cầu: Docker. Công cụ chạy trong container, GHIM theo digest:
#    Syft (SBOM CycloneDX + SPDX) · Trivy (CVE + bí mật trong image, cấu hình Dockerfile) · cosign (ký, chứng thực)
#  Đầu ra: var/supply-chain/ (báo cáo, SBOM)   Khóa ký dev: var/signing/ (KHÔNG commit — var/ bị .gitignore)
#  Ký ở máy dev dùng cặp khóa cosign + registry cục bộ, KHÔNG tải lên Rekor công khai (--tlog-upload=false).
#  Bản phát hành chính thức ký keyless (OIDC) trong CI: .github/workflows/release.yml
# ═══════════════════════════════════════════════════════════
set -euo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash trên Windows: không đổi đường dẫn trong tham số docker

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${ARGUS_VERSION:-2.0.0}"
IMG_PREFIX="${ARGUS_IMAGE_PREFIX:-localhost/argus}"  # tên image cục bộ (deploy/onprem/compose.yml)
OUT="$ROOT/var/supply-chain"
KEYS="$ROOT/var/signing"
IMAGES=(api web)
SYFT="anchore/syft:v1.18.1@sha256:b8c170b8e51bfc4779ec3ef4399942c57290f5ce76a9c3af564c9d00d4946a6b"
TRIVY="aquasec/trivy:0.58.1@sha256:ab70a02200597efa04748f210f793936eb647cbcdb0ea69cc30b226d6f5a22c7"
COSIGN="ghcr.io/sigstore/cosign/cosign:v2.4.1@sha256:b03690aa52bfe94054187142fba24dc54137650682810633901767d8a3e15b31"
REGISTRY_IMG="registry:2.8.3@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373"
NET="argus-sc"
REG_LOCAL="localhost:5000"     # máy chủ Docker đẩy image vào đây
REG_NET="argus-registry:5000"  # công cụ trong container truy cập registry qua mạng $NET
SOCK=(-v /var/run/docker.sock:/var/run/docker.sock)
INSECURE=(--allow-insecure-registry --allow-http-registry) # chỉ cho registry dev qua HTTP
mkdir -p "$OUT" "$KEYS"

log() { printf '\n\033[1m▶ %s\033[0m\n' "$*"; }

sbom() {
  for name in "${IMAGES[@]}"; do
    log "SBOM image $IMG_PREFIX/$name:$VERSION"
    docker run --rm "${SOCK[@]}" -v "$OUT:/out" "$SYFT" "docker:$IMG_PREFIX/$name:$VERSION" -q \
      -o "cyclonedx-json=/out/$name.cdx.json" -o "spdx-json=/out/$name.spdx.json"
  done
  log "SBOM Edge Agent (gói Python đã cài trong môi trường Edge)"
  local sp="$ROOT/apps/edge-agent/.venv/Lib/site-packages"
  [ -d "$sp" ] || sp="$(ls -d "$ROOT"/apps/edge-agent/.venv/lib/python3*/site-packages | head -1)"
  docker run --rm -v "$sp:/src:ro" -v "$OUT:/out" "$SYFT" "dir:/src" -q \
    --source-name argus-edge --source-version "$VERSION" -o "cyclonedx-json=/out/edge.cdx.json"
  for f in "$OUT"/*.cdx.json; do
    printf '  %-18s %5s thành phần\n' "$(basename "$f")" "$(grep -o '"bom-ref"' "$f" | wc -l)"
  done
}

# Cổng chặn phát hành: mọi CRITICAL/HIGH ĐÃ CÓ BẢN SỬA, mọi bí mật, mọi cấu hình sai mức HIGH+.
# CVE chưa có bản sửa từ upstream vẫn được ghi đầy đủ trong JSON để theo dõi (docs/security/supply-chain.md).
scan() {
  local fails=0
  local trivy=(docker run --rm "${SOCK[@]}" -v argus-trivy-cache:/root/.cache/ -v "$OUT:/out"
    -v "$ROOT/infra/security:/cfg:ro" "$TRIVY")
  local gate=(-q --skip-db-update --severity "HIGH,CRITICAL" --ignore-unfixed --exit-code 1 --format table)
  for name in "${IMAGES[@]}"; do
    log "Trivy image $IMG_PREFIX/$name:$VERSION (lỗ hổng + bí mật)"
    "${trivy[@]}" image -q --scanners vuln,secret --secret-config /cfg/trivy-secret.yaml \
      --format json -o "/out/trivy-$name.json" "$IMG_PREFIX/$name:$VERSION"
    if "${trivy[@]}" image "${gate[@]}" --scanners vuln,secret --secret-config /cfg/trivy-secret.yaml \
      "$IMG_PREFIX/$name:$VERSION" >"$OUT/trivy-$name-gate.txt"; then
      echo "  ✓ không có CRITICAL/HIGH đã có bản sửa, không có bí mật"
    else
      echo "  ✗ KHÔNG ĐẠT cổng chặn:"; tail -n 30 "$OUT/trivy-$name-gate.txt"; fails=$((fails + 1))
    fi
  done
  log "Trivy Edge Agent (gói Python đã cài)"
  local sp="$ROOT/apps/edge-agent/.venv/Lib/site-packages"
  [ -d "$sp" ] || sp="$(ls -d "$ROOT"/apps/edge-agent/.venv/lib/python3*/site-packages | head -1)"
  local trivy_edge=(docker run --rm -v argus-trivy-cache:/root/.cache/ -v "$OUT:/out" -v "$sp:/src:ro" "$TRIVY")
  "${trivy_edge[@]}" rootfs -q --skip-db-update --scanners vuln --format json -o /out/trivy-edge.json /src
  if "${trivy_edge[@]}" rootfs "${gate[@]}" --scanners vuln /src >"$OUT/trivy-edge-gate.txt"; then
    echo "  ✓ không có CRITICAL/HIGH đã có bản sửa"
  else
    echo "  ✗ KHÔNG ĐẠT cổng chặn:"; tail -n 30 "$OUT/trivy-edge-gate.txt"; fails=$((fails + 1))
  fi
  log "Trivy cấu hình Dockerfile (HIGH+ chặn; bộ kiểm tra nhúng theo phiên bản Trivy đã ghim)"
  for name in "${IMAGES[@]}"; do
    if docker run --rm -v argus-trivy-cache:/root/.cache/ -v "$ROOT/apps:/apps:ro" "$TRIVY" config -q \
      --skip-check-update --severity HIGH,CRITICAL --exit-code 1 "/apps/$name/Dockerfile" >"$OUT/trivy-config-$name.txt"; then
      echo "  ✓ apps/$name/Dockerfile: không có cấu hình sai mức HIGH+"
    else
      echo "  ✗ apps/$name/Dockerfile KHÔNG ĐẠT:"; tail -n 30 "$OUT/trivy-config-$name.txt"; fails=$((fails + 1))
    fi
  done
  return "$fails"
}

registry_up() {
  docker network inspect "$NET" >/dev/null 2>&1 || docker network create "$NET" >/dev/null
  if ! docker ps --format '{{.Names}}' | grep -qx argus-registry; then
    docker rm -f argus-registry >/dev/null 2>&1 || true
    docker run -d --name argus-registry --network "$NET" -p 127.0.0.1:5000:5000 "$REGISTRY_IMG" >/dev/null
    sleep 2
  fi
}

digest_of() { # digest trong registry cục bộ của image đã đẩy
  docker image inspect "$REG_LOCAL/argus/$1:$VERSION" --format '{{range .RepoDigests}}{{println .}}{{end}}' \
    | grep "^$REG_LOCAL/argus/$1@" | head -1 | cut -d@ -f2
}

cosign() { docker run --rm --network "$NET" -e COSIGN_PASSWORD -v "$KEYS:/keys" -v "$OUT:/out" -w /keys "$COSIGN" "$@"; }

sign() {
  registry_up
  if [ ! -f "$KEYS/cosign.key" ]; then
    log "Sinh cặp khóa cosign (khóa riêng mã hóa bằng mật khẩu ngẫu nhiên trong var/signing/cosign.pass)"
    python -c "import secrets; print(secrets.token_urlsafe(32))" >"$KEYS/cosign.pass"
    COSIGN_PASSWORD="$(cat "$KEYS/cosign.pass")" cosign generate-key-pair >/dev/null
  fi
  export COSIGN_PASSWORD
  COSIGN_PASSWORD="$(cat "$KEYS/cosign.pass")"
  for name in "${IMAGES[@]}"; do
    log "Đẩy + ký $IMG_PREFIX/$name:$VERSION"
    docker tag "$IMG_PREFIX/$name:$VERSION" "$REG_LOCAL/argus/$name:$VERSION"
    docker push -q "$REG_LOCAL/argus/$name:$VERSION" >/dev/null
    local digest ref
    digest="$(digest_of "$name")"
    ref="$REG_NET/argus/$name@$digest"
    echo "  $ref"
    cosign sign --yes --key /keys/cosign.key --tlog-upload=false "${INSECURE[@]}" \
      -a "org.opencontainers.image.version=$VERSION" "$ref" 2>&1 | grep -v "^WARNING" || true
    cosign attest --yes --key /keys/cosign.key --tlog-upload=false "${INSECURE[@]}" \
      --type cyclonedx --predicate "/out/$name.cdx.json" "$ref" 2>&1 | grep -v "^WARNING" || true
  done
  log "Ký artefact Edge (SBOM) — dạng blob, kèm bundle"
  cosign sign-blob --yes --key /keys/cosign.key --tlog-upload=false \
    --bundle /out/edge.cdx.json.bundle /out/edge.cdx.json >/dev/null 2>&1
  echo "  var/supply-chain/edge.cdx.json.bundle"
}

verify() {
  registry_up
  local fails=0
  for name in "${IMAGES[@]}"; do
    local digest ref
    if ! digest="$(digest_of "$name")"; then
      echo "  ✗ argus/$name chưa được đẩy/ký — chạy: $0 sign"; fails=$((fails + 1)); continue
    fi
    ref="$REG_NET/argus/$name@$digest"
    log "Xác minh argus/$name"
    if cosign verify --key /keys/cosign.pub --insecure-ignore-tlog=true "${INSECURE[@]}" "$ref" >"$OUT/verify-$name.json" 2>/dev/null; then
      echo "  ✓ chữ ký image hợp lệ"; else echo "  ✗ chữ ký image KHÔNG hợp lệ"; fails=$((fails + 1)); fi
    if cosign verify-attestation --key /keys/cosign.pub --type cyclonedx --insecure-ignore-tlog=true "${INSECURE[@]}" "$ref" >/dev/null 2>&1; then
      echo "  ✓ chứng thực SBOM (CycloneDX) hợp lệ"; else echo "  ✗ chứng thực SBOM KHÔNG hợp lệ"; fails=$((fails + 1)); fi
  done
  if cosign verify-blob --key /keys/cosign.pub --insecure-ignore-tlog=true \
    --bundle /out/edge.cdx.json.bundle /out/edge.cdx.json >/dev/null 2>&1; then
    echo "  ✓ SBOM Edge đã ký hợp lệ"; else echo "  ✗ SBOM Edge KHÔNG hợp lệ"; fails=$((fails + 1)); fi
  return "$fails"
}

case "${1:-all}" in
  sbom) sbom ;;
  scan) scan ;;
  sign) sign ;;
  verify) verify ;;
  all) sbom && scan && sign && verify ;;
  *) echo "Dùng: $0 [sbom|scan|sign|verify|all]" >&2; exit 2 ;;
esac
