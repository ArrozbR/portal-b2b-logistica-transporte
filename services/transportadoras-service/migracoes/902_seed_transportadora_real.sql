-- =============================================================================
-- transportadoras-service | transportadora REAL de demonstração (D3)
-- Não é simulada: só cota quando alguém da empresa digita a cotação na tela
-- "Solicitações de frete". Dados fictícios. NÃO aplicar no banco da AWS: lá, uma
-- transportadora real nasce do empresa_cadastrada do Identity-Service (D28).
-- =============================================================================

INSERT INTO public.empresa (id, razao_social, nome_fantasia, cnpj, email, telefone, senha_hash) VALUES
    ('e0000000-0000-4000-8000-000000000006', 'Rodovia Sul Transportes Ltda', 'Rodovia Sul Transportes',
     '00000000000406', 'rodovia@demo.grupo5', '(41) 4000-1006', 'sem-login-local');

INSERT INTO public.transportadora (id, empresa_id, modal_transporte) VALUES
    ('e0000000-0000-4000-8000-000000000006', 'e0000000-0000-4000-8000-000000000006', 'RODOVIARIO');

INSERT INTO transportadoras.transportadora_detalhe (transportadora_id, simulada, tipos_carga, ufs_atendidas, prob_atraso)
VALUES ('e0000000-0000-4000-8000-000000000006', FALSE, ARRAY['GRANEL', 'CARGA_SECA'], NULL, 0.200);

-- A regra de cotação não é usada para cotar (a cotação é digitada); o km por
-- dia define a duração mínima da viagem simulada.
INSERT INTO transportadoras.regra_cotacao
    (transportadora_id, preco_minimo, tarifa_km, tarifa_ton, fator_tipo_carga, km_por_dia, prazo_base_dias)
VALUES
    ('e0000000-0000-4000-8000-000000000006', 1000.00, 3.20, 40.00, '{}', 600, 1);

INSERT INTO transportadoras.motorista (id, transportadora_id, nome, telefone, cnh_numero, cnh_categoria, cnh_validade)
VALUES
    ('d1000000-0000-4000-8000-000000000061', 'e0000000-0000-4000-8000-000000000006', 'Eduardo Pereira', '(41) 99877-1122', '13345678901', 'E', '2029-04-20'),
    ('d1000000-0000-4000-8000-000000000062', 'e0000000-0000-4000-8000-000000000006', 'Juliana Martins', '(41) 99766-2233', '14456789012', 'E', '2028-12-05');

INSERT INTO transportadoras.veiculo (id, transportadora_id, placa, tipo, capacidade_kg, tipos_carga, categoria_cnh_exigida)
VALUES
    ('d2000000-0000-4000-8000-000000000061', 'e0000000-0000-4000-8000-000000000006', 'RSL1A23', 'CARRETA_GRANELEIRA', 30000, ARRAY['GRANEL'], 'E'),
    ('d2000000-0000-4000-8000-000000000062', 'e0000000-0000-4000-8000-000000000006', 'RSL2B34', 'CARRETA_SIDER',      28000, ARRAY['CARGA_SECA', 'GRANEL'], 'E');
