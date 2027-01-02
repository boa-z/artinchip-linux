# SPDX-License-Identifier: MIT
FROM debian:13-slim@sha256:a72b4433de1cf7d6bae0c4cee74d0547f58601a643b3375f070c51600d63b6b2

RUN apt-get -o Acquire::Retries=3 update && \
    DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
        bash bc binutils bison build-essential bzip2 ca-certificates cmake cpio curl \
        debianutils device-tree-compiler file findutils flex gawk git gzip libelf-dev \
        libfdt-dev libgnutls28-dev libncurses-dev libssl-dev patch perl pkg-config \
        python3 python3-dev python3-setuptools python3-venv rsync sed swig tar unzip wget xz-utils zstd && \
    rm -rf /var/lib/apt/lists/*
RUN \
    useradd --create-home --uid 1000 aic && install -d -o aic -g aic /work/bsp

ENV LC_ALL=C TZ=UTC AIC_TOOLCHAIN=buildroot
USER aic
WORKDIR /work/bsp
