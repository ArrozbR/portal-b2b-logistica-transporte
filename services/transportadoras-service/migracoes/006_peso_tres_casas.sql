-- =============================================================================
-- transportadoras-service | 006: peso da carga com 3 casas decimais
-- =============================================================================
-- O peso chega no solicitacao_frete_criada com as mesmas 3 casas decimais que o
-- grupo de Pedidos manda (gramas). Com 2 casas, 0,001 kg virava 0,00. Achado do
-- QA em 30/11/2026. O máximo continua o mesmo (10 dígitos antes da vírgula).

ALTER TABLE transportadoras.solicitacao_recebida ALTER COLUMN peso_kg TYPE NUMERIC(13,3);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA transportadoras TO svc_transportadoras;
