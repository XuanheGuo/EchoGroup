FROM oven/bun:1.3.14-alpine

WORKDIR /app
COPY package.json bun.lock tsconfig.json biome.json ./
COPY apps ./apps
COPY packages ./packages
COPY plugins ./plugins
COPY personas ./personas
RUN bun install --frozen-lockfile

ENV ECHOGROUP_DATA_DIR=/data \
    ECHOGROUP_PERSONA_DIR=/app/personas

RUN mkdir -p /data && chown -R bun:bun /data /app
USER bun

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
  CMD ["bun", "run", "cli", "doctor"]
CMD ["bun", "run", "telegram"]
