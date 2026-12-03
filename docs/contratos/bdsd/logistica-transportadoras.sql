-- =============================================================================
-- Grupo 5 (Logística e Transporte): schemas logistica e transportadoras
-- Para o migrations/ do zzMaverick/BDSD. Gerado por comum/comum/ferramentas/gerar_ddl_bdsd.py
-- a partir de services/*/migracoes/ (repositório ArrozbR/portal-b2b-logistica-transporte).
-- Não edite à mão: mude as migrações e gere de novo.
--
-- Convive com o baseline do DR-BD-002: só usa os schemas logistica e transportadoras,
-- sem chaves estrangeiras para o public. Os serviços conectam como svc_logistica e
-- svc_transportadoras e só fazem DML (SELECT, INSERT, UPDATE, DELETE).
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS logistica;
CREATE SCHEMA IF NOT EXISTS transportadoras;

-- >>> logistica-service/migracoes/001_estrutura.sql

-- =============================================================================
-- logistica-service | 001: estrutura da etapa 1
-- Executado pelo usuário portal_ddl (dono do schema). O serviço conecta como
-- svc_logistica, que só tem SELECT/INSERT/UPDATE/DELETE neste schema.
--
-- Diferente do kit: os GRANTs ficam DEPOIS do CREATE TABLE (correção do K1;
-- no kit, o GRANT vinha antes e o serviço recebia "permission denied").
-- No ambiente do kit, as tabelas solicitacao_frete e cotacao já existem com
-- menos colunas; o grupo de Banco de Dados precisa substituí-las por estas.
-- =============================================================================

CREATE TABLE logistica.solicitacao_frete (
    id                    VARCHAR(64)   PRIMARY KEY,
    pedido_id             VARCHAR(64)   NOT NULL UNIQUE,
    produto_id            VARCHAR(64)   NOT NULL,
    produto_nome          VARCHAR(200)  NOT NULL,
    valor_carga           NUMERIC(14,2) NOT NULL CHECK (valor_carga >= 0),
    comprador_id          VARCHAR(64)   NOT NULL,
    fornecedor_id         VARCHAR(64)   NOT NULL,
    tipo_carga            VARCHAR(20)   NOT NULL
                          CHECK (tipo_carga IN ('GRANEL', 'REFRIGERADO', 'CARGA_SECA', 'PERIGOSO')),
    peso_kg               NUMERIC(12,2) NOT NULL CHECK (peso_kg > 0),
    origem_cidade         VARCHAR(100)  NOT NULL,
    origem_uf             CHAR(2)       NOT NULL,
    origem_lat            NUMERIC(9,6)  NOT NULL,
    origem_lon            NUMERIC(9,6)  NOT NULL,
    destino_cidade        VARCHAR(100)  NOT NULL,
    destino_uf            CHAR(2)       NOT NULL,
    destino_lat           NUMERIC(9,6)  NOT NULL,
    destino_lon           NUMERIC(9,6)  NOT NULL,
    distancia_km          NUMERIC(8,1)  NOT NULL,
    data_coleta_prevista  DATE          NOT NULL,
    data_entrega_desejada DATE,
    aberta_em             TIMESTAMPTZ   NOT NULL,  -- hora do módulo (D18)
    rodada_ate            TIMESTAMPTZ   NOT NULL,  -- fim da rodada automática (10 s)
    prazo_decisao_em      TIMESTAMPTZ   NOT NULL,  -- fim do prazo de decisão (12 h)
    cotacao_escolhida_id  VARCHAR(64),
    criterio              VARCHAR(30)
                          CHECK (criterio IN ('ESCOLHA_COMPRADOR', 'AUTOMATICO_MENOR_PRECO')),
    status                VARCHAR(20)   NOT NULL
                          CHECK (status IN ('ABERTA', 'COTADA', 'SEM_COTACAO', 'SELECIONADA',
                                            'INDISPONIVEL', 'CANCELADA')),
    correlation_id        VARCHAR(64),
    criado_em             TIMESTAMPTZ   NOT NULL DEFAULT now(),
    atualizado_em         TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE INDEX solicitacao_frete_prazos    ON logistica.solicitacao_frete (status, prazo_decisao_em);
CREATE INDEX solicitacao_frete_rodada    ON logistica.solicitacao_frete (status, rodada_ate);
CREATE INDEX solicitacao_frete_comprador ON logistica.solicitacao_frete (comprador_id);
CREATE INDEX solicitacao_frete_fornecedor ON logistica.solicitacao_frete (fornecedor_id);

CREATE TABLE logistica.cotacao (
    id                    VARCHAR(64)   PRIMARY KEY,
    solicitacao_id        VARCHAR(64)   NOT NULL REFERENCES logistica.solicitacao_frete (id),
    transportadora_id     VARCHAR(64)   NOT NULL,
    transportadora_nome   VARCHAR(200),
    preco                 NUMERIC(12,2) NOT NULL CHECK (preco > 0),
    prazo_dias            INT           NOT NULL CHECK (prazo_dias > 0),
    data_entrega_prevista DATE,
    valida_ate            TIMESTAMPTZ,
    origem_cotacao        VARCHAR(10)   NOT NULL DEFAULT 'SIMULADA'
                          CHECK (origem_cotacao IN ('SIMULADA', 'DIGITADA')),
    observacoes           VARCHAR(500),
    status                VARCHAR(20)   NOT NULL
                          CHECK (status IN ('VALIDA', 'RECUSADA_TARDE', 'VIAGEM_RECUSADA')),
    recebida_em           TIMESTAMPTZ   NOT NULL,  -- hora do módulo
    criado_em             TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (solicitacao_id, transportadora_id)
);

ALTER TABLE logistica.solicitacao_frete
    ADD CONSTRAINT solicitacao_frete_cotacao_escolhida
    FOREIGN KEY (cotacao_escolhida_id) REFERENCES logistica.cotacao (id);

-- Na etapa 1 a entrega só existe para dar o entregaId ao frete_selecionado.
-- Motorista, posição e linha do tempo entram na etapa 3.
CREATE TABLE logistica.entrega (
    id                VARCHAR(64) PRIMARY KEY,
    pedido_id         VARCHAR(64) NOT NULL,
    tentativa         INT         NOT NULL CHECK (tentativa >= 1),
    solicitacao_id    VARCHAR(64) NOT NULL REFERENCES logistica.solicitacao_frete (id),
    cotacao_id        VARCHAR(64) NOT NULL REFERENCES logistica.cotacao (id),
    transportadora_id VARCHAR(64) NOT NULL,
    status            VARCHAR(24) NOT NULL
                      CHECK (status IN ('AGUARDANDO_ALOCACAO', 'AGUARDANDO_COLETA', 'EM_TRANSITO',
                                        'ENTREGUE', 'RECUSADA', 'CANCELADA')),
    prazo_prometido   DATE,
    criado_em         TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (pedido_id, tentativa)
);

-- Cópia local da pontualidade das transportadoras (arquitetura, seção 9.3).
CREATE TABLE logistica.desempenho_transportadora (
    transportadora_id  VARCHAR(64)   PRIMARY KEY,
    nome               VARCHAR(200),
    entregas           INT           NOT NULL DEFAULT 0,
    entregas_no_prazo  INT           NOT NULL DEFAULT 0,
    atraso_total_horas NUMERIC(12,2) NOT NULL DEFAULT 0,
    atualizado_em      TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Relógio do módulo (D18). Linha única; sem linha = hora real.
CREATE TABLE logistica.relogio (
    id           SMALLINT      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    base_real    TIMESTAMPTZ   NOT NULL,
    base_virtual TIMESTAMPTZ   NOT NULL,
    fator        NUMERIC(10,2) NOT NULL CHECK (fator > 0),
    versao       INT           NOT NULL
);

-- Outbox transacional (D13).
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

-- Eventos já consumidos (idempotência).
CREATE TABLE logistica.processed_events (
    event_id     VARCHAR(64)  PRIMARY KEY,
    topico       VARCHAR(100),
    processed_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Respostas guardadas por Idempotency-Key (rotas POST, a partir da etapa 2).
CREATE TABLE logistica.idempotency_keys (
    key              VARCHAR(128) PRIMARY KEY,
    response_payload JSONB        NOT NULL,
    criado_em        TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Permissões do serviço: só DML, só neste schema.

-- >>> logistica-service/migracoes/002_escolha_notificacoes_cancelamento.sql

-- =============================================================================
-- logistica-service | 002: etapa 2 (escolha pelo comprador, notificações,
-- cancelamento)
-- =============================================================================

-- Quem escolheu o frete (L15: o kit gravava sempre "system").
-- NULL = escolha automática por prazo vencido.
ALTER TABLE logistica.solicitacao_frete
    ADD COLUMN escolhida_por VARCHAR(64),
    ADD COLUMN escolhida_em  TIMESTAMPTZ;   -- hora do módulo

COMMENT ON COLUMN logistica.solicitacao_frete.rodada_ate IS
    'Fim da rodada automática, em HORA REAL (tempo técnico, não acelera com o relógio do módulo)';

-- Notificações no portal (D22). Endereçadas à empresa (comprador ou fornecedor).
CREATE TABLE logistica.notificacao (
    id              VARCHAR(64)  PRIMARY KEY,
    empresa_id      VARCHAR(64)  NOT NULL,
    papel           VARCHAR(20)  NOT NULL CHECK (papel IN ('comprador', 'fornecedor')),
    tipo            VARCHAR(40)  NOT NULL,
    titulo          VARCHAR(200) NOT NULL,
    mensagem        VARCHAR(1000) NOT NULL,
    pedido_id       VARCHAR(64),
    solicitacao_id  VARCHAR(64),
    lida            BOOLEAN      NOT NULL DEFAULT FALSE,
    criada_em       TIMESTAMPTZ  NOT NULL,      -- hora do módulo
    criado_em_real  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX notificacao_caixa ON logistica.notificacao (empresa_id, papel, lida, criada_em DESC);

-- Cancelamentos recebidos antes do pedido_criado. Os dois eventos vêm de
-- tópicos diferentes, e o Kafka só garante ordem dentro de uma partição de
-- um mesmo tópico: o cancelamento pode chegar primeiro.
CREATE TABLE logistica.pedido_cancelado (
    pedido_id    VARCHAR(64) PRIMARY KEY,
    cancelado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- >>> logistica-service/migracoes/003_entrega_e_rastreio.sql

-- =============================================================================
-- logistica-service | 003: etapa 3 (entrega e rastreio)
-- =============================================================================

ALTER TABLE logistica.entrega
    ADD COLUMN transportadora_nome     VARCHAR(200),
    ADD COLUMN transportadora_telefone VARCHAR(30),
    ADD COLUMN motorista_nome          VARCHAR(200),
    ADD COLUMN motorista_telefone      VARCHAR(30),   -- dado pessoal: só para comprador/fornecedor da entrega
    ADD COLUMN motorista_cnh_mascarada VARCHAR(20),   -- a CNH completa fica só com a transportadora (LGPD)
    ADD COLUMN veiculo_placa           VARCHAR(8),
    ADD COLUMN veiculo_tipo            VARCHAR(30),
    ADD COLUMN rota                    JSONB,         -- [[lat, lon], ...]
    ADD COLUMN coleta_prevista         TIMESTAMPTZ,
    ADD COLUMN coletada_em             TIMESTAMPTZ,
    ADD COLUMN previsao_chegada        TIMESTAMPTZ,
    ADD COLUMN progresso               NUMERIC(5,4)  NOT NULL DEFAULT 0,
    ADD COLUMN posicao_lat             NUMERIC(9,6),
    ADD COLUMN posicao_lon             NUMERIC(9,6),
    ADD COLUMN posicao_em              TIMESTAMPTZ,
    ADD COLUMN ultima_sequencia        INT           NOT NULL DEFAULT 0,
    ADD COLUMN com_ocorrencia          BOOLEAN       NOT NULL DEFAULT FALSE,
    ADD COLUMN entregue_em             TIMESTAMPTZ,
    ADD COLUMN no_prazo                BOOLEAN,
    ADD COLUMN atraso_horas            NUMERIC(6,1);

-- Linha do tempo da entrega: um registro por rastreio_atualizado aplicado.
CREATE TABLE logistica.evento_rastreio (
    entrega_id   VARCHAR(64)  NOT NULL REFERENCES logistica.entrega (id),
    sequencia    INT          NOT NULL,
    tipo         VARCHAR(30)  NOT NULL,
    descricao    VARCHAR(300) NOT NULL,
    lat          NUMERIC(9,6),
    lon          NUMERIC(9,6),
    progresso    NUMERIC(5,4),
    ocorrido_em  TIMESTAMPTZ  NOT NULL,   -- hora do módulo
    event_id     VARCHAR(64)  NOT NULL UNIQUE,
    recebido_em  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (entrega_id, sequencia)
);

CREATE INDEX entrega_pedido ON logistica.entrega (pedido_id, tentativa DESC);

-- >>> logistica-service/migracoes/004_ocorrencias.sql

-- =============================================================================
-- logistica-service | 004: etapa 4 (ocorrências reportadas pelo comprador ou fornecedor)
-- =============================================================================

CREATE TABLE logistica.ocorrencia (
    id           VARCHAR(64)  PRIMARY KEY,
    entrega_id   VARCHAR(64)  NOT NULL REFERENCES logistica.entrega (id),
    pedido_id    VARCHAR(64)  NOT NULL,
    autor_id     VARCHAR(64)  NOT NULL,
    autor_papel  VARCHAR(20)  NOT NULL CHECK (autor_papel IN ('comprador', 'fornecedor')),
    descricao    VARCHAR(500) NOT NULL,
    ocorrida_em  TIMESTAMPTZ  NOT NULL,   -- hora do módulo
    criado_em    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX ocorrencia_entrega ON logistica.ocorrencia (entrega_id, ocorrida_em);

-- >>> logistica-service/migracoes/005_pedido_aguardando.sql

-- =============================================================================
-- logistica-service | 005: pedido que nasce sem comprador (D26, proposta)
-- =============================================================================
-- O pedido de leilão chega no pedido_criado sem comprador nem destino; o
-- fechamento chega depois, num pedido_atualizado. Os dois tópicos não têm
-- ordem garantida entre si, então cada parte é guardada na sua coluna e a
-- solicitação de frete só abre quando as duas se completam.

CREATE TABLE logistica.pedido_aguardando (
    pedido_id       VARCHAR(64)  PRIMARY KEY,
    pedido          JSONB,                  -- payload do pedido_criado (NULL até ele chegar)
    fechamento      JSONB,                  -- campos do pedido_atualizado de fechamento (NULL até ele chegar)
    correlation_id  VARCHAR(64),            -- o do pedido_criado, quando ele chega
    recebido_em     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    atualizado_em   TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- >>> logistica-service/migracoes/006_nova_rodada.sql

-- =============================================================================
-- logistica-service | 006: nova rodada de cotação depois do frete indisponível (D27)
-- =============================================================================
-- O grupo de Pedidos não cancela o pedido quando o frete fica indisponível: a
-- venda já foi concluída e o estoque já teve baixa (ESP-PED-001, RN-22 e D-05).
-- A logística abre uma nova solicitação para o mesmo pedido. Cada solicitação
-- é uma "rodada" (1, 2, 3...), e a contagem de tentativas da entrega recomeça
-- em 1 em cada rodada.

ALTER TABLE logistica.solicitacao_frete
    ADD COLUMN rodada INT NOT NULL DEFAULT 1 CHECK (rodada >= 1);

-- Antes: uma solicitação por pedido. Agora: uma por (pedido, rodada).
ALTER TABLE logistica.solicitacao_frete DROP CONSTRAINT solicitacao_frete_pedido_id_key;
ALTER TABLE logistica.solicitacao_frete
    ADD CONSTRAINT solicitacao_frete_pedido_rodada_key UNIQUE (pedido_id, rodada);

-- Antes: tentativa única por pedido. Agora: por solicitação (a tentativa recomeça em 1).
ALTER TABLE logistica.entrega DROP CONSTRAINT entrega_pedido_id_tentativa_key;
ALTER TABLE logistica.entrega
    ADD CONSTRAINT entrega_solicitacao_tentativa_key UNIQUE (solicitacao_id, tentativa);

-- >>> logistica-service/migracoes/007_correlacao_128.sql

-- =============================================================================
-- logistica-service | 007: correlationId de até 128 caracteres
-- =============================================================================
-- O grupo de Pedidos aceita correlationId de até 128 caracteres (ESP-PED-001,
-- schemas de pedido_criado e pedido_atualizado). Com 64, um pedido real com
-- correlationId maior ia para a DLT e o frete nunca abria.

ALTER TABLE logistica.solicitacao_frete ALTER COLUMN correlation_id TYPE VARCHAR(128);
ALTER TABLE logistica.pedido_aguardando ALTER COLUMN correlation_id TYPE VARCHAR(128);

-- >>> logistica-service/migracoes/008_tipo_ocorrencia.sql

-- =============================================================================
-- logistica-service | 008: tipo da ocorrência
-- =============================================================================
-- A versão publicada do mockup do grupo de UX pede o tipo da ocorrência no
-- formulário (Atraso, Avaria na carga, Desvio de rota, Outro). As ocorrências
-- antigas, e as enviadas sem tipo, ficam como OUTRO.

ALTER TABLE logistica.ocorrencia
    ADD COLUMN tipo VARCHAR(20) NOT NULL DEFAULT 'OUTRO'
        CHECK (tipo IN ('ATRASO', 'AVARIA', 'DESVIO_ROTA', 'OUTRO'));

-- >>> logistica-service/migracoes/009_peso_tres_casas.sql

-- =============================================================================
-- logistica-service | 009: peso da carga com 3 casas decimais
-- =============================================================================
-- O contrato do grupo de Pedidos (pedido_criado e pedido_atualizado, ESP-PED-001)
-- manda o pesoKg com até 3 casas decimais (gramas). A coluna guardava só 2: um
-- pedido de 0,001 kg virava 0,00 e era recusado pelo CHECK (peso_kg > 0). Achado
-- do QA em 30/11/2026. O máximo continua o mesmo (10 dígitos antes da vírgula).

ALTER TABLE logistica.solicitacao_frete ALTER COLUMN peso_kg TYPE NUMERIC(13,3);

-- >>> transportadoras-service/migracoes/001_estrutura.sql

-- =============================================================================
-- transportadoras-service | 001: estrutura da etapa 1
-- Executado pelo usuário portal_ddl. O serviço conecta como svc_transportadoras.
-- GRANTs depois do CREATE TABLE (correção do K1 do kit).
-- Motoristas, veículos e viagens entram na etapa 3.
-- =============================================================================

CREATE TABLE transportadoras.transportadora (
    id               VARCHAR(64)   PRIMARY KEY,
    empresa_id       VARCHAR(64)   NOT NULL,
    nome             VARCHAR(200)  NOT NULL,
    telefone_contato VARCHAR(30),
    ativa            BOOLEAN       NOT NULL DEFAULT TRUE,
    -- simulada = TRUE: o sistema cota sozinho por ela (D3).
    -- simulada = FALSE: transportadora real, que cota digitando na tela.
    simulada         BOOLEAN       NOT NULL DEFAULT TRUE,
    tipos_carga      VARCHAR(20)[] NOT NULL,
    ufs_atendidas    CHAR(2)[],    -- NULL = atende todo o país
    prob_atraso      NUMERIC(4,3)  NOT NULL DEFAULT 0.100 CHECK (prob_atraso BETWEEN 0 AND 1),
    criado_em        TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Parâmetros do motor de cotação (arquitetura, seção 5.4). No kit esta tabela
-- só tinha preco_base e prazo_dias fixos.
CREATE TABLE transportadoras.regra_cotacao (
    transportadora_id VARCHAR(64)   PRIMARY KEY REFERENCES transportadoras.transportadora (id),
    preco_minimo      NUMERIC(12,2) NOT NULL CHECK (preco_minimo >= 0),
    tarifa_km         NUMERIC(10,4) NOT NULL CHECK (tarifa_km >= 0),
    tarifa_ton        NUMERIC(10,4) NOT NULL CHECK (tarifa_ton >= 0),
    fator_tipo_carga  JSONB         NOT NULL DEFAULT '{}'::jsonb,
    km_por_dia        INT           NOT NULL CHECK (km_por_dia > 0),
    prazo_base_dias   INT           NOT NULL CHECK (prazo_base_dias >= 0)
);

-- Cópia local de solicitacao_frete_criada (para cotar e, na etapa 4, para a
-- tela "Solicitações de frete").
CREATE TABLE transportadoras.solicitacao_recebida (
    id                   VARCHAR(64)   PRIMARY KEY,
    pedido_id            VARCHAR(64)   NOT NULL,
    produto_nome         VARCHAR(200),
    tipo_carga           VARCHAR(20)   NOT NULL,
    peso_kg              NUMERIC(12,2) NOT NULL,
    origem_cidade        VARCHAR(100)  NOT NULL,
    origem_uf            CHAR(2)       NOT NULL,
    origem_lat           NUMERIC(9,6)  NOT NULL,
    origem_lon           NUMERIC(9,6)  NOT NULL,
    destino_cidade       VARCHAR(100)  NOT NULL,
    destino_uf           CHAR(2)       NOT NULL,
    destino_lat          NUMERIC(9,6)  NOT NULL,
    destino_lon          NUMERIC(9,6)  NOT NULL,
    distancia_km         NUMERIC(8,1)  NOT NULL,
    data_coleta_prevista DATE          NOT NULL,
    prazo_decisao_em     TIMESTAMPTZ   NOT NULL,
    recebida_em          TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Cotações que as transportadoras deste serviço emitiram.
CREATE TABLE transportadoras.cotacao_emitida (
    id                    VARCHAR(64)   PRIMARY KEY,
    solicitacao_id        VARCHAR(64)   NOT NULL REFERENCES transportadoras.solicitacao_recebida (id),
    transportadora_id     VARCHAR(64)   NOT NULL REFERENCES transportadoras.transportadora (id),
    preco                 NUMERIC(12,2) NOT NULL,
    prazo_dias            INT           NOT NULL,
    data_entrega_prevista DATE          NOT NULL,
    valida_ate            TIMESTAMPTZ   NOT NULL,
    origem_cotacao        VARCHAR(10)   NOT NULL CHECK (origem_cotacao IN ('SIMULADA', 'DIGITADA')),
    observacoes           VARCHAR(500),
    emitida_em            TIMESTAMPTZ   NOT NULL,  -- hora do módulo
    UNIQUE (solicitacao_id, transportadora_id)
);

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

-- >>> transportadoras-service/migracoes/002_motoristas_veiculos_viagens.sql

-- =============================================================================
-- transportadoras-service | 002: etapa 3 (motoristas, veículos e viagens)
-- =============================================================================

-- Motoristas (D19). Telefone e CNH são dados pessoais (LGPD): saem deste
-- serviço só para a entrega em andamento, com a CNH mascarada.
CREATE TABLE transportadoras.motorista (
    id                VARCHAR(64)  PRIMARY KEY,
    transportadora_id VARCHAR(64)  NOT NULL REFERENCES transportadoras.transportadora (id),
    nome              VARCHAR(200) NOT NULL,
    telefone          VARCHAR(30),
    cnh_numero        VARCHAR(20)  NOT NULL,
    cnh_categoria     CHAR(1)      NOT NULL CHECK (cnh_categoria IN ('A', 'B', 'C', 'D', 'E')),
    cnh_validade      DATE         NOT NULL,
    ativo             BOOLEAN      NOT NULL DEFAULT TRUE,
    viagem_atual_id   VARCHAR(64),             -- NULL = livre
    criado_em         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE (transportadora_id, cnh_numero)
);

CREATE TABLE transportadoras.veiculo (
    id                     VARCHAR(64)   PRIMARY KEY,
    transportadora_id      VARCHAR(64)   NOT NULL REFERENCES transportadoras.transportadora (id),
    placa                  VARCHAR(8)    NOT NULL UNIQUE,
    tipo                   VARCHAR(30)   NOT NULL,
    capacidade_kg          NUMERIC(12,2) NOT NULL CHECK (capacidade_kg > 0),
    tipos_carga            VARCHAR(20)[] NOT NULL,
    categoria_cnh_exigida  CHAR(1)       NOT NULL DEFAULT 'E' CHECK (categoria_cnh_exigida IN ('B', 'C', 'D', 'E')),
    ativo                  BOOLEAN       NOT NULL DEFAULT TRUE,
    viagem_atual_id        VARCHAR(64),            -- NULL = livre
    criado_em              TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE INDEX motorista_livre ON transportadoras.motorista (transportadora_id) WHERE ativo AND viagem_atual_id IS NULL;
CREATE INDEX veiculo_livre   ON transportadoras.veiculo (transportadora_id)   WHERE ativo AND viagem_atual_id IS NULL;

-- Viagem simulada (D8). Uma por entrega.
CREATE TABLE transportadoras.viagem (
    id                  VARCHAR(64)   PRIMARY KEY,
    entrega_id          VARCHAR(64)   NOT NULL UNIQUE,
    pedido_id           VARCHAR(64)   NOT NULL,
    solicitacao_id      VARCHAR(64)   NOT NULL REFERENCES transportadoras.solicitacao_recebida (id),
    transportadora_id   VARCHAR(64)   NOT NULL REFERENCES transportadoras.transportadora (id),
    motorista_id        VARCHAR(64)   NOT NULL REFERENCES transportadoras.motorista (id),
    veiculo_id          VARCHAR(64)   NOT NULL REFERENCES transportadoras.veiculo (id),
    rota                JSONB         NOT NULL,          -- [[lat, lon], ...]
    data_prometida      DATE,
    coleta_em           TIMESTAMPTZ   NOT NULL,          -- hora do módulo
    chegada_prevista    TIMESTAMPTZ   NOT NULL,          -- hora do módulo; muda se houver atraso
    atraso_horas        NUMERIC(6,1)  NOT NULL DEFAULT 0, -- sorteado no início
    atraso_revelado     BOOLEAN       NOT NULL DEFAULT FALSE,
    parada_publicada    BOOLEAN       NOT NULL DEFAULT FALSE,
    marco_tempo         TIMESTAMPTZ   NOT NULL,          -- ponto de partida do cálculo do progresso
    marco_progresso     NUMERIC(5,4)  NOT NULL DEFAULT 0,
    progresso           NUMERIC(5,4)  NOT NULL DEFAULT 0,
    sequencia           INT           NOT NULL DEFAULT 0, -- último número de rastreio_atualizado
    status              VARCHAR(20)   NOT NULL CHECK (status IN ('AGENDADA', 'EM_TRANSITO', 'ENTREGUE', 'CANCELADA')),
    proximo_passo_em    TIMESTAMPTZ   NOT NULL,          -- HORA REAL do próximo passo (a cada 30 s)
    entregue_em         TIMESTAMPTZ,
    no_prazo            BOOLEAN,
    correlation_id      VARCHAR(64),
    criado_em           TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX viagem_proximo_passo ON transportadoras.viagem (proximo_passo_em)
    WHERE status IN ('AGENDADA', 'EM_TRANSITO');

-- >>> transportadoras-service/migracoes/003_cotacao_digitada_e_ranking.sql

-- =============================================================================
-- transportadoras-service | 003: etapa 4 (cotação digitada e ranking)
-- =============================================================================

-- Situação da solicitação vista pelas transportadoras: deixa de aceitar
-- cotação quando o frete é escolhido (frete_selecionado) ou o pedido é cancelado.
ALTER TABLE transportadoras.solicitacao_recebida
    ADD COLUMN status                      VARCHAR(12) NOT NULL DEFAULT 'ABERTA'
                                           CHECK (status IN ('ABERTA', 'ENCERRADA')),
    ADD COLUMN transportadora_vencedora_id VARCHAR(64),
    ADD COLUMN cancelada                   BOOLEAN     NOT NULL DEFAULT FALSE,
    ADD COLUMN correlation_id              VARCHAR(64);

-- Quem digitou a cotação (cotação manual de uma transportadora real).
ALTER TABLE transportadoras.cotacao_emitida
    ADD COLUMN usuario_id VARCHAR(64);

-- Atraso real da entrega, para o ranking (atraso médio).
ALTER TABLE transportadoras.viagem
    ADD COLUMN atraso_real_horas NUMERIC(6,1);

-- >>> transportadoras-service/migracoes/004_correlacao_128.sql

-- =============================================================================
-- transportadoras-service | 004: correlationId de até 128 caracteres
-- =============================================================================
-- Mesmo limite do grupo de Pedidos (ESP-PED-001): o correlationId do pedido
-- passa por todos os eventos do frete e é guardado aqui na solicitação e na viagem.

ALTER TABLE transportadoras.solicitacao_recebida ALTER COLUMN correlation_id TYPE VARCHAR(128);
ALTER TABLE transportadoras.viagem ALTER COLUMN correlation_id TYPE VARCHAR(128);

-- >>> transportadoras-service/migracoes/005_entrega_desejada.sql

-- =============================================================================
-- transportadoras-service | 005: data de entrega desejada pelo comprador
-- =============================================================================
-- A versão publicada do mockup do grupo de UX mostra à transportadora o prazo de
-- entrega da carga. Ele chega no solicitacao_frete_criada (dataEntregaDesejada,
-- opcional); as solicitações antigas ficam sem ele.

ALTER TABLE transportadoras.solicitacao_recebida ADD COLUMN data_entrega_desejada DATE;

-- >>> transportadoras-service/migracoes/006_peso_tres_casas.sql

-- =============================================================================
-- transportadoras-service | 006: peso da carga com 3 casas decimais
-- =============================================================================
-- O peso chega no solicitacao_frete_criada com as mesmas 3 casas decimais que o
-- grupo de Pedidos manda (gramas). Com 2 casas, 0,001 kg virava 0,00. Achado do
-- QA em 30/11/2026. O máximo continua o mesmo (10 dígitos antes da vírgula).

ALTER TABLE transportadoras.solicitacao_recebida ALTER COLUMN peso_kg TYPE NUMERIC(13,3);

-- >>> transportadoras-service/migracoes/900_seed_desenvolvimento.sql

-- =============================================================================
-- transportadoras-service | dados de exemplo para desenvolvimento e demonstração
-- Cinco transportadoras simuladas com perfis diferentes (arquitetura, seção 5.4).
-- Os nomes são fictícios. NÃO aplicar no ambiente do kit sem combinar com o
-- grupo de Banco de Dados.
-- =============================================================================

INSERT INTO transportadoras.transportadora
    (id, empresa_id, nome, telefone_contato, simulada, tipos_carga, ufs_atendidas, prob_atraso)
VALUES
    ('transp-expressa',   'emp-transp-expressa',   'Expressa Cargas Rápidas', '(11) 4000-1001', TRUE,
        ARRAY['CARGA_SECA', 'GRANEL'], NULL, 0.050),
    ('transp-economica',  'emp-transp-economica',  'Econômica Transportes',   '(11) 4000-1002', TRUE,
        ARRAY['CARGA_SECA', 'GRANEL'], NULL, 0.350),
    ('transp-graneleira', 'emp-transp-graneleira', 'Graneleira Centro-Oeste', '(65) 4000-1003', TRUE,
        ARRAY['GRANEL'], ARRAY['MT', 'GO', 'MS', 'SP', 'PR'], 0.150),
    ('transp-frio',       'emp-transp-frio',       'Frio Sul Refrigerados',   '(41) 4000-1004', TRUE,
        ARRAY['REFRIGERADO'], NULL, 0.100),
    ('transp-perigosos',  'emp-transp-perigosos',  'Segura Cargas Especiais', '(31) 4000-1005', TRUE,
        ARRAY['PERIGOSO'], NULL, 0.100);

-- fator_tipo_carga: multiplica o preço conforme a dificuldade da carga.
INSERT INTO transportadoras.regra_cotacao
    (transportadora_id, preco_minimo, tarifa_km, tarifa_ton, fator_tipo_carga, km_por_dia, prazo_base_dias)
VALUES
    ('transp-expressa',   1500.00, 3.80, 45.00, '{"GRANEL": 1.00, "CARGA_SECA": 1.10}', 750, 1),
    ('transp-economica',   900.00, 2.60, 30.00, '{"GRANEL": 1.00, "CARGA_SECA": 1.10}', 400, 2),
    ('transp-graneleira', 1100.00, 3.00, 35.00, '{"GRANEL": 1.00}',                     550, 1),
    ('transp-frio',       2000.00, 4.50, 60.00, '{"REFRIGERADO": 1.35}',                600, 1),
    ('transp-perigosos',  2500.00, 5.20, 80.00, '{"PERIGOSO": 1.60}',                   500, 2);

-- >>> transportadoras-service/migracoes/901_seed_frota_desenvolvimento.sql

-- =============================================================================
-- transportadoras-service | frota de exemplo para desenvolvimento e demonstração
-- Dois motoristas e dois veículos por transportadora. Nomes, telefones, CNHs e
-- placas são FICTÍCIOS. NÃO aplicar no ambiente do kit.
-- =============================================================================

INSERT INTO transportadoras.motorista (id, transportadora_id, nome, telefone, cnh_numero, cnh_categoria, cnh_validade)
VALUES
    ('mot-exp-1', 'transp-expressa',   'Carlos Mendes',      '(65) 99988-7766', '03345678910', 'E', '2029-05-10'),
    ('mot-exp-2', 'transp-expressa',   'Ana Paula Ribeiro',  '(65) 99911-2233', '04456789021', 'E', '2028-09-22'),
    ('mot-eco-1', 'transp-economica',  'José Almeida',       '(11) 98877-6655', '05567890132', 'E', '2027-12-01'),
    ('mot-eco-2', 'transp-economica',  'Marcos Vieira',      '(11) 97766-5544', '06678901243', 'E', '2030-03-15'),
    ('mot-gra-1', 'transp-graneleira', 'Luciana Prado',      '(65) 99655-4433', '07789012354', 'E', '2029-01-30'),
    ('mot-gra-2', 'transp-graneleira', 'Roberto Nunes',      '(66) 99544-3322', '08890123465', 'E', '2028-06-18'),
    ('mot-fri-1', 'transp-frio',       'Fernanda Costa',     '(41) 99433-2211', '09901234576', 'E', '2029-08-08'),
    ('mot-fri-2', 'transp-frio',       'Paulo Henrique Dias','(41) 99322-1100', '10012345687', 'E', '2027-11-11'),
    ('mot-per-1', 'transp-perigosos',  'Ricardo Gomes',      '(31) 99211-0099', '11123456798', 'E', '2030-02-02'),
    ('mot-per-2', 'transp-perigosos',  'Sandra Lima',        '(31) 99100-9988', '12234567809', 'E', '2028-10-10');

INSERT INTO transportadoras.veiculo (id, transportadora_id, placa, tipo, capacidade_kg, tipos_carga, categoria_cnh_exigida)
VALUES
    ('vei-exp-1', 'transp-expressa',   'ABC1D23', 'CARRETA_GRANELEIRA', 32000, ARRAY['GRANEL'], 'E'),
    ('vei-exp-2', 'transp-expressa',   'BRA2E34', 'CARRETA_SIDER',      28000, ARRAY['CARGA_SECA', 'GRANEL'], 'E'),
    ('vei-eco-1', 'transp-economica',  'QWE3F45', 'CARRETA_GRANELEIRA', 30000, ARRAY['GRANEL'], 'E'),
    ('vei-eco-2', 'transp-economica',  'RTY4G56', 'TRUCK_BAU',          14000, ARRAY['CARGA_SECA'], 'C'),
    ('vei-gra-1', 'transp-graneleira', 'UIO5H67', 'BITREM_GRANELEIRO',  37000, ARRAY['GRANEL'], 'E'),
    ('vei-gra-2', 'transp-graneleira', 'PAS6J78', 'CARRETA_GRANELEIRA', 30000, ARRAY['GRANEL'], 'E'),
    ('vei-fri-1', 'transp-frio',       'DFG7K89', 'CARRETA_FRIGORIFICA',26000, ARRAY['REFRIGERADO'], 'E'),
    ('vei-fri-2', 'transp-frio',       'HJK8L90', 'TRUCK_FRIGORIFICO',  12000, ARRAY['REFRIGERADO'], 'C'),
    ('vei-per-1', 'transp-perigosos',  'ZXC9M01', 'CARRETA_TANQUE',     30000, ARRAY['PERIGOSO'], 'E'),
    ('vei-per-2', 'transp-perigosos',  'VBN0N12', 'TRUCK_TANQUE',       15000, ARRAY['PERIGOSO'], 'C');

-- =============================================================================
-- Permissões: só para as roles que existirem. No CI do BDSD (PostgreSQL limpo, sem as
-- roles svc_*) o bloco só avisa (NOTICE); no RDS, concede o DML aos serviços.
-- =============================================================================
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'svc_logistica') THEN
        GRANT USAGE ON SCHEMA logistica TO svc_logistica;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA logistica TO svc_logistica;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA logistica TO svc_logistica;
    ELSE
        RAISE NOTICE 'Role svc_logistica não existe; permissões do schema logistica não concedidas.';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'svc_transportadoras') THEN
        GRANT USAGE ON SCHEMA transportadoras TO svc_transportadoras;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA transportadoras TO svc_transportadoras;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA transportadoras TO svc_transportadoras;
    ELSE
        RAISE NOTICE 'Role svc_transportadoras não existe; permissões do schema transportadoras não concedidas.';
    END IF;
END
$$;
