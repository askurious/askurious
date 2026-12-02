#!/usr/bin/env bash
# Updates from Administration > Server, section "Aktualisierung" (update_service.py says what and how). The crontab
# of the server user runs it every minute (deploy-docker.sh puts the line there, as wartung.sh pruefen):
#   ./update.sh tick       the release list once a day (UPDATE_CHECK=0 in the .env: never), into
#                          ~/askurious-status/releases.json, which the researchers' container reads
#   ./update.sh releases   the release list now (by hand)
# One run at a time: a second one while the first still runs leaves at once (flock on ~/askurious-env/update.lock;
# the system frees it with a holder that died). Needs python3 on the host (as DB_ISOLATION does) and ssh-keygen.
set -euo pipefail
cd "$(dirname "$0")"
umask 022                     # what it writes to ~/askurious-status is read by the app's container
command -v python3 >/dev/null || { echo "update.sh: needs python3 on the server" >&2; exit 1; }
mkdir -p "$HOME/askurious-env"
exec 9>>"$HOME/askurious-env/update.lock"
if ! flock -n 9; then
  [ "${1:-}" = tick ] || echo "update.sh: another run is under way" >&2
  exit 0
fi
python3 "$PWD/update_service.py" "$@"
