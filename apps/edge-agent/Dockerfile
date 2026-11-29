# syntax=docker/dockerfile:1
# ═══════════════════════════════════════════════════════════
#  ARGUS Edge Agent — image Linux (P7.1). Build từ THƯ MỤC GỐC repo:
#    CPU : docker build -f apps/edge-agent/Dockerfile --target cpu  -t localhost/argus/edge:2.0.0 .
#    CUDA: docker build -f apps/edge-agent/Dockerfile --target cuda -t localhost/argus/edge:2.0.0-cuda .
#  - Phụ thuộc cài từ apps/edge-agent/uv.lock (--frozen). Bản CUDA thay onnxruntime (CPU) bằng onnxruntime-gpu
#    + thư viện CUDA 13/cuDNN 9 dạng wheel của NVIDIA, ghim băm trong requirements-cuda.txt (--require-hashes).
#  - Máy Edge chỉ cần driver NVIDIA ≥ 580 + NVIDIA Container Toolkit (`--gpus all`) — không cài CUDA lên máy.
#    Jetson (aarch64/JetPack) cần bản onnxruntime của NVIDIA — chưa đóng gói ở đây (docs/install/edge.md).
#  - Mô hình gắn ở /models (chỉ đọc). Dữ liệu — khóa API, chứng chỉ mTLS, hàng đợi SQLite, clip bằng chứng — ở
#    /var/lib/argus-edge (volume, 0700). Chạy bằng người dùng không đặc quyền uid 10002, mã ứng dụng chỉ đọc.
#  - ffmpeg đi kèm wheel imageio-ffmpeg; OpenCV cần libGL/glib từ hệ điều hành.
# ═══════════════════════════════════════════════════════════
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/edge
WORKDIR /src
# Thư viện nội bộ (phụ thuộc dạng đường dẫn) + khai báo phụ thuộc ⇒ lớp cache ổn định khi chỉ sửa mã Edge
COPY packages/contracts packages/contracts
COPY packages/vision-core packages/vision-core
COPY packages/audio-core packages/audio-core
COPY packages/rf-core packages/rf-core
COPY apps/edge-agent/pyproject.toml apps/edge-agent/uv.lock apps/edge-agent/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --no-editable --project apps/edge-agent
COPY apps/edge-agent/src apps/edge-agent/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --project apps/edge-agent

FROM build AS build-cuda
COPY apps/edge-agent/requirements-cuda.txt /tmp/requirements-cuda.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip uninstall --python /opt/edge/bin/python onnxruntime \
 && uv pip install --python /opt/edge/bin/python --require-hashes -r /tmp/requirements-cuda.txt \
 && ls -d /opt/edge/lib/python3.12/site-packages/nvidia/*/lib > /opt/edge/nvidia-libs.conf

FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=2.0.0
LABEL org.opencontainers.image.title="ARGUS Edge Agent" \
      org.opencontainers.image.description="Thị giác máy tính tại phòng thi, lưu-và-chuyển tiếp, ghi bằng chứng" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.vendor="ARGUS"
RUN apt-get update \
 && apt-get -y upgrade --no-install-recommends \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/* /var/cache/apt/* \
 && python -m pip uninstall -y -q pip \
 && find / -xdev -perm /6000 -type f -exec chmod a-s {} + \
 && groupadd --system --gid 10002 argus \
 && useradd --system --uid 10002 --gid argus --home-dir /var/lib/argus-edge --shell /usr/sbin/nologin argus \
 && install -d -o argus -g argus -m 0700 /var/lib/argus-edge \
 && install -d -m 0755 /models
ENV PATH=/opt/edge/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ARGUS_EDGE_DATA_DIR=/var/lib/argus-edge \
    ARGUS_EDGE_MODELS_DIR=/models
WORKDIR /var/lib/argus-edge
ENTRYPOINT ["argus-edge"]
CMD ["run"]

FROM runtime AS cpu
COPY --from=build /opt/edge /opt/edge
ENV ARGUS_EDGE_PROVIDER=cpu
USER 10002:10002

FROM runtime AS cuda
COPY --from=build-cuda /opt/edge /opt/edge
# Thư viện CUDA/cuDNN từ wheel NVIDIA ⇒ đăng ký với trình nạp động (onnxruntime-gpu dlopen libcudart, libcudnn…)
RUN cp /opt/edge/nvidia-libs.conf /etc/ld.so.conf.d/argus-nvidia.conf && ldconfig
ENV ARGUS_EDGE_PROVIDER=auto \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER 10002:10002
