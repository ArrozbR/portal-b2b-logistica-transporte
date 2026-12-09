-- =============================================================================
-- SOMENTE DESENVOLVIMENTO: as tabelas do schema public que os nossos serviços usam,
-- iguais às do banco da AWS. Fonte: 01_estrutura.sql do grupo de Banco de Dados
-- (BDSD, contrato DR-BD-002 v1.0). Na AWS, quem cria e muda estas tabelas é o grupo
-- de Banco; aqui elas existem só para o ambiente local ficar igual ao de lá (L25).
-- As tabelas do public que não usamos (perfil, demanda, fornecimento...) ficaram de fora.
-- =============================================================================
BEGIN;

CREATE TABLE public.empresa (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    razao_social VARCHAR(150) NOT NULL,
    nome_fantasia VARCHAR(150),
    cnpj VARCHAR(14) NOT NULL UNIQUE,
    email VARCHAR(150) NOT NULL UNIQUE,
    telefone VARCHAR(20),
    senha_hash VARCHAR(255) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'ATIVA',
    data_cadastro TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE public.endereco (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    empresa_id UUID NOT NULL,
    tipo VARCHAR(30),
    logradouro VARCHAR(150),
    numero VARCHAR(20),
    bairro VARCHAR(100),
    cidade VARCHAR(100),
    estado VARCHAR(2),
    cep VARCHAR(8),
    latitude DECIMAL(10,8),
    longitude DECIMAL(11,8),
    principal BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE public.categoria_produto (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    descricao VARCHAR(255),
    ativa BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE public.produto (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    categoria_id UUID NOT NULL,
    nome VARCHAR(150) NOT NULL,
    descricao VARCHAR(255),
    unidade_medida VARCHAR(30),
    tipo_transporte_necessario VARCHAR(50),
    ativo BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE public.processo_negociacao (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    produto_id UUID NOT NULL,
    modo VARCHAR(20),
    status VARCHAR(20) NOT NULL DEFAULT 'ABERTO',
    data_inicio TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    data_fim TIMESTAMPTZ,
    valor_reserva DECIMAL(18,4)
);

CREATE TABLE public.pedido (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    negociacao_id UUID NOT NULL,
    comprador_id UUID NOT NULL,
    fornecedor_id UUID NOT NULL,
    produto_id UUID NOT NULL,
    quantidade INT NOT NULL,
    valor_unitario DECIMAL(18,4) NOT NULL,
    valor_total DECIMAL(18,4) NOT NULL,
    valor_comissao DECIMAL(18,4),
    endereco_destino_id UUID,
    status VARCHAR(20),
    data_criacao TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_pedido_quantidade CHECK (quantidade > 0)
);

CREATE TABLE public.transportadora (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    empresa_id UUID NOT NULL UNIQUE,
    modal_transporte VARCHAR(30),
    raio_atendimento INT,
    cnh_antt VARCHAR(30),
    avaliacao_media DECIMAL(3,2),
    ativa BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE public.solicitacao_frete (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    pedido_id UUID NOT NULL,
    origem_id UUID NOT NULL,
    destino_id UUID NOT NULL,
    status VARCHAR(20),
    data_solicitacao TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    data_limite TIMESTAMPTZ,
    observacoes VARCHAR(255)
);

CREATE TABLE public.cotacao_frete (
    id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    solicitacao_frete_id UUID NOT NULL,
    transportadora_id UUID NOT NULL,
    valor_frete DECIMAL(18,4) NOT NULL,
    prazo_entrega_dias INT,
    status VARCHAR(20),
    data_cotacao TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    observacoes VARCHAR(255)
);

ALTER TABLE public.endereco ADD CONSTRAINT fk_endereco_empresa
    FOREIGN KEY (empresa_id) REFERENCES public.empresa (id);
ALTER TABLE public.produto ADD CONSTRAINT fk_produto_categoria
    FOREIGN KEY (categoria_id) REFERENCES public.categoria_produto (id);
ALTER TABLE public.processo_negociacao ADD CONSTRAINT fk_negociacao_produto
    FOREIGN KEY (produto_id) REFERENCES public.produto (id);
ALTER TABLE public.pedido ADD CONSTRAINT fk_pedido_negociacao
    FOREIGN KEY (negociacao_id) REFERENCES public.processo_negociacao (id);
ALTER TABLE public.pedido ADD CONSTRAINT fk_pedido_comprador
    FOREIGN KEY (comprador_id) REFERENCES public.empresa (id);
ALTER TABLE public.pedido ADD CONSTRAINT fk_pedido_fornecedor
    FOREIGN KEY (fornecedor_id) REFERENCES public.empresa (id);
ALTER TABLE public.pedido ADD CONSTRAINT fk_pedido_produto
    FOREIGN KEY (produto_id) REFERENCES public.produto (id);
ALTER TABLE public.pedido ADD CONSTRAINT fk_pedido_endereco
    FOREIGN KEY (endereco_destino_id) REFERENCES public.endereco (id);
ALTER TABLE public.transportadora ADD CONSTRAINT fk_transportadora_empresa
    FOREIGN KEY (empresa_id) REFERENCES public.empresa (id);
ALTER TABLE public.solicitacao_frete ADD CONSTRAINT fk_solicitacao_pedido
    FOREIGN KEY (pedido_id) REFERENCES public.pedido (id);
ALTER TABLE public.solicitacao_frete ADD CONSTRAINT fk_solicitacao_origem
    FOREIGN KEY (origem_id) REFERENCES public.endereco (id);
ALTER TABLE public.solicitacao_frete ADD CONSTRAINT fk_solicitacao_destino
    FOREIGN KEY (destino_id) REFERENCES public.endereco (id);
ALTER TABLE public.cotacao_frete ADD CONSTRAINT fk_cotacao_solicitacao
    FOREIGN KEY (solicitacao_frete_id) REFERENCES public.solicitacao_frete (id);
ALTER TABLE public.cotacao_frete ADD CONSTRAINT fk_cotacao_transportadora
    FOREIGN KEY (transportadora_id) REFERENCES public.transportadora (id);

CREATE INDEX idx_endereco_empresa ON public.endereco (empresa_id);
CREATE INDEX idx_produto_categoria ON public.produto (categoria_id);
CREATE INDEX idx_negociacao_produto ON public.processo_negociacao (produto_id);
CREATE INDEX idx_pedido_negociacao ON public.pedido (negociacao_id);
CREATE INDEX idx_pedido_comprador ON public.pedido (comprador_id);
CREATE INDEX idx_pedido_fornecedor ON public.pedido (fornecedor_id);
CREATE INDEX idx_pedido_produto ON public.pedido (produto_id);
CREATE INDEX idx_solicitacao_pedido ON public.solicitacao_frete (pedido_id);
CREATE INDEX idx_cotacao_solicitacao ON public.cotacao_frete (solicitacao_frete_id);
CREATE INDEX idx_cotacao_transportadora ON public.cotacao_frete (transportadora_id);

COMMIT;
