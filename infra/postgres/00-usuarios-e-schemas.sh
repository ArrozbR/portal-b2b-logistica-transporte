#!/bin/bash
# Cria os usuários e os schemas, no mesmo padrão do banco da AWS (grupo de Banco, BDSD):
#   portal_admin          dono das tabelas do public (é o usuário do contêiner)
#   portal_ddl            dono dos schemas logistica e transportadoras; roda as nossas migrações
#   svc_logistica         usado pelo logistica-service
#   svc_transportadoras   usado pelo transportadoras-service
#   svc_pedidos           SOMENTE DESENVOLVIMENTO: usado pelo pedidos-falso, que faz o papel do
#                         grupo de Pedidos e grava o pedido em public.pedido (D23)
# As senhas vêm das variáveis de ambiente do docker-compose (arquivo .env).
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v ddl_senha="$PORTAL_DDL_SENHA" \
    -v logistica_senha="$SVC_LOGISTICA_SENHA" \
    -v transportadoras_senha="$SVC_TRANSPORTADORAS_SENHA" \
    -v pedidos_senha="$SVC_PEDIDOS_SENHA" <<'SQL'
CREATE ROLE portal_ddl WITH LOGIN PASSWORD :'ddl_senha';
CREATE ROLE svc_logistica WITH LOGIN PASSWORD :'logistica_senha' CONNECTION LIMIT 12;
CREATE ROLE svc_transportadoras WITH LOGIN PASSWORD :'transportadoras_senha' CONNECTION LIMIT 12;
CREATE ROLE svc_pedidos WITH LOGIN PASSWORD :'pedidos_senha' CONNECTION LIMIT 6;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Na AWS, quem cria os schemas é quem executa a migração 010 do BDSD (portal_ddl não tem
-- CREATE no banco). Aqui, este script faz esse papel.
CREATE SCHEMA logistica AUTHORIZATION portal_ddl;
CREATE SCHEMA transportadoras AUTHORIZATION portal_ddl;
SQL
