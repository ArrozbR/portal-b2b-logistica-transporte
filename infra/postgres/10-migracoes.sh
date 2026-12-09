#!/bin/bash
# Aplica as migrações dos dois serviços, em ordem. Roda só na primeira subida do Postgres
# (volume vazio). Para recriar o banco:
#   docker compose down -v && docker compose up -d --build
#
# As migrações de estrutura (0*.sql) rodam como portal_ddl, dono dos schemas, como na AWS.
# Os seeds de demonstração (9*.sql) rodam como portal_admin: eles gravam empresas e
# transportadoras no public, que na AWS só o grupo de Banco (ou o Identity) grava.
set -euo pipefail

for arquivo in /migracoes/logistica/*.sql /migracoes/transportadoras/*.sql; do
    echo "==> Aplicando $arquivo"
    case "$(basename "$arquivo")" in
        9*) papel="" ;;
        *)  papel="SET ROLE portal_ddl;" ;;
    esac
    { echo "$papel"; cat "$arquivo"; } \
        | psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"
done
