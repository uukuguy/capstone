# syntax=docker/dockerfile:1
ARG NODE_IMAGE=node:22.23.5-bookworm-slim

FROM ${NODE_IMAGE} AS build
WORKDIR /src
COPY upstream/package.json upstream/package-lock.json upstream/tsconfig.json ./
COPY upstream/packages/ packages/
COPY upstream/plugins/dsh/package.json plugins/dsh/
COPY upstream/scripts/ scripts/
COPY upstream/artifact-types/ artifact-types/
COPY upstream/deploy/docker/stage.sh deploy/docker/
RUN npm ci --no-audit --no-fund \
 && node scripts/build.mjs --only support \
 && node scripts/build.mjs --only editors \
 && node scripts/build.mjs --only frame \
 && sh deploy/docker/stage.sh /out/upstream \
 && cd /out/upstream \
 && npm ci --omit=dev --omit=optional --no-audit --no-fund --workspace @openartifactsai/host \
 && npm cache clean --force
COPY capstone-host/ /out/capstone-host/
COPY capstone-plugin/ /out/capstone-plugin/

FROM ${NODE_IMAGE}
ENV NODE_ENV=production \
    NODE_OPTIONS=--disable-warning=ExperimentalWarning \
    OA_DATA_DIR=/data \
    OA_BIND=0.0.0.0 \
    OA_PORT=4900 \
    CAPSTONE_ARTIFACTS_CONTENT_PORT=4901
WORKDIR /app/upstream
COPY --from=build /out/ /app/
RUN mkdir -p /data && chown node:node /data && chmod 700 /data
USER node
VOLUME /data
EXPOSE 4900 4901
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:4900/__open-artifacts/health').then((r)=>process.exit(r.ok?0:1),()=>process.exit(1))"]
ENTRYPOINT ["node", "/app/capstone-host/src/main.ts"]
