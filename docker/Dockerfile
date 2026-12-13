# The toolchain a hub build needs, so that bringing one up is a pull rather than a build.
#
# What is in here is everything that takes time to make and nothing that takes space to keep:
# a compiled llama.cpp, Python, and this package. What is deliberately *not* in here is the
# library and the weights. A Project Gutenberg pack is 38.85 GB and a 4B model is 2.5 GB;
# neither belongs in an image layer, both live on the volume that outlives the machine, and
# both are mounted at run time. See docs/BUILD_MACHINE.md.
#
# Build it on the build machine, not on a development Mac. It is arm64 -- the same
# architecture as the hub images this project produces and as the Graviton builder -- and
# CLAUDE.md is explicit that compiling and corpus work do not happen on the Mac's disk.
#
#   docker build -f docker/Dockerfile -t enable-ai:local .
#
# llama.cpp is pinned to the commit the benchmarks were taken against, because an image that
# silently follows upstream is an image whose numbers stop meaning anything.

ARG DEBIAN_VERSION=12-slim

FROM debian:${DEBIAN_VERSION} AS llama-build

ARG LLAMA_CPP_COMMIT=15586e2d7165570fb3aa7c26e0d442e289ef69de

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      build-essential cmake git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN git clone https://github.com/ggml-org/llama.cpp.git . \
 && git checkout --quiet ${LLAMA_CPP_COMMIT}

# LLAMA_CURL=OFF: the server must not be able to fetch a model from the internet. A hub has no
# internet, and a build that can reach for one hides the moment the weights actually arrive.
RUN cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF \
 && cmake --build build --config Release -j "$(nproc)" --target llama-server llama-cli


FROM debian:${DEBIAN_VERSION}

LABEL org.opencontainers.image.title="enable-ai" \
      org.opencontainers.image.description="Toolchain for building and serving a Village Well hub library" \
      org.opencontainers.image.licenses="Apache-2.0"

# python3 only. This package declares no runtime dependencies on purpose -- see pyproject.toml
# -- and that promise is worth keeping in the image as well, so there is no pip install here.
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      python3 python3-venv sqlite3 rsync curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=llama-build /src/build/bin/llama-server /usr/local/bin/llama-server
COPY --from=llama-build /src/build/bin/llama-cli /usr/local/bin/llama-cli
COPY --from=llama-build /src/build/bin/*.so /usr/local/lib/
RUN ldconfig

WORKDIR /opt/enable-ai
COPY pyproject.toml README.md LICENSE ./
COPY tools/ tools/
COPY scripts/ scripts/
COPY schemas/ schemas/
COPY content-packs/ content-packs/
COPY examples/ examples/

ENV PYTHONPATH=/opt/enable-ai/tools \
    PYTHONUNBUFFERED=1 \
    LIBRARY_ROOT=/library \
    MODEL_FILE=/library/models/Qwen3-4B-Q4_K_M.gguf \
    MODEL_NAME=qwen3-4b-q4_k_m \
    MODEL_ENDPOINT=http://model:8081 \
    WEB_PORT=8080 \
    HTTPS_PORT=8443 \
    MODEL_PORT=8081

# The library is a mount, never a layer. Declaring it makes a `docker run` that forgets to
# mount it fail with an empty library rather than by writing a corpus into the container's
# writable layer -- which on a development Mac means writing it onto the Mac's disk, the exact
# failure CLAUDE.md exists because of.
VOLUME ["/library"]

COPY docker/entrypoint.sh /usr/local/bin/entrypoint
RUN chmod +x /usr/local/bin/entrypoint

EXPOSE 8080 8443 8081
ENTRYPOINT ["/usr/local/bin/entrypoint"]
CMD ["web"]
