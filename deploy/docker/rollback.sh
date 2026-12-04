#!/usr/bin/env bash
# Back to the image and code folder from before the last deploy or update, on the server (deploy-docker.sh rollback
# sends this file over SSH; update_service.py runs it when an update stops before its migrations; the one way for
# both). The image of the deploy before (askurious:previous) with its code folder (~/askurious.old: compose.yaml,
# nginx); both carry app/deployed_at.txt, and only a matching pair is put back (a second rollback stops here).
# Not over a migration: the code from before does not know the database's version and would not start
# (SchemaMismatch); the way back then is the dump restart.sh made before it (BETRIEB.md; audit 2026-10-09, BT3).
#   bash rollback.sh              back, and the containers restarted (restart.sh --no-build)
#   bash rollback.sh --no-start   back, nothing started: after a restore over a migration, reapply_erasures.py runs
#                                 with that code first (BETRIEB.md)
set -eu
case "${1:-}" in ""|--no-start) ;; *) echo "unknown: $1" >&2; exit 2 ;; esac
cd ~
DIR=askurious
COMPOSE="cd ~/$DIR/deploy/docker && { [ ! -f ./compose-env.sh ] || . ./compose-env.sh; } && COMPOSE_BAKE=false docker compose"
[ -d $DIR.old ] || { echo "No ~/$DIR.old: nothing to roll back to." >&2; exit 1; }
if [ -f $DIR/deploy/docker/compose-env.sh ]; then
  (cd $DIR/deploy/docker; . ./compose-env.sh
    if [ "$ISOLATION_ACTIVE" = 1 ] && [ ! -f "$HOME/$DIR.old/app/schema_migrate.py" ]; then
      echo 'Rollback refused: old image/code lacks isolated runtime schema support. Participants unchanged.' >&2; exit 1
    fi)
fi
cur=$(cd $DIR/deploy/docker && docker compose exec -T db psql -U askurious -d askurious -Atc 'SELECT version_num FROM alembic_version' 2>/dev/null | tr -d '[:space:]' || true)
if [ -z "$cur" ] && [ "${ROLLBACK_WITHOUT_DB:-}" != 1 ]; then
  echo "The database did not say its version, so the check of the migrations cannot run: nothing changed. Start the database, or with it stopped on purpose: ROLLBACK_WITHOUT_DB=1." >&2; exit 1
fi
if [ -n "$cur" ] && ! grep -qsE "^revision = .$cur." $DIR.old/migrations/versions/*.py; then
  echo "The database is at version $cur, which the code from before does not know (a migration ran): it would not start. Nothing changed. Way back: the dump before the deploy (deploy/docker/BETRIEB.md, Rueckweg nach einer Migration)." >&2; exit 1
fi
have=$(docker run --rm --entrypoint cat askurious:previous /app/app/deployed_at.txt) \
  || { echo 'No image askurious:previous.' >&2; exit 1; }
[ "$have" = "$(cat $DIR.old/app/deployed_at.txt)" ] \
  || { echo "askurious:previous does not belong to ~/$DIR.old (rolled back already?): nothing changed." >&2; exit 1; }
mv $DIR $DIR.rollback && mv $DIR.old $DIR && mv $DIR.rollback $DIR.old
# Roll back application/image, retain today's restart policy: historical scripts could stop both participants.
cp $DIR.old/deploy/docker/restart.sh $DIR/deploy/docker/restart.sh
if [ -f $DIR.old/deploy/docker/compose-env.sh ]; then
  cp $DIR.old/deploy/docker/compose-env.sh $DIR/deploy/docker/compose-env.sh
  cp -pR $DIR.old/deploy/docker/isolation $DIR/deploy/docker/
fi
cp $DIR.old/deploy/docker/nginx/participant-upstream.sh $DIR/deploy/docker/nginx/participant-upstream.sh
docker tag askurious:previous askurious:latest
if [ "${1:-}" = --no-start ]; then
  echo "Rolled back to $(sed -n 2p $DIR/app/deployed_at.txt), nothing started. Then: bash ~/$DIR/deploy/docker/restart.sh --no-build"
  exit 0
fi
# the participants one by one (restart.sh); code from before it came restarts everything together
if [ -f $DIR/deploy/docker/restart.sh ]; then bash $DIR/deploy/docker/restart.sh --no-build
else eval "$COMPOSE up -d --no-build --remove-orphans && $COMPOSE restart nginx >/dev/null"; fi
echo "Rolled back to $(sed -n 2p $DIR/app/deployed_at.txt)"
