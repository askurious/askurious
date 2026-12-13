#!/usr/bin/env bash
# Builds the image of the transcription service under the name compose.yaml gives it, apart from the running stack
# and within limits (README.md), and labels it with the fingerprint of its sources (source-hash.sh), so that a deploy
# can tell whether the image belongs to the code (check-image.sh). Start it with the transcription queue empty: the
# first step compiles CrispASR for some minutes. Afterwards: docker compose up -d --no-deps --no-build --wait transcribe
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
image=$(bash "$here/image-name.sh")
[ -n "$image" ] || { echo "compose.yaml names no image for the service transcribe." >&2; exit 1; }
revision=$(sed -n 2p "$here/../../../app/deployed_at.txt" 2>/dev/null || true)
DOCKER_BUILDKIT=0 docker build --cpu-quota=600000 --cpu-period=100000 --cpu-shares=64 --memory=8g --memory-swap=8g \
  --force-rm --build-arg BUILD_JOBS=6 --label "askurious.transcribe.source=$(bash "$here/source-hash.sh")" \
  --label "org.opencontainers.image.revision=$revision" -t "$image" "$here"
