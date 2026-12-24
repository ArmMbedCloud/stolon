# syntax=docker/dockerfile:1.7
# Images of the functional stack. TARGET_IMAGE supplies the four stolon binaries in /usr/local/bin.
ARG TARGET_IMAGE
ARG K3S_IMAGE=rancher/k3s:v1.33.5-k3s1

FROM ${TARGET_IMAGE} AS target
FROM ${K3S_IMAGE} AS k3s
FROM alpine/helm:3.16.4 AS helm
FROM rancher/mirrored-pause:3.6 AS pause

# PostgreSQL with the four binaries and a `stolon` user, as examples/kubernetes/image/docker composes it.
FROM --platform=linux/amd64 postgres:12.8 AS runtime
RUN useradd -ms /bin/bash stolon && install -d -o stolon -g stolon /stolon-data /coverage
COPY --from=target /usr/local/bin/stolon-keeper /usr/local/bin/stolon-sentinel /usr/local/bin/stolon-proxy /usr/local/bin/stolonctl /usr/local/bin/

# The runtime image and the pause image as one archive that k3s imports at start.
FROM --platform=linux/amd64 python:3.12-slim-bullseye AS pack
COPY tests/stack/pack.py /pack.py
RUN --mount=type=bind,from=runtime,target=/runtime --mount=type=bind,from=pause,target=/pause \
    python3 /pack.py /images.tar /runtime=docker.io/stolon-func/runtime:local /pause=docker.io/rancher/mirrored-pause:3.6

FROM k3s AS kube
COPY --from=pack /images.tar /var/lib/rancher/k3s/agent/images/stolon-func.tar

FROM --platform=linux/amd64 python:3.12-slim-bullseye AS python
COPY tests/requirements.txt /requirements.txt
RUN pip install --no-cache-dir -r /requirements.txt

FROM runtime AS runner
RUN sed -i 's|http://security.debian.org/debian-security|http://archive.debian.org/debian-security|' /etc/apt/sources.list \
    && rm /etc/apt/sources.list.d/pgdg.list && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates daemontools iproute2 jq openssl procps \
    && rm -rf /var/lib/apt/lists/*
COPY --from=python /usr/local/ /usr/local/
COPY --from=helm /usr/bin/helm /usr/local/bin/helm
COPY --from=k3s /bin/k3s /usr/local/bin/kubectl
COPY --chmod=755 tests/stack/certs.sh /certs.sh
RUN ldconfig && install -d -o stolon -g stolon /suite /data /certs /kube
ENV GOCOVERDIR=/coverage/functional PYTHONDONTWRITEBYTECODE=1
USER stolon
WORKDIR /suite
CMD ["sleep", "infinity"]
