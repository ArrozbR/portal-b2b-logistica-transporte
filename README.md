# Logística e Transporte | Portal B2B Distribuído

Microsserviços de **Logística** e **Transportadoras** do Portal B2B Distribuído, trabalho da disciplina de Sistemas Distribuídos (2026). O grupo cuida do que acontece depois que o pedido é criado: cotar o frete com as transportadoras, comparar as propostas, escolher a vencedora e acompanhar a entrega num mapa até a chegada.

> **Situação:** etapas 1 a 5 concluídas e validadas no Docker. O pedido entra, as transportadoras cotam (sozinhas ou digitando), o comprador compara e escolhe pela tela, o motorista é escalado e o caminhão anda no mapa até a entrega, com ranking, documentos e ocorrências, em <http://localhost:8088>. Os 3 cenários distribuídos (mensagem duplicada, escolhas simultâneas e cópia caindo) têm teste automático, o teste de carga passa no critério do kit e o [relatório técnico](docs/07-relatorio-tecnico.md) reúne as decisões em ADRs. As especificações [ESP-LOG-001](docs/especificacoes/ESP-LOG-001_Logistica.md) e [ESP-TRP-001](docs/especificacoes/ESP-TRP-001_Transportadoras.md), no modelo do grupo de Teste e Qualidade, são o documento de requisitos e a base da auditoria do QA. O fluxo segue o que o grupo de Pedidos definiu ([issue #1](https://github.com/ArrozbR/portal-b2b-logistica-transporte/issues/1)): o frete começa quando o pedido tem comprador e destino (`pedido_atualizado` `AGUARDANDO_FRETE`), e o frete indisponível abre uma nova cotação em vez de cancelar o pedido. O QA aprovou com ressalvas no reteste de 07/12/2026 (252 de 252 testes), aprovou o relatório diário de 09/12/2026 na AWS (26 de 26 verificações) e, no reteste ao vivo de 10/12/2026, aprovou o grupo na AWS (68 de 68); em 13/12/2026, aprovou de novo pelo domínio oficial da AWS (`https://portal-b2b.printf-pedro.com.br`), com 48 de 48 verificações sobre dados reais. Desde 09/12/2026, os dois serviços usam o banco do grupo de Banco de Dados (L25, [explicação 24](docs/explicacoes/24-modelo-do-banco-do-grupo-de-banco.md)): solicitação e cotação no `public`, ids UUID e o pedido lido de `public.pedido`, iguais no ambiente local e na AWS. Na AWS, falta o grupo de Banco gravar as transportadoras de demonstração; a demonstração completa é no ambiente local. **Decisões em [Pauta de decisões](docs/06-pauta-de-decisoes.md); explicações do código em [`docs/explicacoes/`](docs/explicacoes/).**

## Integrantes

- Pedro Blamires
- Gabriel Borges
- Gabriel Rodrigues
- Heitor Deodato
- Jefferson Felex
- Adriano Faleiro Gregório

## O que o grupo entrega

| Serviço | Porta | Schema | Papel |
|---|:---:|---|---|
| `logistica-service` | 8108 | `logistica` | Abre a solicitação de frete, recebe as cotações, mostra a comparação, registra a escolha do comprador (ou aplica a regra automática), mantém a entrega e o rastreio, notifica e controla o relógio do módulo |
| `transportadoras-service` | 8109 | `transportadoras` | Transportadoras, motoristas e veículos; cotações simuladas e digitadas; escala do motorista; simulação da viagem e indicadores de desempenho |

Porta, schema, usuário de banco e tópicos já foram definidos pelo [kit de infraestrutura](https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra). O trabalho tem três frentes:

| Frente | Origem | Situação no kit |
|---|---|---|
| **1. Cotação e seleção de frete** | Kit (seção 8 do guia) | Tópicos e regra definidos (menor preço, desempate por menor prazo, janela de 10 s). Boilerplate incompleto |
| **2. Comparação entre transportadoras** | Pedido do professor | Não existe. O kit só tem 2 transportadoras com preço fixo |
| **3. Rastreio visual da entrega** | Pedido do professor | Não existe. Não há tópico de entrega nem de rastreio, e nenhum serviço leva o pedido a `ENTREGUE` por evento |

## Fluxo resumido

```mermaid
flowchart LR
    PED[pedidos-service] -->|pedido_criado<br/>pedido_atualizado| LOG[logistica-service]
    LOG -->|solicitacao_frete_criada| TRP[transportadoras-service]
    TRP -->|cotacao_recebida| LOG
    LOG -->|frete_selecionado| PED
    LOG -->|frete_selecionado| TRP
    TRP -->|rastreio_atualizado *| LOG
    LOG -->|entrega_concluida *<br/>frete_indisponivel *| PED
    FE[Telas sobre o<br/>mockup do UX] -->|/api/v1/logistica| LOG
```

`*` tópicos novos, que precisam ser aprovados pelo grupo de Infraestrutura. O `pedido_criado` chega sem comprador nem destino; a cotação abre no `pedido_atualizado` `AGUARDANDO_FRETE`, que traz a carga completa (D26). Se o frete ficar indisponível, a logística abre uma nova cotação para o mesmo pedido (D27). Todas as setas entre serviços passam pelo Redpanda. O detalhe está em [Arquitetura](docs/02-arquitetura-proposta.md).

## Documentação

| Documento | Conteúdo |
|---|---|
| [01. Contexto e escopo](docs/01-contexto-e-escopo.md) | O Portal B2B, o que o kit já define para o grupo, o que o professor acrescentou e o que fica fora |
| [02. Arquitetura](docs/02-arquitetura-proposta.md) | Responsabilidades, fluxo, estados, escolha do frete, rastreio, relógio, notificações, modelo de dados, API e pontos de sistemas distribuídos |
| [03. Eventos e integrações](docs/03-eventos-e-integracoes.md) | Payloads, tópicos novos e o que precisamos pedir a cada grupo |
| [04. Análise do kit](docs/04-analise-do-kit.md) | Problemas encontrados nos boilerplates de logística e transportadoras |
| [05. Plano de trabalho](docs/05-plano-de-trabalho.md) | Etapas, testes e roteiro da demonstração |
| [06. Pauta de decisões](docs/06-pauta-de-decisoes.md) | Decisões D1 a D27 e perguntas para o professor |
| [07. Relatório técnico](docs/07-relatorio-tecnico.md) | Arquitetura, testes e resultados, limitações e as decisões em ADRs |
| [Proposta ao grupo de Pedidos](docs/contratos/proposta-grupo-pedidos.md) | Campos do `pedido_criado` e eventos que eles consomem; atendida pelo grupo de Pedidos em 19/11/2026 |
| [ESP-LOG-001](docs/especificacoes/ESP-LOG-001_Logistica.md) e [ESP-TRP-001](docs/especificacoes/ESP-TRP-001_Transportadoras.md) | Especificações dos dois serviços no modelo ERS-LLM do grupo de Teste e Qualidade, com os critérios de aceitação que eles usam para testar |
| [Explicações](docs/explicacoes/) | Uma explicação de cada parte implementada (01 a 11), com as perguntas que o professor pode fazer |

## Repositórios de referência

| Repositório | Grupo | Uso aqui |
|---|---|---|
| [portal-b2b-kit-infra](https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra) | Infraestrutura | Base: portas, schemas, tópicos, envelope de eventos, boilerplates e regra de seleção de frete (commit `630515c`) |
| [Sistema-MicServ-SD](https://github.com/davicalvarenga/Sistema-MicServ-SD) | Fornecimento e Produtos | Modelo de organização da documentação e análise do kit (itens K1 a K11). As pendências com o nosso grupo (P-06, P-27) foram resolvidas em 10/11/2026 |
| [portal-b2b-UI-UX](https://github.com/HugoParzival007/portal-b2b-UI-UX) | UX/UI | Mockups das telas de fretes e de rastreamento, que a nossa API precisa alimentar |
| [AED---Processo-e-Artefato-SD-](https://github.com/AmandaBfa/AED---Processo-e-Artefato-SD-) | Teste e Qualidade | Modelo ERS-LLM para as especificações dos serviços, que o QA usa para testar |
| [portal-b2b-mercado-negociacao-pedidos](https://github.com/brunnoalexcson/portal-b2b-mercado-negociacao-pedidos) | Mercado, Negociação e Pedidos | ESP-PED-001 e os schemas dos eventos que eles consomem de nós (`solicitacao_frete_criada`, `frete_selecionado`, `frete_indisponivel`, `entrega_concluida`) |
| [Identity-Service](https://github.com/Matheus-Allvz/Identity-Service) | Autenticação | Formato do token RS256 (`iss`, `aud`, `platform_role`, `active_scope`) e JWKS |

## Como rodar

O repositório tem um ambiente de desenvolvimento próprio (`docker-compose.yml`): Postgres, Redpanda, Redpanda Console, as **duas cópias** de cada serviço (como no kit) e o portal com as telas. As portas não conflitam com as do kit. É preciso ter o Docker Desktop aberto.

**Telas:** <http://localhost:8088>. O login é o do serviço de Autenticação (e-mail, senha e escolha da empresa e do perfil). No desenvolvimento, o `usuarios-falso` faz esse papel; os usuários de demonstração aparecem na tela de login, todos com a senha `demo`:

| Usuário | Perfil | O que ver |
|---|---|---|
| João Silva | comprador | Solicitações de frete, comparação e escolha, entregas e rastreamento |
| Maria Souza | fornecedor | As mesmas telas, só leitura na escolha; recebe os avisos |
| Rafael Moreira | transportadora real (Rodovia Sul) | Cargas disponíveis e cotação digitada, minha frota |
| Carla Expressa | transportadora simulada (Expressa) | Minha frota (as cotações dela são automáticas) |
| Administrador | admin | Tudo, e os botões de velocidade do relógio no topo |

```bash
cp .env.example .env               # opcional: troque as senhas
docker compose up -d --build       # sobe tudo
docker compose ps                  # aguarde tudo ficar healthy/running

# cria um pedido de teste: entre como Administrador e use o botão "Novo pedido de teste"
# na tela de solicitações (marque "Pedido de leilão" para o pedido nascer sem comprador
# e o frete abrir só no fechamento); ou, pelo terminal (Sorriso/MT → Santos/SP, 24 t de soja):
docker compose exec logistica-1 python -m comum.ferramentas.publicar_pedido_falso

docker compose logs -f logistica-1 transportadoras-1
docker compose down -v             # derruba e apaga os dados
```

| Ferramenta | Endereço |
|---|---|
| **Portal (telas)** | http://localhost:8088 |
| Logística (cópias 1 e 2) | http://localhost:8108/docs e http://localhost:8118/docs |
| Transportadoras (cópias 1 e 2) | http://localhost:8109/docs e http://localhost:8119/docs |
| Redpanda Console (mensagens) | http://localhost:8091 |
| Redpanda (clientes Kafka) | localhost:29092 |
| PostgreSQL | localhost:15432 (banco `portal_b2b`) |

Token para chamar a API: `docker compose exec logistica-1 python -m comum.ferramentas.gerar_token --perfil admin`.

**Sem os falsos (D28).** Os contêineres `usuarios-falso` e `pedidos-falso` fazem o papel dos grupos de Autenticação e de Pedidos e podem ser desligados (`docker compose stop usuarios-falso pedidos-falso`): o portal continua no ar e o botão de pedido de teste some. Para usar o Identity-Service real, defina no `.env` `AUTH_URL=https://identity.matheus-alves.dev` e `AUTH_JWKS_URL=https://identity.matheus-alves.dev/.well-known/jwks.json`. Empresas com escopo `CARRIER` viram transportadoras quando o `empresa_cadastrada` delas chega pelo Kafka. O que ainda depende de outros grupos está nas [issues](https://github.com/ArrozbR/portal-b2b-logistica-transporte/issues).

O contêiner `pedidos-falso` faz o papel do grupo de Pedidos (`docker compose logs -f pedidos-falso`): cria os pedidos de teste do botão do admin (grava o pedido em `public.pedido`, como o grupo de Pedidos, e publica `pedido_criado`) e reage aos nossos eventos. Para cancelar um pedido de teste: `docker compose exec logistica-1 python -m comum.ferramentas.cancelar_pedido_falso --pedido-id <id>` (o id é um UUID).

O banco segue o modelo do grupo de Banco de Dados: as migrações dos serviços são a cópia da migração 010 deles, e `infra/postgres/public/` cria as tabelas do `public` que usamos, com os dados de demonstração. Depois de mudar o banco, ele precisa ser recriado: `docker compose down -v && docker compose up -d --build`.

Se recriar só alguns serviços (por exemplo, `docker compose up -d --build logistica-1 logistica-2`), reinicie também o portal: `docker compose restart portal`. O Nginx guarda o endereço que cada nome tinha quando ele subiu; os contêineres recriados ganham endereço novo, e o portal passa a responder 502.

Testes unitários, sem Docker:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -c comum/versoes-fixas.txt -e "comum[testes]"    # Linux/Mac: .venv/bin/python
.venv/Scripts/python -m pytest
```

Testes de integração e de carga, com o ambiente no ar (eles aceleram o relógio e derrubam contêineres; não rode durante uma demonstração):

```bash
.venv/Scripts/python -m pytest testes_integracao -v      # 26 testes: cenários distribuídos, fluxo completo, frota, leilão, nova cotação, cancelamento simultâneo, peso, cotação no public e empresas pelo Identity (~2,5 min)
docker run --rm -i --network logistica-grupo5_default grafana/k6:0.54.0 run - < testes_carga/leitura.js
docker run --rm -i --network logistica-grupo5_default -e TAXA=10 grafana/k6:0.54.0 run - < testes_carga/escrita.js
```

Cada rodada da integração adianta o relógio do módulo, que nunca volta. Depois de muitas rodadas no mesmo ambiente, a hora do módulo passa da validade das CNHs do seed, e as transportadoras param de cotar. A suíte confere isso no começo e pede para recriar o ambiente (`docker compose down -v && docker compose up -d --build`).

O que já funciona e como cada parte foi feita está em [`docs/explicacoes/`](docs/explicacoes/).

## Estrutura do repositório

```
.
├── README.md
├── CLAUDE.md                     # orientações para o Claude Code
├── docker-compose.yml            # ambiente de desenvolvimento
├── comum/                        # código compartilhado pelos dois serviços
│   ├── comum/                    # eventos, outbox, consumidor, relógio, JWT, erros, logs
│   │   ├── contratos/            # JSON Schemas dos eventos
│   │   └── ferramentas/          # pedidos e usuários falsos (D23) e gerador de token
│   └── tests/
├── services/
│   ├── logistica-service/
│   │   ├── logistica/            # código do serviço
│   │   ├── migracoes/            # cópia da migração 010 do grupo de Banco (schema logistica)
│   │   └── tests/
│   └── transportadoras-service/
│       ├── transportadoras/
│       ├── migracoes/
│       └── tests/
├── frontend/                     # telas (HTML, CSS, JavaScript e mapa Leaflet)
├── infra/                        # Postgres (com o public do grupo de Banco), tópicos e portal (Nginx)
├── testes_integracao/            # cenários distribuídos contra o ambiente no ar
├── testes_carga/                 # cenários do k6 (leitura e escrita)
└── docs/
    ├── 01-contexto-e-escopo.md ... 07-relatorio-tecnico.md
    ├── contratos/                # propostas de contrato com outros grupos e a 010 do grupo de Banco (bdsd/)
    ├── especificacoes/           # ESP-LOG-001 e ESP-TRP-001 (modelo ERS-LLM do QA)
    └── explicacoes/              # explicação de cada parte implementada
```
