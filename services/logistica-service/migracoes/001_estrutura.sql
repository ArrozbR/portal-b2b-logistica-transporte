-- =============================================================================
-- logistica-service | 001: estrutura no modelo do grupo de Banco de Dados (L25)
--
-- Cópia da parte "schema logistica" da migração 010_logistica_transportadoras.sql
-- do BDSD, que é a que vale no banco da AWS. Antes, este schema tinha a solicitação,
-- a cotação e a entrega completas (migrações 001 a 009, no histórico do git); o grupo
-- de Banco moveu o que é de todos para o public:
--   solicitação  → public.solicitacao_frete  + logistica.solicitacao_frete_detalhe
--   cotação      → public.cotacao_frete      + transportadoras.cotacao_frete_detalhe
--   pedido, produto, comprador, fornecedor e valor → public.pedido e public.produto
--   origem e destino → public.endereco
-- O que pode ser calculado (rodada, posição, progresso, pontualidade) não tem coluna:
-- sai das consultas (logistica/consultas.py).
--
-- Executado como portal_ddl, dono do schema. O serviço conecta como svc_logistica.
-- Ao mudar esta estrutura, combine antes com o grupo de Banco: na AWS, só a
-- migração deles muda o banco.
-- =============================================================================

-- Dados da solicitação que o public não tem. aberta_em = data_solicitacao,
-- prazo_decisao_em = data_limite, status em public.solicitacao_frete.status. Origem e destino
-- são public.endereco (cidade, estado, latitude, longitude) por origem_id e destino_id; a rodada
-- é a ordem da solicitação entre as do mesmo pedido, por data_solicitacao.
CREATE TABLE logistica.solicitacao_frete_detalhe (
    solicitacao_frete_id  UUID          PRIMARY KEY REFERENCES public.solicitacao_frete (id),
    peso_kg               NUMERIC(13,3) NOT NULL CHECK (peso_kg > 0),
    distancia_km          NUMERIC(8,1)  NOT NULL,
    data_entrega_desejada DATE,
    rodada_ate            TIMESTAMPTZ   NOT NULL,  -- hora real
    cotacao_escolhida_id  UUID          REFERENCES public.cotacao_frete (id),
    criterio              VARCHAR(30)   CHECK (criterio IN ('ESCOLHA_COMPRADOR', 'AUTOMATICO_MENOR_PRECO')),
    escolhida_por         VARCHAR(64),             -- NULL = escolha automática
    escolhida_em          TIMESTAMPTZ,             -- hora do módulo
    correlation_id        VARCHAR(128)
);
CREATE INDEX solicitacao_frete_rodada ON logistica.solicitacao_frete_detalhe (rodada_ate);

-- Entrega. Pedido sai da solicitação e transportadora da cotação; posição, progresso e
-- última sequência saem de evento_rastreio; ocorrência, de logistica.ocorrencia; no prazo e
-- atraso, de entregue_em e da data prevista da cotação. Motorista e veículo chegam por evento
-- do transportadoras-service (só a CNH mascarada).
CREATE TABLE logistica.entrega (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    solicitacao_id          UUID         NOT NULL REFERENCES public.solicitacao_frete (id),
    tentativa               INT          NOT NULL CHECK (tentativa >= 1),
    cotacao_id              UUID         NOT NULL REFERENCES public.cotacao_frete (id),
    status                  VARCHAR(24)  NOT NULL
                            CHECK (status IN ('AGUARDANDO_ALOCACAO', 'AGUARDANDO_COLETA', 'EM_TRANSITO',
                                              'ENTREGUE', 'RECUSADA', 'CANCELADA')),
    motorista_nome          VARCHAR(200),
    motorista_telefone      VARCHAR(30),
    motorista_cnh_mascarada VARCHAR(20),
    veiculo_placa           VARCHAR(8),
    veiculo_tipo            VARCHAR(30),
    rota                    JSONB,
    coleta_prevista         TIMESTAMPTZ,
    coletada_em             TIMESTAMPTZ,
    previsao_chegada        TIMESTAMPTZ,
    entregue_em             TIMESTAMPTZ,
    criado_em               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    atualizado_em           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_entrega_solicitacao_tentativa UNIQUE (solicitacao_id, tentativa)
);

-- Linha do tempo da entrega: um registro por rastreio_atualizado.
CREATE TABLE logistica.evento_rastreio (
    entrega_id  UUID         NOT NULL REFERENCES logistica.entrega (id),
    sequencia   INT          NOT NULL,
    tipo        VARCHAR(30)  NOT NULL,
    descricao   VARCHAR(300) NOT NULL,
    lat         NUMERIC(9,6),
    lon         NUMERIC(9,6),
    progresso   NUMERIC(5,4),
    ocorrido_em TIMESTAMPTZ  NOT NULL,   -- hora do módulo
    event_id    VARCHAR(64)  NOT NULL UNIQUE,
    recebido_em TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (entrega_id, sequencia)
);

-- Ocorrências reportadas pelo comprador ou fornecedor (o pedido sai da entrega).
CREATE TABLE logistica.ocorrencia (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    entrega_id  UUID         NOT NULL REFERENCES logistica.entrega (id),
    autor_id    VARCHAR(64)  NOT NULL,
    autor_papel VARCHAR(20)  NOT NULL CHECK (autor_papel IN ('comprador', 'fornecedor')),
    tipo        VARCHAR(20)  NOT NULL DEFAULT 'OUTRO' CHECK (tipo IN ('ATRASO', 'AVARIA', 'DESVIO_ROTA', 'OUTRO')),
    descricao   VARCHAR(500) NOT NULL,
    ocorrida_em TIMESTAMPTZ  NOT NULL,   -- hora do módulo
    criado_em   TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ocorrencia_entrega ON logistica.ocorrencia (entrega_id, ocorrida_em);

-- Notificações no portal, endereçadas à empresa.
CREATE TABLE logistica.notificacao (
    id             UUID          PRIMARY KEY DEFAULT gen_random_uuid(),
    empresa_id     UUID          NOT NULL,
    papel          VARCHAR(20)   NOT NULL CHECK (papel IN ('comprador', 'fornecedor')),
    tipo           VARCHAR(40)   NOT NULL,
    titulo         VARCHAR(200)  NOT NULL,
    mensagem       VARCHAR(1000) NOT NULL,
    pedido_id      UUID,
    solicitacao_id UUID,
    lida           BOOLEAN       NOT NULL DEFAULT FALSE,
    criada_em      TIMESTAMPTZ   NOT NULL,   -- hora do módulo
    criado_em_real TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX notificacao_caixa ON logistica.notificacao (empresa_id, papel, lida, criada_em DESC);

-- Cancelamento que chegou antes do pedido_criado.
CREATE TABLE logistica.pedido_cancelado (
    pedido_id    UUID        PRIMARY KEY,
    cancelado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Partes do pedido de leilão que chegam em eventos sem ordem garantida.
CREATE TABLE logistica.pedido_aguardando (
    pedido_id      UUID         PRIMARY KEY,
    pedido         JSONB,
    fechamento     JSONB,
    correlation_id VARCHAR(128),
    recebido_em    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    atualizado_em  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE logistica.relogio (
    id           SMALLINT      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    base_real    TIMESTAMPTZ   NOT NULL,
    base_virtual TIMESTAMPTZ   NOT NULL,
    fator        NUMERIC(10,2) NOT NULL CHECK (fator > 0),
    versao       INT           NOT NULL
);

CREATE TABLE logistica.outbox (
    seq          BIGSERIAL    PRIMARY KEY,
    event_id     VARCHAR(64)  NOT NULL UNIQUE,
    topico       VARCHAR(100) NOT NULL,
    chave        VARCHAR(100) NOT NULL,
    envelope     JSONB        NOT NULL,
    criado_em    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    publicado_em TIMESTAMPTZ
);
CREATE INDEX outbox_pendentes ON logistica.outbox (seq) WHERE publicado_em IS NULL;

CREATE TABLE logistica.processed_events (
    event_id     VARCHAR(64)  PRIMARY KEY,
    topico       VARCHAR(100),
    processed_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE logistica.idempotency_keys (
    key              VARCHAR(128) PRIMARY KEY,
    response_payload JSONB        NOT NULL,
    criado_em        TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Permissões, como na 010: só DML no próprio schema, sem CREATE. O transportadoras-service
-- lê o detalhe da solicitação (peso, distância e data desejada), que completa a linha do public.
GRANT USAGE ON SCHEMA logistica TO svc_logistica;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA logistica TO svc_logistica;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA logistica TO svc_logistica;
GRANT USAGE ON SCHEMA logistica TO svc_transportadoras;
GRANT SELECT ON logistica.solicitacao_frete_detalhe TO svc_transportadoras;
