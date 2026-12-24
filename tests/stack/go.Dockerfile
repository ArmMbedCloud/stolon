# syntax=docker/dockerfile:1.7
# The Go toolchain of the root Dockerfile with this source and its modules: it runs the unit tests.
FROM --platform=linux/amd64 golang:1.14-buster
ENV GO111MODULE=on
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY cmd cmd
COPY internal internal
RUN go test -count=1 -run '^$' ./... >/dev/null
