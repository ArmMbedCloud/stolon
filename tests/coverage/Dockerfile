# syntax=docker/dockerfile:1.7
# The four binaries with statement counters, and the toolchain that reads them.
# The proxy gets one file of its own in this image, because `go tool cover` reads no -overlay file.
FROM --platform=linux/amd64 golang:1.20-bullseye AS build
ARG STOLON_VERSION=v0.16.0
ENV GO111MODULE=on GOFLAGS="-mod=mod -p=4"
WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY cmd cmd
COPY internal internal
COPY tests/coverage/ /coverage-build/
RUN --mount=type=cache,target=/go/pkg/mod set -e; \
    LDF="-w -X github.com/sorintlab/stolon/cmd.Version=${STOLON_VERSION}"; \
    COVER="-cover -covermode=atomic -coverpkg=github.com/sorintlab/stolon/cmd/...,github.com/sorintlab/stolon/internal/..."; \
    for c in keeper sentinel; do go build $COVER -ldflags "$LDF" -o /out/stolon-$c ./cmd/$c; done; \
    cp /coverage-build/proxy_flush.go.txt cmd/proxy/zz_coverage_flush.go; \
    go build $COVER -ldflags "$LDF" -o /out/stolon-proxy ./cmd/proxy; \
    rm cmd/proxy/zz_coverage_flush.go; \
    go build $COVER -ldflags "$LDF" -o /out/stolonctl ./cmd/stolonctl

FROM build AS tools
COPY tests/coverage/report.sh /report.sh
ENTRYPOINT ["bash", "/report.sh"]

FROM --platform=linux/amd64 debian:bullseye-slim AS runtime
COPY --from=build /out/ /usr/local/bin/
