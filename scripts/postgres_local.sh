#!/usr/bin/env bash
# Sobe/para o PostgreSQL portátil usado no desenvolvimento local (Windows, sem instalador).
# Uso: scripts/postgres_local.sh start|stop|status
PG="${PG_BIN:-$HOME/tools/postgresql-18/bin}"
DATA="${PG_DATA:-$HOME/tools/pgdata-18}"
"$PG/pg_ctl" -D "$DATA" -l "$DATA/server.log" "${1:-status}"
