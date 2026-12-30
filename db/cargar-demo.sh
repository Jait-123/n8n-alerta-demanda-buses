#!/bin/sh
# Carga la demanda sintética de la demo. No se usa con datos reales.
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /semilla/2-datos.sql
