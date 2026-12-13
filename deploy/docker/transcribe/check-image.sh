#!/usr/bin/env bash
# restart.sh asks this before a deploy restarts anything: is the image of the transcription service built from the code
# that goes live (the label of build.sh against source-hash.sh), and does it start with this compose.yaml (settings,
# models, CPU, in a container of its own beside the running service)? On the deploy of 2026-12-12 the image was older
# than the renamed service, read only the former WHISPER_* settings, and restart.sh removed the running container
# before the new one failed: transcription was down until the image was built anew.
# $1: the compose command. TRANSCRIBE_BUILD=1 builds a stale image here (build.sh) instead of stopping.
set -euo pipefail
cd "$(dirname "$0")/.."
C=${1:-docker compose}
image=$(bash transcribe/image-name.sh)
[ -n "$image" ] || { echo "Deploy stopped: compose.yaml names no image for transcribe. Nothing restarted." >&2; exit 1; }
want=$(bash transcribe/source-hash.sh)
have=""
if docker image inspect "$image" >/dev/null 2>&1; then
  have=$(docker image inspect -f '{{index .Config.Labels "askurious.transcribe.source"}}' "$image" 2>/dev/null || true)
  [ "$have" != "<no value>" ] || have=""
  [ -n "$have" ] || have="unlabelled"
fi
if [ "$have" != "$want" ]; then
  case "$have" in
    "") reason="is missing" ;;
    unlabelled) reason="carries no fingerprint of its sources (built before 2026-12-13 or without build.sh)" ;;
    *) reason="was built from other sources than deploy/docker/transcribe holds now" ;;
  esac
  if [ "${TRANSCRIBE_BUILD:-}" = 1 ]; then
    echo "    the transcription image $image $reason: building it (transcribe/build.sh)"
    bash transcribe/build.sh || { echo "Deploy stopped: the transcription image did not build. Nothing restarted." >&2; exit 1; }
  else
    echo "Deploy stopped: the transcription image $image $reason. Build it first, with the transcription queue empty:" >&2
    echo "  cd ~/askurious/deploy/docker && bash transcribe/build.sh   (or deploy with TRANSCRIBE_BUILD=1). Nothing restarted." >&2
    exit 1
  fi
fi
$C run --rm --no-deps -T --entrypoint python transcribe -c "from transcribe_service.__main__ import preflight; preflight()" \
  || { echo "Deploy stopped: the transcription service would not start with $image and this compose.yaml (above). Nothing restarted." >&2; exit 1; }
echo "    transcription image $image belongs to this code and starts with it"
