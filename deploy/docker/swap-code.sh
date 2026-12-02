#!/usr/bin/env bash
# The new code folder goes live, on the server (deploy-docker.sh after its upload, update_service.py after it unpacked
# a signed release; the one way for both): ~/askurious.new gets its links to ~/askurious-env (the .env files and
# netcup.ini, and nginx-live, the folder nginx mounts its files from), then ~/askurious becomes ~/askurious.old (the
# way back of deploy-docker.sh rollback) and ~/askurious.new becomes ~/askurious. Nothing is restarted here
# (restart.sh). Runs from anywhere: bash ~/askurious.new/deploy/docker/swap-code.sh
set -euo pipefail
cd "$HOME"
DIR=askurious
ENV_DIR=askurious-env
umask 077
[ -f "$DIR.new/deploy/docker/compose.yaml" ] || { echo "swap-code.sh: no complete ~/$DIR.new: live code untouched." >&2; exit 1; }
mkdir -p "$ENV_DIR"
for f in "$ENV_DIR"/.env* "$ENV_DIR"/netcup.ini; do
  if [ -f "$f" ]; then ln -sfn "$HOME/$f" "$DIR.new/deploy/docker/"; fi
done
# nginx mounts its files from there (compose.yaml, nginx-live): a folder no deploy moves or deletes, restart.sh fills it
# (filled here only the first time, so that compose never meets it empty and makes folders of the files it mounts)
(umask 022; mkdir -p "$ENV_DIR/nginx"
 [ -e "$ENV_DIR/nginx/askurious.conf.template" ] || cp -pR "$DIR.new/deploy/docker/nginx/." "$ENV_DIR/nginx/")
ln -sfn "$HOME/$ENV_DIR/nginx" "$DIR.new/deploy/docker/nginx-live"
rm -rf "$DIR.old"
if [ -d "$DIR" ]; then mv "$DIR" "$DIR.old"; fi
mv "$DIR.new" "$DIR"
