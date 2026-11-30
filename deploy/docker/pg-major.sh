#!/usr/bin/env bash
# Moves the database to a new major release of PostgreSQL (17 to 18), by hand in an evening's window, on the server in
# ~/askurious/deploy/docker (Ralf, 2026-11-30). A new major release cannot read the old one's files, and the official
# image of 18 keeps them in another place: one mount at /var/lib/postgresql, the files below it in <major>/docker; with
# the mount of before (/var/lib/postgresql/data) it refuses to start. So the data move: everything the old server
# holds (roles with their passwords and rights, every database) goes through pg_dumpall into a new cluster on a volume
# of its own, pgdata<major>. The old volume is never written to; it is the way back.
#   ./pg-major.sh check <image>   reads only: versions, sizes, free disk, what the move would do
#   ./pg-major.sh probe <image>   a rehearsal while everything runs: the same copy into a container and a volume that
#                                 are removed afterwards; says how long the copy takes and whether the copy is whole
#   ./pg-major.sh move <image>    the move: backup.sh, maintenance page on both sides, app containers stopped, the
#                                 copy, the comparison, the .env switched to the new image and volume, restart.sh
#   ./pg-major.sh back --lose-everything-since-the-move
#                                 back to the old volume and image (.env lines of before); everything written since
#                                 the move is lost, so only right after a move that went wrong
# <image> as in the .env: postgres:18.7@sha256:... (tools/image_digests.py names the digest).
# The comparison (the same questions to both servers, the answers must be equal line by line): roles with their
# attributes and password hashes, memberships, databases with owner, rights and settings, and per database the
# schema's owner and rights, every table, view, sequence and index with owner and rights, every column, constraint,
# trigger and function, default privileges, the exact number of rows of every table, the sequences' values, the
# settings and pg_hba rules that come from the files in the data folder. A difference stops the move before anything
# is switched: the app containers start again on the old database, the new volume goes.
# What the move leaves: DB_IMAGE, DB_VOLUME and DB_DATA_PATH in the .env (compose.yaml), the lines of before in
# ~/askurious-env/pg-major-before.env, the old volume (remove it by hand once the new server has run for two weeks:
# docker volume rm <project>_pgdata).
set -euo pipefail
umask 077
cd "$(dirname "$0")"
. ./compose-env.sh
C="docker compose"
BEFORE="$HOME/askurious-env/pg-major-before.env"
RESTART_LOCK="$HOME/askurious-env/restart.lock"
MINUTES=${PG_MAJOR_MINUTES:-120}             # the maintenance page's end time (wartung.sh: at most 240)
IMAGE_NAME='^[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?$'

say() { echo "==> $*"; }
refuse() { echo "pg-major.sh: $*" >&2; exit 1; }
env_value() {  # the value compose sees: the environment first, then the last line of .env (as restart.sh)
  local v
  v=$(printenv "$1" || true)
  [ -n "$v" ] || v=$(sed -n "s/^$1=//p" .env 2>/dev/null | tail -n 1 | tr -d '\r')
  v=${v%\"}; v=${v#\"}; v=${v%\'}; v=${v#\'}
  echo "$v"
}
old_psql() { $C exec -T db psql -U askurious -AtX -v ON_ERROR_STOP=1 "$@"; }
new_psql() { docker exec -i "$TMP" psql -U askurious -AtX -v ON_ERROR_STOP=1 "$@"; }
image_major() { docker image inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" 2>/dev/null | sed -n 's/^PG_MAJOR=//p' | head -n 1; }

# --- the questions of the comparison -------------------------------------------------------------------------------
# An index is compared by what it is (table, unique, method, columns, whether it has a condition), not by the text of
# its definition: PostgreSQL writes a condition such as state IN ('a', 'b') differently once it was read in again
# (the casts move into the list), also from 17 to 17; the rehearsal on the server stopped at that, 2026-11-30.
# NOT NULL constraints are left out: 18 keeps them as rows of pg_constraint, 17 does not (the columns' is_nullable
# says the same for both). Password hashes go through md5: the files of the comparison never hold one.
CLUSTER_SQL="SET statement_timeout = 0;
SELECT 'role', rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolreplication, rolbypassrls,
       rolconnlimit, md5(coalesce(rolpassword, '-')), coalesce(rolvaliduntil::text, '-')
  FROM pg_authid WHERE rolname !~ '^pg_' ORDER BY rolname;
SELECT 'member', pg_get_userbyid(roleid), pg_get_userbyid(member), admin_option FROM pg_auth_members
  WHERE pg_get_userbyid(member) !~ '^pg_' ORDER BY 2, 3;
SELECT 'database', datname, pg_get_userbyid(datdba), pg_encoding_to_char(encoding), datcollate, datctype,
       coalesce(datacl::text, '-'), datconnlimit, datallowconn, datistemplate
  FROM pg_database WHERE datname <> 'template0' ORDER BY datname;
SELECT 'database-setting', coalesce(d.datname, '-'), coalesce(pg_get_userbyid(s.setrole), '-'), s.setconfig::text
  FROM pg_db_role_setting s LEFT JOIN pg_database d ON d.oid = s.setdatabase ORDER BY 2, 3;
SELECT 'file-setting', name, setting FROM pg_settings WHERE source = 'configuration file' ORDER BY name;
SELECT 'hba', type, database::text, user_name::text, coalesce(address, '-'), coalesce(netmask, '-'), auth_method,
       coalesce(options::text, '-') FROM pg_hba_file_rules ORDER BY rule_number;"
DATABASE_SQL="SET statement_timeout = 0;
SELECT 'schema', nspname, pg_get_userbyid(nspowner), coalesce(nspacl::text, '-') FROM pg_namespace
  WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' ORDER BY nspname;
SELECT 'relation', n.nspname, c.relname, c.relkind, pg_get_userbyid(c.relowner), coalesce(c.relacl::text, '-')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'i')
  ORDER BY 2, 3;
SELECT 'column', table_schema, table_name, column_name, data_type, coalesce(character_maximum_length::text, '-'),
       is_nullable, coalesce(column_default, '-')
  FROM information_schema.columns WHERE table_schema !~ '^pg_' AND table_schema <> 'information_schema'
  ORDER BY 2, 3, ordinal_position;
SELECT 'constraint', conrelid::regclass::text, conname, contype, convalidated, md5(pg_get_constraintdef(oid))
  FROM pg_constraint WHERE contype <> 'n' AND connamespace IN (SELECT oid FROM pg_namespace WHERE nspname !~ '^pg_'
    AND nspname <> 'information_schema') ORDER BY 2, 3;
SELECT 'index', n.nspname, c.relname, i.indrelid::regclass::text, i.indisunique, i.indisprimary, am.amname,
       (SELECT string_agg(pg_get_indexdef(i.indexrelid, k, true), ', ' ORDER BY k) FROM generate_series(1, i.indnatts) k),
       i.indpred IS NOT NULL
  FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_am am ON am.oid = c.relam
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' ORDER BY 2, 3;
SELECT 'invalid-index', indexrelid::regclass::text FROM pg_index WHERE NOT indisvalid ORDER BY 2;
SELECT 'trigger', tgrelid::regclass::text, tgname, tgenabled, md5(pg_get_triggerdef(oid)) FROM pg_trigger
  WHERE NOT tgisinternal ORDER BY 2, 3;
SELECT 'function', n.nspname, p.proname, pg_get_userbyid(p.proowner), p.prosecdef, coalesce(p.proacl::text, '-'),
       md5(p.prosrc) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' ORDER BY 2, 3, 7;
SELECT 'default-acl', pg_get_userbyid(defaclrole), coalesce(defaclnamespace::regnamespace::text, '-'), defaclobjtype,
       defaclacl::text FROM pg_default_acl ORDER BY 2, 3, 4;
SELECT 'extension', extname FROM pg_extension ORDER BY extname;
SELECT 'rows', n.nspname, c.relname,
       (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname),
                                            false, true, '')))[1]::text
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND c.relkind IN ('r', 'p') ORDER BY 2, 3;
SELECT 'sequence', schemaname, sequencename, coalesce(last_value::text, '-') FROM pg_sequences ORDER BY 2, 3;"

# What pg_dumpall does not carry, found by the comparison in the rehearsal of 2026-11-30: the rights on the databases
# postgres and template1 (the isolation takes CONNECT and TEMPORARY from PUBLIC there; pg_dumpall grants CONNECT on
# template1 again) and a password that was taken away (db-app-role.sh --lock: the superuser has none for the network;
# the new cluster would keep the one it was set up with). Written by the old server as statements for the new one.
CARRY_SQL="SELECT statement FROM (
  SELECT 1 AS step, datname::text AS name, format('REVOKE ALL ON DATABASE %I FROM PUBLIC;', datname) AS statement
    FROM pg_database WHERE datacl IS NOT NULL AND datname <> 'template0'
  UNION ALL
  SELECT 2, d.datname::text, format('GRANT %s ON DATABASE %I TO %s%s;', a.privilege_type, d.datname,
      CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE quote_ident(pg_get_userbyid(a.grantee)) END,
      CASE WHEN a.is_grantable THEN ' WITH GRANT OPTION' ELSE '' END)
    FROM pg_database d, aclexplode(d.datacl) a WHERE d.datacl IS NOT NULL AND d.datname <> 'template0'
  UNION ALL
  SELECT 3, rolname::text, format('ALTER ROLE %I PASSWORD NULL;', rolname)
    FROM pg_authid WHERE rolpassword IS NULL AND rolcanlogin AND rolname !~ '^pg_') s ORDER BY step, name, statement;"

databases() {  # every database but the templates, askurious first; names of letters, digits and _ only
  old_psql -d askurious -c "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY datname <> 'askurious', datname" \
    | tr -d '\r' | grep -E '^[A-Za-z0-9_]+$'
}
fingerprint() {  # fingerprint old|new <file>
  local side=$1 out=$2 database
  : > "$out"
  echo "$CLUSTER_SQL" | "${side}_psql" -d askurious -f - | tr -d '\r' >> "$out"
  for database in $DATABASES; do
    echo "$DATABASE_SQL" | "${side}_psql" -d "$database" -f - | tr -d '\r' | sed "s/^/$database|/" >> "$out"
  done
}
compare() {  # compare <old file> <new file> [live]: 0 when equal; "live" leaves out what changes while people work
  local a=$1 b=$2
  if [ "${3:-}" = live ]; then
    grep -v -E '^[A-Za-z0-9_]+\|(rows|sequence)\|' "$1" > "$1.still"; a="$1.still"
    grep -v -E '^[A-Za-z0-9_]+\|(rows|sequence)\|' "$2" > "$2.still"; b="$2.still"
  fi
  # settings from the files of the data folder: every one of the old server must be in the new one (an edit by hand
  # would be lost otherwise); a newer release writes further ones of its own
  local missing
  missing=$(grep '^file-setting|' "$a" | grep -v -x -F -f <(grep '^file-setting|' "$b") || true)
  grep -v '^file-setting|' "$a" > "$WORK/a"; grep -v '^file-setting|' "$b" > "$WORK/b"
  if [ -z "$missing" ] && diff "$WORK/a" "$WORK/b" > "$WORK/diff"; then return 0; fi
  [ -z "$missing" ] || echo "$missing" | sed 's/^/only the old server: /' >&2
  diff "$WORK/a" "$WORK/b" > "$WORK/diff" || true
  # what differs, without the md5 of a password: the kind and the name only for roles
  sed -n 's/^[<>] role|\([^|]*\)|.*/role \1 differs/p; /^[<>] role|/!s/^\([<>] .*\)/\1/p' "$WORK/diff" | sort -u | head -n 40 >&2
  return 1
}

# --- what every command needs --------------------------------------------------------------------------------------
facts() {  # the image, the running server, the names of the new volume and container
  IMAGE=${1:-}
  [[ "$IMAGE" =~ $IMAGE_NAME ]] || refuse "name the image as in the .env, e.g. postgres:18.7@sha256:<digest>"
  command -v docker >/dev/null || refuse "no docker"
  [ -f .env ] || refuse "no .env here (run it in ~/askurious/deploy/docker)"
  $C config --quiet || refuse "the compose configuration is incomplete (above)"
  DB=$($C ps -q db 2>/dev/null || true)
  [ -n "$DB" ] || refuse "the database container does not run"
  PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$DB")
  [[ "$PROJECT" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || refuse "unexpected compose project name"
  OLD_MAJOR=$(old_psql -d askurious -c "SELECT current_setting('server_version_num')::int / 10000" | tr -d '[:space:]')
  [[ "$OLD_MAJOR" =~ ^[0-9]+$ ]] || refuse "the running server does not say its version"
  docker image inspect "$IMAGE" >/dev/null 2>&1 || { say "pulling $IMAGE"; docker pull --quiet "$IMAGE" >/dev/null; }
  NEW_MAJOR=$(image_major "$IMAGE")
  [[ "$NEW_MAJOR" =~ ^[0-9]+$ ]] || refuse "$IMAGE does not say its PostgreSQL release (PG_MAJOR)"
  [ "$NEW_MAJOR" -gt "$OLD_MAJOR" ] || refuse "the server runs PostgreSQL $OLD_MAJOR, $IMAGE is $NEW_MAJOR: nothing to move (a newer build of the same release is DB_IMAGE and the maintenance window)"
  [ "$NEW_MAJOR" -ge 18 ] || refuse "this script places the data as the images from 18 on do"
  KEY="pgdata$NEW_MAJOR"
  # asked as the .env will say after the move: compose names only the volumes a service uses (found on the server,
  # 2026-11-30: without the lines "config --volumes" does not list pgdata18)
  DB_VOLUME="$KEY" DB_DATA_PATH=/var/lib/postgresql $C config --volumes | tr -d '\r' | grep -qx "$KEY" \
    || refuse "compose.yaml declares no volume $KEY: add it under volumes"
  VOLUME="${PROJECT}_$KEY"
  TMP="${PROJECT}-pg-major"
  DATABASES=$(databases)
  [ -n "$DATABASES" ] || refuse "the server names no database"
  SIZE=$(old_psql -d askurious -c "SELECT sum(pg_database_size(oid))::bigint FROM pg_database" | tr -d '[:space:]')
  FREE=$(df --output=avail -B1 "$(docker info -f '{{.DockerRootDir}}')" | tail -n 1 | tr -d '[:space:]')
  LOCALE=$(old_psql -d askurious -F ' ' -c "SELECT pg_encoding_to_char(encoding), datcollate, datctype FROM pg_database WHERE datname = 'template0'" | tr -d '\r')
  [[ "$LOCALE" =~ ^[A-Za-z0-9_]+\ [A-Za-z0-9_.@-]+\ [A-Za-z0-9_.@-]+$ ]] || refuse "unexpected encoding or locale of the old server"
}
report() {
  say "running: PostgreSQL $OLD_MAJOR in the volume $(env_value DB_VOLUME | sed 's/^$/pgdata/'), image $(env_value DB_IMAGE | sed 's/^$/(compose default)/')"
  say "target:  PostgreSQL $NEW_MAJOR, $IMAGE, volume $VOLUME at /var/lib/postgresql"
  say "databases: $(echo $DATABASES)"
  say "size of the data: $((SIZE / 1048576)) MB; free where Docker keeps its volumes: $((FREE / 1048576)) MB"
  say "encoding and locale: $LOCALE"
}
enough_disk() { [ "$FREE" -gt $((SIZE * 3 / 2 + 1073741824)) ] || refuse "not enough free disk for a second copy of the data (needed: one and a half times its size and 1 GB)"; }

start_new() {  # start_new <volume>: an empty cluster of the new release in a container no one else reaches
  local volume=$1 password i
  read -r enc collate ctype <<< "$LOCALE"
  password=$(env_value POSTGRES_PASSWORD)
  [ -n "$password" ] || refuse "no POSTGRES_PASSWORD in the .env (the image wants one to set up a cluster)"
  docker rm -f "$TMP" >/dev/null 2>&1 || true
  POSTGRES_PASSWORD=$password docker run -d --name "$TMP" --network none --security-opt no-new-privileges:true \
    --shm-size 256m -v "$volume:/var/lib/postgresql" -e POSTGRES_USER=askurious -e POSTGRES_DB=postgres \
    -e POSTGRES_PASSWORD -e POSTGRES_INITDB_ARGS="--encoding=$enc --lc-collate=$collate --lc-ctype=$ctype" \
    "$IMAGE" postgres -c checkpoint_timeout=30min -c maintenance_work_mem=1GB -c synchronous_commit=off \
    -c autovacuum=off >/dev/null   # for the copy only, and none that the cluster's own files set (the comparison)
  for i in $(seq 1 180); do  # over TCP: while the image sets the cluster up the server listens on its socket only
    if docker exec "$TMP" pg_isready -q -h 127.0.0.1 -U askurious -d postgres 2>/dev/null; then return 0; fi
    [ -n "$(docker ps -q -f "name=^${TMP}$")" ] || { docker logs --tail 20 "$TMP" >&2 || true; refuse "the new server stopped while starting (above)"; }
    sleep 1
  done
  refuse "the new server did not start within 180 s"
}
copy() {  # everything of the old server into the new one; the one error allowed: the superuser is there already
  local started=$SECONDS errors
  say "copying (pg_dumpall of PostgreSQL $OLD_MAJOR into PostgreSQL $NEW_MAJOR)"
  $C exec -T db pg_dumpall -U askurious | docker exec -i "$TMP" psql -U askurious -d postgres -X -q \
    > "$WORK/restore.out" 2> "$WORK/restore.err" || { tail -n 5 "$WORK/restore.err" >&2; refuse "the copy broke off"; }
  errors=$(grep -E '(ERROR|FATAL|PANIC):' "$WORK/restore.err" | grep -v -F 'role "askurious" already exists' || true)
  if [ -n "$errors" ]; then echo "$errors" | head -n 20 >&2; refuse "the copy had errors (above)"; fi
  old_psql -d askurious -c "$CARRY_SQL" | tr -d '\r' > "$WORK/carry.sql"
  new_psql -d postgres -q -f - < "$WORK/carry.sql" >/dev/null
  say "copied in $((SECONDS - started)) s, $(wc -l < "$WORK/carry.sql") statements more for rights on databases and locked passwords; statistics for the planner"
  docker exec "$TMP" vacuumdb -U askurious --all --analyze-only --jobs 4 >/dev/null
  say "analysed, $((SECONDS - started)) s since the copy began"
}
new_volume() {  # as compose would create it, so that compose takes it as its own
  docker volume inspect "$1" >/dev/null 2>&1 && refuse "the volume $1 is there already: a move before? Look into it (docker volume inspect $1); nothing changed"
  docker volume create --label com.docker.compose.project="$PROJECT" --label com.docker.compose.volume="$2" \
    --label com.docker.compose.version="$(docker compose version --short)" "$1" >/dev/null
}
set_env() {  # set_env KEY value ...: the lines in the .env, written into the file there is (it may be a link)
  local tmp key
  tmp=$(mktemp "$WORK/env.XXXXXX")
  cp .env "$tmp"
  while [ $# -ge 2 ]; do
    key=$1
    grep -v "^$key=" "$tmp" > "$tmp.next" || true
    [ -z "$2" ] || echo "$key=$2" >> "$tmp.next"
    mv "$tmp.next" "$tmp"
    shift 2
  done
  cat "$tmp" > .env
  rm -f "$tmp"
}
clients() {  # the services that hold connections to the database: all but the database, nginx (the maintenance
  # page), the status page, certbot, and those that only ever talk to the app: the Rechenknechte and WhisperX (its
  # models take long to load, and restart.sh gives it 120 s). Should one be missing here, the count of open
  # connections after the stop refuses the move
  $C ps --services --status running 2>/dev/null | tr -d '\r' \
    | grep -v -x -E 'db|nginx|status|certbot|whisper|compute|brand-compute' || true
}
lock() {
  mkdir -p "$HOME/askurious-env"
  mkdir "$RESTART_LOCK" 2>/dev/null || refuse "a restart is running or restart.lock needs checking. Nothing changed."
  LOCKED=1
}
unlock() { [ -z "${LOCKED:-}" ] || rmdir "$RESTART_LOCK" 2>/dev/null || true; LOCKED=""; }
db_up() {  # the database container as compose.yaml and the .env name it now (as restart.sh in the maintenance window)
  if [ "$ISOLATION_ACTIVE" = 1 ]; then
    COMPOSE_FILE="$COMPOSE_FILE:$PWD/isolation/transition.yaml" $C up -d --no-deps --wait db
  else
    $C up -d --no-deps --wait db
  fi
}

WORK=$(mktemp -d)
STOPPED=""; SWITCHED=""; MADE_VOLUME=""; PAGE=""; LOCKED=""; TMP=""
cleanup() {
  local rc=$?
  trap - EXIT
  [ -z "$TMP" ] || docker rm -f -v "$TMP" >/dev/null 2>&1 || true
  if [ "$rc" != 0 ] && [ -z "$SWITCHED" ]; then
    # nothing was switched: the old database goes on as it was
    [ -z "$MADE_VOLUME" ] || docker volume rm "$MADE_VOLUME" >/dev/null 2>&1 || true
    if [ -n "$STOPPED" ]; then
      echo "pg-major.sh: stopped before the switch. The app containers start again on the old database." >&2
      $C start $STOPPED >/dev/null 2>&1 || echo "pg-major.sh: they did not start: SKIP_BACKUP=1 ./restart.sh --no-build" >&2
    fi
    if [ -n "$PAGE" ]; then
      WARTUNG_STILL=1 ./wartung.sh aus alle >/dev/null 2>&1 || true
      ./alarm.sh "Database move stopped before the switch: the old database runs as before, maintenance page off" || true
    fi
  fi
  rm -rf "$WORK"
  unlock
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP

case "${1:-}" in
  check)
    facts "${2:-}"; report; enough_disk
    docker volume inspect "$VOLUME" >/dev/null 2>&1 && refuse "the volume $VOLUME is there already"
    say "nothing changed. Next: ./pg-major.sh probe $IMAGE (a rehearsal while everything runs)"
    ;;
  probe)
    facts "${2:-}"; report; enough_disk
    PROBE="${PROJECT}_pg-major-probe"
    docker volume rm "$PROBE" >/dev/null 2>&1 || true
    docker volume create "$PROBE" >/dev/null
    MADE_VOLUME=$PROBE
    start_new "$PROBE"
    copy
    say "comparing (without the numbers of rows and the sequences: people are working meanwhile)"
    fingerprint old "$WORK/old"; fingerprint new "$WORK/new"
    if compare "$WORK/old" "$WORK/new" live; then say "the copy holds what the server holds ($(wc -l < "$WORK/old") lines compared)"
    else docker rm -f -v "$TMP" >/dev/null 2>&1 || true; refuse "the copy differs from the server (above); the rehearsal's container and volume are removed"; fi
    say "PostgreSQL $(docker exec "$TMP" psql -U askurious -d postgres -AtX -c 'SHOW server_version' | tr -d '\r'), data checksums $(docker exec "$TMP" psql -U askurious -d postgres -AtX -c 'SHOW data_checksums' | tr -d '\r')"
    docker rm -f -v "$TMP" >/dev/null; TMP=""
    docker volume rm "$PROBE" >/dev/null; MADE_VOLUME=""
    say "rehearsal done, nothing changed on the server. The move takes about that long plus the restart of the containers."
    ;;
  move)
    facts "${2:-}"; report; enough_disk
    [ ! -e "$BEFORE" ] || refuse "$BEFORE is there: a move already happened (or stopped half way). Look into it first."
    docker volume inspect "$VOLUME" >/dev/null 2>&1 && refuse "the volume $VOLUME is there already: a move before? Look into it (docker volume inspect $VOLUME) and remove it first; nothing changed"
    lock
    say "backup first (backup.sh)"
    ./backup.sh
    say "maintenance page on both sides for at most $MINUTES minutes"
    WARTUNG_STILL=1 ./wartung.sh an alle "$MINUTES" "Datenbank-Umzug" >/dev/null; PAGE=1
    ./alarm.sh "Database move to PostgreSQL $NEW_MAJOR started: maintenance page on both sides" || true
    STOPPED=$(clients | tr '\n' ' ')
    say "stopping the app containers: $STOPPED"
    [ -z "$STOPPED" ] || $C stop $STOPPED >/dev/null
    left=$(old_psql -d askurious -c "SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()" | tr -d '[:space:]')
    [ "$left" = 0 ] || refuse "$left connections to the database are still open (who? pg_stat_activity)"
    new_volume "$VOLUME" "$KEY"; MADE_VOLUME=$VOLUME
    start_new "$VOLUME"
    copy
    say "comparing the old server and the copy"
    fingerprint old "$WORK/old"; fingerprint new "$WORK/new"
    compare "$WORK/old" "$WORK/new" || refuse "the copy differs from the old server (above)"
    say "equal: $(wc -l < "$WORK/old") lines, every table's number of rows among them"
    docker stop -t 300 "$TMP" >/dev/null   # a clean shutdown: everything on disk
    docker rm -v "$TMP" >/dev/null; TMP=""
    # --- the switch: from here on a failure leaves the lines of before in $BEFORE and says how to go back
    { echo "DB_IMAGE=$(env_value DB_IMAGE)"; echo "DB_VOLUME=$(env_value DB_VOLUME)"; echo "DB_DATA_PATH=$(env_value DB_DATA_PATH)"; } > "$BEFORE"
    SWITCHED=1
    set_env DB_IMAGE "$IMAGE" DB_VOLUME "$KEY" DB_DATA_PATH /var/lib/postgresql
    say "the .env names the new image and volume; the database container starts on them"
    if ! db_up; then
      echo "pg-major.sh: the database did not start on the new volume. Going back to the old one." >&2
      set_env DB_IMAGE "$(sed -n 's/^DB_IMAGE=//p' "$BEFORE")" DB_VOLUME "$(sed -n 's/^DB_VOLUME=//p' "$BEFORE")" \
        DB_DATA_PATH "$(sed -n 's/^DB_DATA_PATH=//p' "$BEFORE")"
      rm -f "$BEFORE"
      db_up
      $C start $STOPPED >/dev/null
      WARTUNG_STILL=1 ./wartung.sh aus alle >/dev/null || true
      ./alarm.sh "Database move to PostgreSQL $NEW_MAJOR failed: back on the old database, the new volume $VOLUME is kept for a look" || true
      exit 1
    fi
    now=$(old_psql -d askurious -c "SELECT current_setting('server_version_num')::int / 10000" | tr -d '[:space:]')
    [ "$now" = "$NEW_MAJOR" ] || refuse "the database container answers as PostgreSQL $now, not $NEW_MAJOR. Way back: ./pg-major.sh back --lose-everything-since-the-move"
    say "PostgreSQL $NEW_MAJOR runs; the containers start (restart.sh, as in the maintenance window)"
    unlock
    if ! SKIP_BACKUP=1 ISOLATION_MAINTENANCE=1 ./restart.sh --no-build; then
      ./alarm.sh "Database moved to PostgreSQL $NEW_MAJOR, but restart.sh stopped: see its output" || true
      refuse "the database is moved and compared, but restart.sh stopped (above). Once its reason is gone: SKIP_BACKUP=1 ISOLATION_MAINTENANCE=1 ./restart.sh --no-build. Way back: ./pg-major.sh back --lose-everything-since-the-move"
    fi
    WARTUNG_STILL=1 ./wartung.sh aus alle >/dev/null || true
    ./alarm.sh "Database moved to PostgreSQL $NEW_MAJOR; the old volume stays as the way back" || true
    say "done. The old volume stays untouched: ${PROJECT}_$(sed -n 's/^DB_VOLUME=//p' "$BEFORE" | sed 's/^$/pgdata/')."
    say "A dump of now (./backup.sh) is the first one of the new server; remove the old volume by hand in two weeks."
    ;;
  back)
    [ "${2:-}" = --lose-everything-since-the-move ] || refuse "back needs --lose-everything-since-the-move: what was written since the move stays in the new volume only"
    [ -f "$BEFORE" ] || refuse "no $BEFORE: no move to go back from"
    old_key=$(sed -n 's/^DB_VOLUME=//p' "$BEFORE"); old_key=${old_key:-pgdata}
    DB=$($C ps -q db 2>/dev/null || true)
    [ -n "$DB" ] || refuse "the database container does not run"
    PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$DB")
    docker volume inspect "${PROJECT}_$old_key" >/dev/null 2>&1 || refuse "the old volume ${PROJECT}_$old_key is gone"
    lock
    WARTUNG_STILL=1 ./wartung.sh an alle "$MINUTES" "Datenbank-Umzug" >/dev/null; PAGE=1
    STOPPED=$(clients | tr '\n' ' ')
    [ -z "$STOPPED" ] || $C stop $STOPPED >/dev/null
    SWITCHED=1
    set_env DB_IMAGE "$(sed -n 's/^DB_IMAGE=//p' "$BEFORE")" DB_VOLUME "$(sed -n 's/^DB_VOLUME=//p' "$BEFORE")" \
      DB_DATA_PATH "$(sed -n 's/^DB_DATA_PATH=//p' "$BEFORE")"
    db_up
    mv "$BEFORE" "$BEFORE.went-back-$(date +%Y%m%d-%H%M%S)"
    unlock
    SKIP_BACKUP=1 ISOLATION_MAINTENANCE=1 ./restart.sh --no-build
    WARTUNG_STILL=1 ./wartung.sh aus alle >/dev/null || true
    ./alarm.sh "Database back on the old volume and image (pg-major.sh back)" || true
    say "back on ${PROJECT}_$old_key. The volume of the newer release is kept; remove it before the next move."
    ;;
  *)
    echo "usage: $0 check|probe|move <image> | back --lose-everything-since-the-move" >&2; exit 2 ;;
esac
