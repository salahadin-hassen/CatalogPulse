#!/usr/bin/env bash
# Isolated, user-owned PostgreSQL cluster for local CatalogPulse development.
# Lives in .devdb/ (git-ignored), listens on 127.0.0.1:5434, trust auth for
# the local role "catalogpulse". Does not touch any other cluster on the host.
#
#   scripts/dev-db.sh init    # create cluster + catalogpulse and catalogpulse_test databases
#   scripts/dev-db.sh start
#   scripts/dev-db.sh stop
#   scripts/dev-db.sh status
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/.devdb/data"
PORT="${CATALOGPULSE_DB_PORT:-5434}"
PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)}"
if [[ -z "$PGBIN" || ! -x "$PGBIN/pg_ctl" ]]; then
  echo "PostgreSQL server binaries not found; set PGBIN=/path/to/postgresql/bin" >&2
  exit 1
fi

start() {
  "$PGBIN/pg_ctl" -D "$DATA" -l "$ROOT/.devdb/postgres.log" \
    -o "-p $PORT -k $ROOT/.devdb -c listen_addresses=127.0.0.1" -w start
}

case "${1:-}" in
  init)
    if [[ -d "$DATA" ]]; then echo "cluster already exists at $DATA"; exit 0; fi
    mkdir -p "$ROOT/.devdb"
    "$PGBIN/initdb" -D "$DATA" -U catalogpulse --auth=trust -E UTF8 >/dev/null
    start
    "$PGBIN/createdb" -h 127.0.0.1 -p "$PORT" -U catalogpulse catalogpulse
    "$PGBIN/createdb" -h 127.0.0.1 -p "$PORT" -U catalogpulse catalogpulse_test
    echo "ready: postgresql+psycopg://catalogpulse@127.0.0.1:$PORT/catalogpulse"
    ;;
  start) start ;;
  stop) "$PGBIN/pg_ctl" -D "$DATA" -w stop ;;
  status) "$PGBIN/pg_ctl" -D "$DATA" status ;;
  *) echo "usage: $0 init|start|stop|status" >&2; exit 2 ;;
esac
