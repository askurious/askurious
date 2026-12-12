#!/usr/bin/env bash
# The image compose.yaml names for the service "transcribe" (build.sh builds it under this name, check-image.sh looks
# at it), read from the file itself: no .env needed.
set -euo pipefail
cd "$(dirname "$0")/.."
sed -n '/^  transcribe:$/,/^  [a-z][a-z-]*:$/s/^    image: *//p' compose.yaml | head -n 1
