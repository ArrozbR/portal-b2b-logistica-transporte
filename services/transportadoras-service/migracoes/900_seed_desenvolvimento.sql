-- =============================================================================
-- transportadoras-service | dados de exemplo para desenvolvimento e demonstração
-- Cinco transportadoras simuladas com perfis diferentes (arquitetura, seção 5.4).
-- Os nomes, CNPJs e e-mails são fictícios. NÃO aplicar no banco da AWS sem combinar
-- com o grupo de Banco de Dados (proposta enviada na issue #7 do nosso repositório).
--
-- No modelo do grupo de Banco (L25), a transportadora precisa de uma empresa em
-- public.empresa (nome e telefone ficam lá). Na AWS, as empresas são gravadas pelo
-- Identity-Service; estas cinco não existem lá, então o seed grava as empresas também.
-- A transportadora usa o mesmo id da empresa (comum/comum/demonstracao.py).
-- =============================================================================

INSERT INTO public.empresa (id, razao_social, nome_fantasia, cnpj, email, telefone, senha_hash) VALUES
    ('e0000000-0000-4000-8000-000000000001', 'Expressa Cargas Rápidas Ltda', 'Expressa Cargas Rápidas',
     '00000000000401', 'expressa@demo.grupo5', '(11) 4000-1001', 'sem-login-local'),
    ('e0000000-0000-4000-8000-000000000002', 'Econômica Transportes Ltda', 'Econômica Transportes',
     '00000000000402', 'economica@demo.grupo5', '(11) 4000-1002', 'sem-login-local'),
    ('e0000000-0000-4000-8000-000000000003', 'Graneleira Centro-Oeste Ltda', 'Graneleira Centro-Oeste',
     '00000000000403', 'graneleira@demo.grupo5', '(65) 4000-1003', 'sem-login-local'),
    ('e0000000-0000-4000-8000-000000000004', 'Frio Sul Refrigerados Ltda', 'Frio Sul Refrigerados',
     '00000000000404', 'frio@demo.grupo5', '(41) 4000-1004', 'sem-login-local'),
    ('e0000000-0000-4000-8000-000000000005', 'Segura Cargas Especiais Ltda', 'Segura Cargas Especiais',
     '00000000000405', 'perigosos@demo.grupo5', '(31) 4000-1005', 'sem-login-local');

INSERT INTO public.transportadora (id, empresa_id, modal_transporte) VALUES
    ('e0000000-0000-4000-8000-000000000001', 'e0000000-0000-4000-8000-000000000001', 'RODOVIARIO'),
    ('e0000000-0000-4000-8000-000000000002', 'e0000000-0000-4000-8000-000000000002', 'RODOVIARIO'),
    ('e0000000-0000-4000-8000-000000000003', 'e0000000-0000-4000-8000-000000000003', 'RODOVIARIO'),
    ('e0000000-0000-4000-8000-000000000004', 'e0000000-0000-4000-8000-000000000004', 'RODOVIARIO'),
    ('e0000000-0000-4000-8000-000000000005', 'e0000000-0000-4000-8000-000000000005', 'RODOVIARIO');

INSERT INTO transportadoras.transportadora_detalhe (transportadora_id, simulada, tipos_carga, ufs_atendidas, prob_atraso)
VALUES
    ('e0000000-0000-4000-8000-000000000001', TRUE, ARRAY['CARGA_SECA', 'GRANEL'], NULL, 0.050),
    ('e0000000-0000-4000-8000-000000000002', TRUE, ARRAY['CARGA_SECA', 'GRANEL'], NULL, 0.350),
    ('e0000000-0000-4000-8000-000000000003', TRUE, ARRAY['GRANEL'], ARRAY['MT', 'GO', 'MS', 'SP', 'PR'], 0.150),
    ('e0000000-0000-4000-8000-000000000004', TRUE, ARRAY['REFRIGERADO'], NULL, 0.100),
    ('e0000000-0000-4000-8000-000000000005', TRUE, ARRAY['PERIGOSO'], NULL, 0.100);

-- fator_tipo_carga: multiplica o preço conforme a dificuldade da carga.
INSERT INTO transportadoras.regra_cotacao
    (transportadora_id, preco_minimo, tarifa_km, tarifa_ton, fator_tipo_carga, km_por_dia, prazo_base_dias)
VALUES
    ('e0000000-0000-4000-8000-000000000001', 1500.00, 3.80, 45.00, '{"GRANEL": 1.00, "CARGA_SECA": 1.10}', 750, 1),
    ('e0000000-0000-4000-8000-000000000002',  900.00, 2.60, 30.00, '{"GRANEL": 1.00, "CARGA_SECA": 1.10}', 400, 2),
    ('e0000000-0000-4000-8000-000000000003', 1100.00, 3.00, 35.00, '{"GRANEL": 1.00}',                     550, 1),
    ('e0000000-0000-4000-8000-000000000004', 2000.00, 4.50, 60.00, '{"REFRIGERADO": 1.35}',                600, 1),
    ('e0000000-0000-4000-8000-000000000005', 2500.00, 5.20, 80.00, '{"PERIGOSO": 1.60}',                   500, 2);
