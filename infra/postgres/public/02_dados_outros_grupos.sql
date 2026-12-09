-- =============================================================================
-- SOMENTE DESENVOLVIMENTO: dados que, na AWS, são gravados pelos outros grupos.
--   empresas  → Identity-Service (grupo de Autenticação), migrações 015 e 016 do BDSD
--   produtos  → produtos-service (grupo de Fornecimento e Produtos)
-- São as empresas dos usuários de demonstração do "Usuários falso" e um produto por
-- tipo de transporte, usado pelo "Pedidos falso". Dados fictícios. Os ids são os de
-- comum/comum/demonstracao.py. As empresas das transportadoras ficam no seed do
-- transportadoras-service (migracoes/900_seed_desenvolvimento.sql).
-- =============================================================================
BEGIN;

INSERT INTO public.empresa (id, razao_social, nome_fantasia, cnpj, email, telefone, senha_hash) VALUES
    ('c0000000-0000-4000-8000-000000000001', 'AgroBrasil Compras Ltda', 'AgroBrasil Compras',
     '00000000000101', 'comprador@demo.grupo5', '(11) 3000-0001', 'sem-login-local'),
    ('f0000000-0000-4000-8000-000000000001', 'Fazenda Boa Safra Ltda', 'Fazenda Boa Safra',
     '00000000000201', 'fornecedor@demo.grupo5', '(66) 3000-0002', 'sem-login-local'),
    ('a0000000-0000-4000-8000-000000000001', 'Portal B2B', 'Portal B2B',
     '00000000000301', 'admin@demo.grupo5', NULL, 'sem-login-local');

INSERT INTO public.categoria_produto (id, nome, descricao) VALUES
    ('ca000000-0000-4000-8000-000000000001', 'Agronegócio', 'Produtos de demonstração do grupo 5');

INSERT INTO public.produto (id, categoria_id, nome, unidade_medida, tipo_transporte_necessario) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'ca000000-0000-4000-8000-000000000001', 'Soja em grão', 'KG', 'GRANEL'),
    ('b0000000-0000-4000-8000-000000000002', 'ca000000-0000-4000-8000-000000000001', 'Carne bovina congelada', 'KG', 'REFRIGERADO'),
    ('b0000000-0000-4000-8000-000000000003', 'ca000000-0000-4000-8000-000000000001', 'Fertilizante ensacado', 'KG', 'CARGA_SECA'),
    ('b0000000-0000-4000-8000-000000000004', 'ca000000-0000-4000-8000-000000000001', 'Defensivo agrícola', 'KG', 'PERIGOSO');

COMMIT;
