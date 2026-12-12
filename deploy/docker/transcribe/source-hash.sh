#!/usr/bin/env bash
# The fingerprint of what the image of the transcription service is built from: the files .dockerignore lets into the
# build (Dockerfile, the requirements, transcribe_service/*.py, licenses/*.txt), each with its path and content.
# build.sh puts it on the image as the label askurious.transcribe.source; check-image.sh compares it before a deploy
# changes anything (deploy 2026-12-12: an image built before a change of the service stopped restart.sh halfway).
set -euo pipefail
cd "$(dirname "$0")"
for file in $(printf '%s\n' Dockerfile requirements.txt requirements-cpu.txt transcribe_service/*.py licenses/*.txt | LC_ALL=C sort); do
  printf '%s %s\n' "$(sha256sum < "$file" | cut -d' ' -f1)" "$file"
done | sha256sum | cut -d' ' -f1
