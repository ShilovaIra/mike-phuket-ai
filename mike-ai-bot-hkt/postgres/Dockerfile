# PostgreSQL 16 Alpine with pgvector, compatible with existing postgres:16-alpine volumes.
# Official pgvector/pgvector:pg16 is Debian-based; switching an Alpine volume to Debian
# is not supported. Compile pgvector against this Alpine image instead.
FROM postgres:16-alpine

ARG PGVECTOR_VERSION=v0.8.0

RUN apk add --no-cache --virtual .build-deps git build-base \
 && git clone --branch "$PGVECTOR_VERSION" --depth 1 https://github.com/pgvector/pgvector.git /tmp/pgvector \
 && cd /tmp/pgvector \
 && make OPTFLAGS="" with_llvm=no \
 && make install with_llvm=no \
 && rm -rf /tmp/pgvector \
 && apk del .build-deps
