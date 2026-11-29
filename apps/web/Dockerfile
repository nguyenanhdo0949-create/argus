# syntax=docker/dockerfile:1
# ═══════════════════════════════════════════════════════════
#  ARGUS Web Console — image production (Next.js standalone). Ngữ cảnh build: apps/web
#    docker build -t localhost/argus/web:2.0.0 --build-arg ARGUS_CORE_URL=http://api:8000 apps/web
#  ARGUS_CORE_URL được "đóng băng" vào bảng rewrite /api/* lúc build (Next.js).
#  Lúc chạy: ARGUS_CSP_MEDIA / ARGUS_CSP_CONNECT bổ sung nguồn media/WebSocket cho CSP (proxy.ts).
# ═══════════════════════════════════════════════════════════
ARG NODE_IMAGE=node:24-alpine@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5

FROM ${NODE_IMAGE} AS build
ARG ARGUS_CORE_URL=http://api:8000
ARG NEXT_PUBLIC_ARGUS_WS_URL=
ENV NEXT_TELEMETRY_DISABLED=1 \
    ARGUS_CORE_URL=${ARGUS_CORE_URL} \
    NEXT_PUBLIC_ARGUS_WS_URL=${NEXT_PUBLIC_ARGUS_WS_URL}
RUN npm install -g pnpm@12.4.1 --no-fund --no-audit
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM ${NODE_IMAGE} AS runtime
ARG VERSION=2.0.0
LABEL org.opencontainers.image.title="ARGUS Web Console" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.vendor="ARGUS"
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
# Gia cố: vá gói Alpine; gỡ trình quản lý gói Node (npm/npx/corepack/yarn — lúc chạy chỉ cần `node`, và đây là
# nơi chứa toàn bộ CVE HIGH của image nền); bỏ bit setuid/setgid.
RUN apk upgrade --no-cache \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
           /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
           /opt/yarn-* /usr/local/bin/yarn /usr/local/bin/yarnpkg \
 && find / -xdev -perm /6000 -type f -exec chmod a-s {} +
WORKDIR /app
# Mã thuộc root (chỉ đọc với tiến trình); riêng bộ đệm .next/cache cho người dùng `node`
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
RUN install -d -o node -g node .next/cache
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "server.js"]
