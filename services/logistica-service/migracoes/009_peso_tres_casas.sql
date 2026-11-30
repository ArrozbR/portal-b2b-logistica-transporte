-- =============================================================================
-- logistica-service | 009: peso da carga com 3 casas decimais
-- =============================================================================
-- O contrato do grupo de Pedidos (pedido_criado e pedido_atualizado, ESP-PED-001)
-- manda o pesoKg com até 3 casas decimais (gramas). A coluna guardava só 2: um
-- pedido de 0,001 kg virava 0,00 e era recusado pelo CHECK (peso_kg > 0). Achado
-- do QA em 30/11/2026. O máximo continua o mesmo (10 dígitos antes da vírgula).

ALTER TABLE logistica.solicitacao_frete ALTER COLUMN peso_kg TYPE NUMERIC(13,3);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA logistica TO svc_logistica;
