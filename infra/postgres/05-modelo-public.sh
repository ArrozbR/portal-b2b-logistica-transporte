#!/bin/bash
# Monta o schema public como ele está no banco da AWS (grupo de Banco, BDSD), só com as
# tabelas que os nossos serviços usam, e os dados de demonstração dos outros grupos
# (empresas, produtos). Roda como portal_admin, que é o dono do public na AWS.
# As permissões repetem as da Infra (database/permissions/01_roles_e_permissoes.sql do kit):
# todo serviço tem SELECT, INSERT, UPDATE e DELETE nas tabelas do public.
set -euo pipefail

for arquivo in /public/*.sql; do
    echo "==> Aplicando $arquivo"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$arquivo"
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
GRANT USAGE ON SCHEMA public TO svc_logistica, svc_transportadoras, svc_pedidos;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public
    TO svc_logistica, svc_transportadoras, svc_pedidos;
-- A migração 010 do BDSD dá ao portal_ddl o REFERENCES de que ele precisa para criar as
-- chaves estrangeiras dos nossos schemas para o public.
GRANT REFERENCES ON public.solicitacao_frete, public.cotacao_frete, public.transportadora TO portal_ddl;
SQL
