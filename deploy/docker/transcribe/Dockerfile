# Stage 1 builds CrispASR (MIT) from its source at a fixed tag and commit, with its submodules at the commits that tag
# names: nothing prebuilt from others goes into the image. Only the two programs the service needs are built: crispasr
# (transcription with word timestamps) and crispasr-quantize (used once by prepare.py). No libcurl, no ffmpeg libraries,
# no OpenMP, no server: the programs only read the files they are given (transcribe/README.md, "CrispASR").
# The base by digest, the same as the runtime stage below; raise both together (transcribe/README.md, "Basis anheben").
FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS crispasr
ARG CRISPASR_VERSION=v0.8.57
ARG CRISPASR_COMMIT=328e046a018610c4ac0354b1cc0d6fe2a9694f8e
# the CPU features the build may use: x86-64-v3 (AVX2, FMA, F16C), which the server has (compose.yaml, transcribe); not
# -march=native, so an image built on one machine runs on another of the same level. __main__.py checks them at start.
ARG GGML_FLAGS="-DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON"
ARG BUILD_JOBS=4
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git cmake ninja-build g++ \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone --depth 1 --branch "$CRISPASR_VERSION" https://github.com/CrispStrobe/CrispASR.git crispasr \
    && cd crispasr && test "$(git rev-parse HEAD)" = "$CRISPASR_COMMIT" \
    && git submodule update --init --depth 1 ggml third_party/c2pa-audio \
    && test "$(git -C ggml rev-parse HEAD)" = "1c9bc9943061adb75142f0b1385f779c76379539"
RUN cd crispasr && cmake -G Ninja -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
        -DCRISPASR_BUILD_TESTS=OFF -DCRISPASR_BUILD_SERVER=OFF -DCRISPASR_CURL=OFF -DCRISPASR_FFMPEG=OFF \
        -DCRISPASR_SDL2=OFF -DGGML_OPENMP=OFF $GGML_FLAGS \
    && cmake --build build --target crispasr-cli crispasr-quantize -j "$BUILD_JOBS" \
    && mkdir -p /opt/crispasr/bin /opt/crispasr/licenses \
    && cp build/bin/crispasr build/bin/crispasr-quantize /opt/crispasr/bin/ \
    && strip /opt/crispasr/bin/* \
    && cp models/convert-cohere-asr-v2-to-gguf.py /opt/crispasr/ \
    && cp LICENSE /opt/crispasr/licenses/CrispASR-LICENSE.txt \
    && cp THIRD_PARTY_NOTICES.txt /opt/crispasr/licenses/CrispASR-THIRD_PARTY_NOTICES.txt \
    && cp ggml/LICENSE /opt/crispasr/licenses/ggml-LICENSE.txt \
    && echo "$CRISPASR_VERSION $CRISPASR_COMMIT" > /opt/crispasr/VERSION

# Stage 2: the service. Pinned 2026-10-15, raised 2026-11-15 and 2026-11-29: the same base in every build.
# maintenance.sh says in Slack when it is older than 60 days; then raise it (transcribe/README.md, "Basis anheben").
FROM python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 OMP_NUM_THREADS=6 MKL_NUM_THREADS=6 \
    OPENBLAS_NUM_THREADS=6 NUMEXPR_NUM_THREADS=6 TOKENIZERS_PARALLELISM=false \
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_TELEMETRY=1 PYANNOTE_METRICS_ENABLED=0 \
    TORCH_HOME=/models/torch HF_HOME=/tmp/huggingface HOME=/tmp TMPDIR=/state/tmp \
    CRISPASR_BIN=/opt/crispasr/bin
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY --from=crispasr /opt/crispasr /opt/crispasr
WORKDIR /service
COPY requirements-cpu.txt requirements.txt ./
# every package with its hash (--require-hashes), as the app's image does: a changed file on either index fails the
# build; torch's dependencies are in requirements.txt, so the first step needs none of its own (pip check proves it)
RUN pip install --require-hashes --no-deps --index-url https://download.pytorch.org/whl/cpu -r requirements-cpu.txt \
    && pip install --require-hashes --no-deps -r requirements.txt && pip check
COPY transcribe_service ./transcribe_service
# licence texts of the wheels that ship none (licenses/README.txt); CrispASR's are in /opt/crispasr/licenses
COPY licenses ./licenses
RUN useradd --system --uid 1000 --home /tmp transcribe \
    && mkdir -p /state/tmp /models && chown -R transcribe:transcribe /state
USER transcribe
EXPOSE 8091
CMD ["nice", "-n", "15", "python", "-m", "transcribe_service"]
