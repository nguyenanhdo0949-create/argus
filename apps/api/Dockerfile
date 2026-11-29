# syntax=docker/dockerfile:1
# ═══════════════════════════════════════════════════════════
#  ARGUS Core API — image production (P6.2; dùng lại ở bộ cài P7.1)
#  Build từ THƯ MỤC GỐC repo (cần uv workspace + uv.lock):
#    docker build -f apps/api/Dockerfile -t localhost/argus/api:2.0.0 .
#  - Phụ thuộc cài từ uv.lock (--frozen): build tái lập được, khớp SBOM.
#  - Chạy bằng người dùng không đặc quyền (uid 10001); mã ứng dụng thuộc root, chỉ đọc.
#  - Mô hình khuôn mặt ở /models (volume; `argus setup models` ghi được vì thư mục thuộc uid 10001),
#    PKI Edge ở /var/lib/argus/pki (volume), cấu hình qua biến ARGUS_*.
#  - ARGUS_ENV=prod: thiếu bí mật/khóa ⇒ từ chối khởi động (xem settings.py).
# ═══════════════════════════════════════════════════════════
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/argus
WORKDIR /src
# 1) Chỉ khai báo phụ thuộc ⇒ lớp cache ổn định khi sửa mã
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/exam-agent/pyproject.toml apps/exam-agent/
COPY packages/contracts/pyproject.toml packages/contracts/
COPY packages/optimizer/pyproject.toml packages/optimizer/
COPY packages/analytics/pyproject.toml packages/analytics/
COPY packages/watermark/pyproject.toml packages/watermark/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package argus-api
# 2) Mã nguồn — cài KHÔNG editable để image không cần thư mục /src
COPY apps/api apps/api
COPY packages/contracts packages/contracts
COPY packages/optimizer packages/optimizer
COPY packages/analytics packages/analytics
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package argus-api

FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=2.0.0
LABEL org.opencontainers.image.title="ARGUS Core API" \
      org.opencontainers.image.description="Nền tảng liêm chính thi cử ARGUS — API, cổng thời gian thực, worker" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.vendor="ARGUS"
# Gia cố: vá gói hệ điều hành đã có bản sửa; gỡ pip của Python hệ thống (ứng dụng chạy từ /opt/argus,
# không cài gì lúc chạy); bỏ bit setuid/setgid (su, mount, passwd…) ⇒ lỗ hổng leo quyền cục bộ không dùng được.
RUN apt-get update \
 && apt-get -y upgrade --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* /var/cache/apt/* \
 && python -m pip uninstall -y -q pip \
 && find / -xdev -perm /6000 -type f -exec chmod a-s {} + \
 && groupadd --system --gid 10001 argus \
 && useradd --system --uid 10001 --gid argus --home-dir /var/lib/argus --shell /usr/sbin/nologin argus \
 && install -d -o argus -g argus -m 0750 /var/lib/argus /var/lib/argus/pki \
 && install -d -o argus -g argus -m 0755 /models
COPY --from=build /opt/argus /opt/argus
ENV PATH=/opt/argus/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ARGUS_ENV=prod \
    ARGUS_PKI_DIR=/var/lib/argus/pki \
    ARGUS_MODELS_DIR=/models
USER 10001:10001
WORKDIR /var/lib/argus
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import sys,urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"]
ENTRYPOINT ["argus"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
