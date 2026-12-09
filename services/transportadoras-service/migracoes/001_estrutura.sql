-- =============================================================================
-- transportadoras-service | 001: estrutura no modelo do grupo de Banco de Dados (L25)
--
-- Cópia da parte "schema transportadoras" da migração 010_logistica_transportadoras.sql
-- do BDSD, que é a que vale no banco da AWS. Antes, este schema tinha a transportadora,
-- a cópia da solicitação e as cotações completas (migrações 001 a 006, no histórico do
-- git); o grupo de Banco moveu o que é de todos para o public:
--   transportadora → public.transportadora + transportadora_detalhe (nome e telefone em public.empresa)
--   cotação        → public.cotacao_frete  + cotacao_frete_detalhe
--   solicitação    → lida de public.solicitacao_frete e logistica.solicitacao_frete_detalhe
-- O que pode ser calculado (pedido e transportadora da viagem, no prazo, atraso) não tem
-- coluna: sai das consultas (transportadoras/consultas.py).
--
-- Executado como portal_ddl, dono do schema. O serviço conecta como svc_transportadoras.
-- Ao mudar esta estrutura, combine antes com o grupo de Banco: na AWS, só a
-- migração deles muda o banco.
-- =============================================================================

-- Dados da transportadora que o public não tem (nome e telefone ficam em public.empresa).
CREATE TABLE transportadoras.transportadora_detalhe (
    transportadora_id UUID          PRIMARY KEY REFERENCES public.transportadora (id),
    simulada          BOOLEAN       NOT NULL DEFAULT TRUE,
    tipos_carga       VARCHAR(20)[] NOT NULL,
    ufs_atendidas     CHAR(2)[],    -- NULL = atende todo o país
    prob_atraso       NUMERIC(4,3)  NOT NULL DEFAULT 0.100 CHECK (prob_atraso BETWEEN 0 AND 1)
);

-- Parâmetros do motor de cotação.
CREATE TABLE transportadoras.regra_cotacao (
    transportadora_id UUID          PRIMARY KEY REFERENCES public.transportadora (id),
    preco_minimo      NUMERIC(12,2) NOT NULL CHECK (preco_minimo >= 0),
    tarifa_km         NUMERIC(10,4) NOT NULL CHECK (tarifa_km >= 0),
    tarifa_ton        NUMERIC(10,4) NOT NULL CHECK (tarifa_ton >= 0),
    fator_tipo_carga  JSONB         NOT NULL DEFAULT '{}'::jsonb,
    km_por_dia        INT           NOT NULL CHECK (km_por_dia > 0),
    prazo_base_dias   INT           NOT NULL CHECK (prazo_base_dias >= 0)
);

-- Dados da cotação que o public não tem. Quem emite a cotação grava a linha de
-- public.cotacao_frete e esta (o nome da transportadora vem de public.empresa).
CREATE TABLE transportadoras.cotacao_frete_detalhe (
    cotacao_frete_id      UUID         PRIMARY KEY REFERENCES public.cotacao_frete (id),
    data_entrega_prevista DATE         NOT NULL,
    valida_ate            TIMESTAMPTZ  NOT NULL,
    origem_cotacao        VARCHAR(10)  NOT NULL CHECK (origem_cotacao IN ('SIMULADA', 'DIGITADA')),
    usuario_id            VARCHAR(64)  -- quem digitou (cotação manual)
);

-- Motoristas. Telefone e CNH são dados pessoais (LGPD).
CREATE TABLE transportadoras.motorista (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    transportadora_id UUID         NOT NULL REFERENCES public.transportadora (id),
    nome              VARCHAR(200) NOT NULL,
    telefone          VARCHAR(30),
    cnh_numero        VARCHAR(20)  NOT NULL,
    cnh_categoria     CHAR(1)      NOT NULL CHECK (cnh_categoria IN ('A', 'B', 'C', 'D', 'E')),
    cnh_validade      DATE         NOT NULL,
    ativo             BOOLEAN      NOT NULL DEFAULT TRUE,
    viagem_atual_id   UUID,        -- NULL = livre
    criado_em         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE (transportadora_id, cnh_numero)
);

CREATE TABLE transportadoras.veiculo (
    id                    UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    transportadora_id     UUID          NOT NULL REFERENCES public.transportadora (id),
    placa                 VARCHAR(8)    NOT NULL UNIQUE,
    tipo                  VARCHAR(30)   NOT NULL,
    capacidade_kg         NUMERIC(12,2) NOT NULL CHECK (capacidade_kg > 0),
    tipos_carga           VARCHAR(20)[] NOT NULL,
    categoria_cnh_exigida CHAR(1)       NOT NULL DEFAULT 'E' CHECK (categoria_cnh_exigida IN ('B', 'C', 'D', 'E')),
    ativo                 BOOLEAN       NOT NULL DEFAULT TRUE,
    viagem_atual_id       UUID,         -- NULL = livre
    criado_em             TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE INDEX motorista_livre ON transportadoras.motorista (transportadora_id) WHERE ativo AND viagem_atual_id IS NULL;
CREATE INDEX veiculo_livre   ON transportadoras.veiculo (transportadora_id)   WHERE ativo AND viagem_atual_id IS NULL;

-- Viagem simulada, uma por entrega. Pedido sai da solicitação e transportadora do motorista;
-- no prazo e atraso real saem de entregue_em e data_prometida.
CREATE TABLE transportadoras.viagem (
    id               UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    entrega_id       UUID          NOT NULL UNIQUE,  -- logistica.entrega, de outro serviço
    solicitacao_id   UUID          NOT NULL REFERENCES public.solicitacao_frete (id),
    motorista_id     UUID          NOT NULL REFERENCES transportadoras.motorista (id),
    veiculo_id       UUID          NOT NULL REFERENCES transportadoras.veiculo (id),
    rota             JSONB         NOT NULL,          -- [[lat, lon], ...]
    data_prometida   DATE,
    coleta_em        TIMESTAMPTZ   NOT NULL,          -- hora do módulo
    chegada_prevista TIMESTAMPTZ   NOT NULL,          -- hora do módulo
    atraso_horas     NUMERIC(6,1)  NOT NULL DEFAULT 0, -- sorteado no início
    atraso_revelado  BOOLEAN       NOT NULL DEFAULT FALSE,
    parada_publicada BOOLEAN       NOT NULL DEFAULT FALSE,
    marco_tempo      TIMESTAMPTZ   NOT NULL,
    marco_progresso  NUMERIC(5,4)  NOT NULL DEFAULT 0,
    progresso        NUMERIC(5,4)  NOT NULL DEFAULT 0,
    sequencia        INT           NOT NULL DEFAULT 0,
    status           VARCHAR(20)   NOT NULL CHECK (status IN ('AGENDADA', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADA')),
    proximo_passo_em TIMESTAMPTZ   NOT NULL,          -- hora real
    entregue_em      TIMESTAMPTZ,
    correlation_id   VARCHAR(128),
    criado_em        TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX viagem_proximo_passo ON transportadoras.viagem (proximo_passo_em)
    WHERE status IN ('AGENDADA', 'EM_TRANSITO');

CREATE TABLE transportadoras.relogio (
    id           SMALLINT      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    base_real    TIMESTAMPTZ   NOT NULL,
    base_virtual TIMESTAMPTZ   NOT NULL,
    fator        NUMERIC(10,2) NOT NULL CHECK (fator > 0),
    versao       INT           NOT NULL
);

CREATE TABLE transportadoras.outbox (
    seq          BIGSERIAL    PRIMARY KEY,
    event_id     VARCHAR(64)  NOT NULL UNIQUE,
    topico       VARCHAR(100) NOT NULL,
    chave        VARCHAR(100) NOT NULL,
    envelope     JSONB        NOT NULL,
    criado_em    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    publicado_em TIMESTAMPTZ
);
CREATE INDEX outbox_pendentes ON transportadoras.outbox (seq) WHERE publicado_em IS NULL;

CREATE TABLE transportadoras.processed_events (
    event_id     VARCHAR(64)  PRIMARY KEY,
    topico       VARCHAR(100),
    processed_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Permissões, como na 010: só DML no próprio schema, sem CREATE. O logistica-service lê o
-- detalhe da cotação (data prevista, validade e origem), que completa a linha do public.
GRANT USAGE ON SCHEMA transportadoras TO svc_transportadoras;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA transportadoras TO svc_transportadoras;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA transportadoras TO svc_transportadoras;
GRANT USAGE ON SCHEMA transportadoras TO svc_logistica;
GRANT SELECT ON transportadoras.cotacao_frete_detalhe TO svc_logistica;
