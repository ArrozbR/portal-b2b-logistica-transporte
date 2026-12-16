# 07. Relatório técnico

**Grupo 5, Logística e Transporte** · Portal B2B Distribuído · Sistemas Distribuídos (2026)

**Integrantes:** Pedro Blamires, Gabriel Borges, Gabriel Rodrigues, Heitor Deodato, Jefferson Felex e Adriano Faleiro Gregório

**Serviços:** `logistica-service` (8108) e `transportadoras-service` (8109)

**Repositório:** <https://github.com/ArrozbR/portal-b2b-logistica-transporte>

**Versão:** 3.0 (15/12/2026), entrega final. A primeira versão é de 10/11/2026, ao fim da etapa 5 do [plano](05-plano-de-trabalho.md); as mudanças de cada versão estão no histórico, no fim.

## Como ler este relatório

Este relatório registra **o que foi construído, como foi verificado e por que cada decisão foi tomada**. O detalhe de cada parte está nos documentos de referência, citados em cada seção:

| Documento | Para quê |
|---|---|
| [02. Arquitetura](02-arquitetura-proposta.md) | Diagramas, estados, modelo de dados e API completos |
| [03. Eventos e integrações](03-eventos-e-integracoes.md) | Payload de cada evento e o que pedimos a cada grupo |
| [04. Análise do kit](04-analise-do-kit.md) | Problemas do kit e divergências com outros grupos, e como cada uma foi resolvida (K1 a K11, L1 a L26) |
| [06. Pauta de decisões](06-pauta-de-decisoes.md) | As decisões D1 a D28 como foram discutidas |
| [ESP-LOG-001](especificacoes/ESP-LOG-001_Logistica.md) e [ESP-TRP-001](especificacoes/ESP-TRP-001_Transportadoras.md) | Os requisitos: especificação de cada serviço no modelo ERS-LLM do grupo de Teste e Qualidade (rotas, erros, eventos, regras e critérios de aceitação) |
| [`explicacoes/`](explicacoes/) | Cada etapa explicada sem jargão, com as perguntas prováveis do professor |

As decisões aparecem aqui como ADRs (seção 12): contexto, decisão, alternativas consideradas, consequências e situação. Para reproduzir o trabalho numa máquina com Docker, sem depender da AWS nem dos outros grupos, veja a seção 10.1.

## 1. Introdução

### 1.1 Objetivo

Construir o módulo de logística do portal: a partir de um pedido criado, cotar o frete com as transportadoras, **comparar** as propostas, escolher a vencedora e **acompanhar a entrega num mapa** até a chegada. Comparação e rastreio visual foram pedidos pelo professor além do que o kit de infraestrutura define.

### 1.2 Escopo entregue

| Frente | Situação |
|---|---|
| Cotação e escolha do frete (kit) | Completa: cotação simulada e digitada, escolha pelo comprador ou pela regra do kit, prazos, frete indisponível, cancelamento |
| Comparação entre transportadoras (professor) | Completa: comparação por solicitação (selos, preço por t·km, pontualidade, gráfico) e ranking geral |
| Rastreio visual (professor) | Completo: motoristas e veículos, escala, viagem simulada, mapa, linha do tempo, documentos e ocorrências |
| Telas do mockup do UX | Todas: solicitações, comparação, cargas para cotar, frota, entregas, rastreamento e ranking |
| Requisitos transversais do kit | Todos: RFC 7807, `X-Correlation-Id`, logs JSON, `/health`, `/health/ready`, `/metrics`, `/docs`, paginação, pool de 5 conexões, idempotência, DLT, duas cópias |

### 1.3 Fora do escopo

GPS real, integração com transportadoras ou agregadores reais, documentos fiscais com validade, pagamento do frete, e-mail e SMS ([01. Contexto](01-contexto-e-escopo.md), seção 4.2).

### 1.4 Como o trabalho foi feito

O código, os testes e a documentação foram gerados por IA, com conhecimento e aceite do professor (D16; pergunta P5 da pauta). A ferramenta foi o Claude Code, da Anthropic, com o modelo **Claude Opus 5.5**, conforme os registros das sessões de trabalho. As instruções dadas à ferramenta estão no arquivo `CLAUDE.md`, na raiz do repositório.

O papel do grupo foi decidir, conferir e entender:

- **Decidir.** As regras de negócio que fogem do kit (escolha pelo comprador, prazo de 12 h, relógio do módulo, nova rodada no frete indisponível) foram discutidas e registradas na [pauta](06-pauta-de-decisoes.md) (D1 a D28) antes de virar código, e as respostas aos outros grupos foram combinadas nas issues de cada repositório.
- **Conferir.** Nenhuma mudança entrou sem passar nos testes unitários e de integração (seção 11). O grupo de Teste e Qualidade testou o trabalho de forma independente, no ambiente local e na AWS (seções 11.5 e 11.6).
- **Entender.** Cada parte vem com um arquivo em [`explicacoes/`](explicacoes/) (D24): o que ela faz, em linguagem simples, por que foi feita assim e as perguntas que o professor pode fazer, com as respostas.

## 2. Contexto

O portal é dividido entre 9 grupos. Os serviços conversam por eventos num cluster Redpanda (API do Kafka); nenhum serviço lê o banco de outro nem avança o fluxo chamando outro por HTTP.

O grupo atua nos passos finais do fluxo do professor:

| Passo | O que acontece | Serviço |
|---|---|---|
| 8. A logística é acionada | `pedido_criado` abre a solicitação de frete | logística |
| 9. As transportadoras cotam | Cotações simuladas em segundos; cotações digitadas pela tela | transportadoras |
| 10. O frete é escolhido e a entrega acontece | Comprador escolhe (ou a regra do kit, no prazo); motorista escalado; viagem simulada; `entrega_concluida` | os dois |

## 3. Arquitetura

### 3.1 Visão geral

```mermaid
flowchart LR
    FE[Portal: telas sobre o mockup do UX] -->|HTTP /api/v1| GW[Nginx: reparte entre as cópias]
    GW --> L1[logistica app1] & L2[logistica app2]
    GW --> T1[transportadoras app1] & T2[transportadoras app2]
    L1 & L2 --- DBL[(schema logistica)]
    T1 & T2 --- DBT[(schema transportadoras)]
    PED[Pedidos] -->|pedido_criado, pedido_atualizado| K{{Redpanda}}
    K -->|pedido_criado, cotacao_recebida, rastreio_atualizado, pedido_atualizado| L1 & L2
    L1 & L2 -->|solicitacao_frete_criada, frete_selecionado, entrega_concluida, frete_indisponivel, relogio_ajustado| K
    K -->|solicitacao_frete_criada, frete_selecionado, pedido_atualizado, relogio_ajustado| T1 & T2
    T1 & T2 -->|cotacao_recebida, rastreio_atualizado| K
    K -->|frete_selecionado, entrega_concluida, frete_indisponivel| PED
```

### 3.2 Responsabilidades

| `logistica-service` | `transportadoras-service` |
|---|---|
| Solicitação de frete e prazos | Transportadoras (simuladas e reais), motoristas e veículos |
| Recepção e comparação das cotações | Cotação simulada (motor de preço) e cotação digitada |
| Escolha do frete e troca de transportadora | Escala sorteada do motorista e do veículo |
| Entrega, linha do tempo e rastreio | Simulação da viagem (posição a cada 30 s) |
| Notificações, documentos, ocorrências | Ranking de desempenho |
| Dono do relógio do módulo | Cópia do relógio |

### 3.3 Stack

| Item | Escolha | Por quê |
|---|---|---|
| Linguagem e framework | Python 3.12, FastAPI | Mesma base do kit e dos outros grupos (ADR-020) |
| Banco | PostgreSQL 16, `psycopg` 3 assíncrono, pool de até 5 conexões | Kit; `psycopg` 3 em vez de `psycopg2` porque o serviço é assíncrono (ADR-020) |
| Mensageria | Redpanda (API do Kafka), `aiokafka` | Kit |
| Contratos | JSON Schema (`jsonschema`) | Valida eventos na entrada e na saída (ADR-023) |
| Métricas | `prometheus-client` | `/metrics` real (K10) |
| Documentos | `fpdf2` | PDF sem dependência de sistema (ADR-021) |
| Telas | HTML, CSS e JavaScript puro, Leaflet + OpenStreetMap | Sem etapa de build; entra direto no Nginx (ADR-019) |
| Testes | `pytest`, `httpx`, k6 | Unitários, integração (banco + Kafka) e carga |

### 3.4 Organização do código

| Pasta | Conteúdo |
|---|---|
| `comum/comum/` | Pacote compartilhado: eventos, contratos, outbox, consumidor, relógio, JWT, erros, logs, geografia |
| `services/*/` | Cada serviço: `servico.py` (regras), `api.py` (rotas), `main.py` (montagem), módulos puros testáveis (`regras.py`, `cotacao.py`, `simulacao.py`, `documentos.py`), `migracoes/` |
| `frontend/` | As telas |
| `infra/` | Postgres, tópicos e portal (Nginx) |
| `testes_integracao/`, `testes_carga/` | Testes contra o ambiente no ar |

## 4. Modelo de domínio

| Entidade | Serviço | Estados |
|---|---|---|
| Solicitação de frete | logística | `ABERTA → COTADA → SELECIONADA`; `SEM_COTACAO`, `INDISPONIVEL`, `CANCELADA` |
| Cotação | logística (cópia) e transportadoras (emitida) | `VALIDA`, `RECUSADA_TARDE`, `VIAGEM_RECUSADA` |
| Entrega | logística | `AGUARDANDO_ALOCACAO → AGUARDANDO_COLETA → EM_TRANSITO → ENTREGUE`; `RECUSADA`, `CANCELADA` |
| Viagem | transportadoras | `AGENDADA → EM_TRANSITO → ENTREGUE`; `CANCELADA` |
| Motorista, veículo | transportadoras | ativo/inativo; livre/em viagem |

Diagramas de estado e colunas: [arquitetura](02-arquitetura-proposta.md), seções 4 e 9.

## 5. API REST

15 rotas de negócio na logística e 14 nas transportadoras (além de `/health`, `/health/ready`, `/metrics` e `/docs`), todas em `/api/v1/...`, com JWT, perfis por rota, paginação (`size > 100` → 422) e erros RFC 7807 com `codigo` estável para o QA. A lista está na [arquitetura](02-arquitetura-proposta.md), seção 10, e o Swagger de cada cópia em `/docs`.

## 6. Integração por eventos

| Tópico | Produtor | Consumidores | Chave | Situação |
|---|---|---|---|---|
| `pedido_criado` | pedidos | logística | `pedidoId` | Kit; campos a mais pedidos ao grupo de Pedidos |
| `pedido_atualizado` | pedidos | logística, transportadoras | `pedidoId` | Kit (só o cancelamento é usado) |
| `solicitacao_frete_criada` | logística | transportadoras | `solicitacaoFreteId` | Kit, com campos a mais |
| `cotacao_recebida` | transportadoras | logística | `solicitacaoFreteId` | Kit, com campos a mais |
| `frete_selecionado` | logística | pedidos, transportadoras | `pedidoId` | Kit, com consumidor e campos a mais |
| `rastreio_atualizado` | transportadoras | logística | `pedidoId` | Novo (proposta à Infra) |
| `entrega_concluida` | logística | pedidos | `pedidoId` | Novo (proposta à Infra) |
| `frete_indisponivel` | logística | pedidos | `pedidoId` | Novo (proposta à Infra) |
| `relogio_ajustado` | logística | transportadoras | `relogio` | Novo, interno ao grupo |
| `logistica.dlt`, `transportadoras.dlt` | nós | — | a do original | Kit |

Garantias: envelope do kit; `correlationId` do pedido repassado do começo ao fim; publicação pela outbox (ADR-004); consumo idempotente (ADR-005); ordem por chave de partição e, no rastreio, também por número de sequência (ADR-006). Payloads e JSON Schemas: [eventos](03-eventos-e-integracoes.md) e `comum/comum/contratos/`.

## 7. Segurança

| Tema | Como foi tratado |
|---|---|
| Autenticação | Token RS256 do grupo de Autenticação, validado em cada serviço com a chave pública do JWKS (cache de 1 hora); claims `sub`, `tenant_id`, `active_scope`, `permissions`, `exp` (ADR-026). O formato do kit (HS256) continua disponível por configuração |
| Autorização | Perfis por rota (`exigir_perfis`); visibilidade por empresa (comprador vê os seus pedidos; transportadora só a própria frota); recurso de outra empresa responde 404, não 403, para não revelar que existe |
| Erros | Token ausente/expirado → 401; perfil errado ou ausente → 403 (o kit dava 500, K8) |
| LGPD | CNH completa só no serviço de transportadoras; a logística recebe só os 4 últimos dígitos; telefone e CNH só para comprador e fornecedor da entrega (ADR-025) |
| Banco | Cada serviço usa o seu `svc_*`, que só faz SELECT/INSERT/UPDATE/DELETE no próprio schema (K1, K2) |
| Segredos | Padrões só de desenvolvimento no `docker-compose.yml`, sobrescritos pelo `.env` (fora do Git); chave JWT de 32+ caracteres |
| Login | As telas usam o fluxo do Identity-Service (login, troca de contexto e renovação). No desenvolvimento, o `usuarios-falso` imita essas rotas; com `AUTH_URL`, o portal fala com o Identity-Service real (ADR-019, ADR-026, ADR-029) |

## 8. Persistência e consistência

| Problema | Solução | ADR |
|---|---|---|
| Gravar no banco e publicar no Kafka sem perder nenhum dos dois | Outbox transacional | ADR-004 |
| Mensagem entregue mais de uma vez | `processed_events` na mesma transação | ADR-005 |
| Dois atores disputando o mesmo recurso (escolha do frete, troca de transportadora, caminhão) | Gravação condicional + conferência de `rowcount` | ADR-007 |
| Tarefas com hora marcada nas duas cópias | `FOR UPDATE SKIP LOCKED` | ADR-008 |
| Duas cópias vendo horas diferentes | Relógio lido do banco a cada uso, sem cache | ADR-009 |
| Cancelamento chegando antes do pedido ou da escolha do frete (tópicos diferentes) | Tabela `pedido_cancelado` na logística; nas transportadoras, `cancelada` calculada de `public.pedido` e da solicitação (desde 09/12/2026) | ADR-013 |
| Notificação de algo que não aconteceu | Notificação na mesma transação da mudança | ADR-022 |
| Banco compartilhado com os outros grupos (modelo do grupo de Banco) | Solicitação e cotação no `public`, só detalhes nos nossos schemas; o que dá para calcular, calculado nas consultas | ADR-032 |

## 9. Tratamento de falhas

| Falha | Comportamento | Verificado |
|---|---|---|
| Processamento falha (banco fora, por exemplo) | 3 novas tentativas (1 s, 2 s, 4 s), depois DLT no formato do kit | Unitário (`comum/tests/test_consumidor.py`) |
| Evento fora do contrato ou com referência inexistente | Direto para a DLT, com o motivo; a fila segue | Etapa 1 (cidade inexistente) |
| Mesma mensagem 5 vezes | Efeito uma vez só | Teste de integração 1 |
| Escolhas simultâneas nas duas cópias + prazo vencendo | Um único `frete_selecionado` | Teste de integração 2 |
| Uma cópia de cada serviço cai no meio da viagem | A outra assume partições e rotinas; sem evento perdido ou repetido no banco | Teste de integração 3 |
| Redpanda fora na subida | O serviço sobe, `/health/ready` responde 503 e o produtor tenta de novo com espera crescente | Só no código (`comum/web.py`, `comum/outbox.py`) |
| Rotina em segundo plano quebra | O supervisor registra e reinicia | Só no código (`comum/tarefas.py`) |
| Mapa não carrega na tela | Origem, destino e última posição em texto | Só no código (`frontend/assets/rastreio.js`) |
| Transportadora escolhida sem caminhão | Recusa e troca automática para a próxima cotação | Etapa 3 |
| Cancelamento chega às transportadoras antes do `frete_selecionado` | A escala não agenda viagem; caminhão e motorista continuam livres | Teste de integração 4 |

## 10. Implantação

**Desenvolvimento:** `docker compose up -d --build` sobe Postgres, Redpanda, Console, as duas cópias de cada serviço, o portal (Nginx), o "Pedidos falso" e o "Usuários falso". Portas escolhidas para não conflitar com o kit. Scripts, migrações e telas vão **dentro das imagens**, porque montar pastas não funciona quando o repositório está num drive virtual (ADR-024).

**Integração na AWS (desde 27/11/2026):** a Infra publicou um ambiente na AWS (`docs/GUIA-DEPLOY-GRUPOS.md` do kit, commit `4720748`). Cada `git push` na `main` faz o build da imagem pelo GitHub Actions, envia ao ECR e sobe o contêiner nas máquinas de aplicação (`app1` e `app2`). Desde 11/12/2026, a AWS só responde pelo domínio oficial, <https://portal-b2b.printf-pedro.com.br>; o endereço do balanceador responde 403. O ambiente desliga das 00:00 às 10:00. Este repositório tem dois workflows, um por serviço (`.github/workflows/deploy-logistica.yml` e `deploy-transportadoras.yml`), copiados do modelo da Infra, com o build a partir da raiz (`-f services/<serviço>/Dockerfile`, por causa do pacote `comum`) e deploy só quando muda o código do serviço ou o `comum/`. Desde 07/12/2026 seguem o modelo novo (kit `517d1e5`): testes unitários antes do build (nosso acréscimo), varredura Trivy que barra a imagem com vulnerabilidade CRITICAL já corrigida (RNF-26), push no ECR e atualização da `app1` antes da `app2`, que só é tocada se a `app1` ficar saudável (RFI-15). A imagem base (`python:3.12.7-slim`, Debian 12.8) tinha 7 vulnerabilidades CRITICAL do sistema (gnutls, openssl, perl), e as bibliotecas Python, nenhuma. Os Dockerfiles passaram a rodar `apt-get upgrade` no build (Debian 12.15, 0 CRITICAL no Trivy). Desde 10/12, um deploy de cada serviço roda por vez, e a tag da imagem leva a tentativa, para o "Re-run" do GitHub não repetir a tag no ECR (issue #17 do kit); desde 14/12, o workflow falha se nenhuma máquina estava ligada, em vez de ficar verde sem ter atualizado nada.

As imagens sobem só com as variáveis que a AWS injeta (`DB_*`, `KAFKA_BOOTSTRAP_SERVERS`, `JWT_*`, `PORT`, `SERVICE_NAME`): conferido em 27/11/2026, com `/health/ready` em 200 nos dois serviços. Naquele dia, faltavam quatro coisas para o fluxo funcionar lá, todas resolvidas depois (a seção 10.2 conta como):

1. os 4 tópicos novos: criados pela Infra em 30/11/2026, com os consumidores no `CONTRACTS.md` do kit;
2. as tabelas: o banco da AWS passou ao grupo de Banco de Dados, e os dois serviços passaram para o modelo dele em 09/12/2026 (ADR-032);
3. o token: o RS256 do Identity-Service vale qualquer que seja o `JWT_ALGORITHM` que a AWS injeta (ADR-026);
4. as telas: na AWS, as telas são o portal do grupo de UX, que ligou as telas de Fretes à nossa API (issue #20 e PRs #23 e #29 do repositório deles). A nossa pasta `frontend/` é a tela do ambiente local.

**Cuidado com o relógio do módulo na AWS:** a hora do módulo é calculada pelo tempo real que passou desde o último ajuste. Se o relógio ficar acelerado quando o ambiente desliga, as 10 h desligado contam no fator (em 360×, 150 dias de módulo). Antes da meia-noite, o administrador deve voltar o relógio para 1×.

### 10.1 Como reproduzir

Todo o trabalho pode ser reproduzido numa máquina com o Docker Desktop, sem a AWS e sem os outros grupos: os contêineres `usuarios-falso` e `pedidos-falso` fazem o papel da Autenticação e do grupo de Pedidos (ADR-029), e o seed traz as empresas, os produtos, as 5 transportadoras e a frota de demonstração. A internet só é necessária no primeiro build, para baixar as imagens e os pacotes Python (com as versões exatas de `comum/versoes-fixas.txt`, ADR-031).

1. Com o Docker Desktop aberto, na pasta do projeto: `docker compose up -d --build`. Esperar o `docker compose ps` mostrar todos os contêineres `healthy` ou `running`.
2. Abrir <http://localhost:8088>. Os usuários de demonstração aparecem na tela de login, todos com a senha `demo`.
3. Entrar como **Administrador**. Em **Solicitações de frete**, usar o botão **Novo pedido de teste** (o formulário já vem com 24 t de soja de Sorriso/MT para Santos/SP). Em cerca de 10 s, a solicitação fica `COTADA`, com as cotações das transportadoras simuladas que têm frota para a carga.
4. Entrar como **João Silva** (comprador). Abrir a solicitação: a **comparação** mostra os selos (mais barata, mais rápida, mais pontual, recomendada pela regra), o preço por t·km e a pontualidade. Escolher uma cotação.
5. Como **Administrador**, acelerar o relógio no topo da tela (360× ou 3600×). Em **Entregas**, abrir a entrega: o motorista é escalado, a carga é coletada e o caminhão anda no mapa pelas estradas até o destino, com a linha do tempo, os 4 documentos em PDF e as ocorrências. Voltar o relógio para 1× no fim.
6. Entrar como **Rafael Moreira** (Rodovia Sul, transportadora real): em **Solicitações de frete**, cotar uma carga digitando; em **Minha frota**, cadastrar motoristas e veículos. O **Ranking** compara as transportadoras pelas entregas concluídas.
7. As mensagens de cada etapa aparecem no Redpanda Console (<http://localhost:8091>), e as APIs, em <http://localhost:8108/docs> (logística) e <http://localhost:8109/docs> (transportadoras).

Os testes da seção 11.1 rodam no mesmo ambiente: os unitários não precisam do Docker; os de integração e de carga, sim, e aceleram o relógio. Para começar do zero: `docker compose down -v`. O `README.md` tem os mesmos passos e os comandos das ferramentas de apoio (pedido de teste pelo terminal, token para a API, cancelamento).

### 10.2 Histórico da integração na AWS


**Situação na AWS em 03/12/2026 (L20, L21):** a Infra zerou o RDS em 01/12 (PostgreSQL 17) e o recriou só com o baseline do grupo de Banco de Dados (BDSD, 13 tabelas no `public`), que passou a controlar o banco: mudanças entram por `migrations/` do repositório deles. Os nossos schemas deixaram de existir lá, então os dois serviços sobem, mas não têm tabelas. O nosso DDL no formato do BDSD está em `docs/contratos/bdsd/logistica-transportadoras.sql` (gerado das migrações por `python -m comum.ferramentas.gerar_ddl_bdsd`). Testado num PostgreSQL 17 limpo sem as roles (aplica sem erro) e no nosso ambiente com os schemas recriados só a partir dele ao lado do baseline do BDSD (estrutura idêntica; 20 testes de integração passam). Falta o grupo de Banco aplicá-lo. O frontend da AWS também mudou: um contêiner só, do repositório do UX, serve `/` e todas as telas, e as nossas telas só voltam se entrarem nele (`projeto-final/public/logistica/`). Até lá, a demonstração completa roda no ambiente local (`docker compose up -d --build`).

**Dois riscos resolvidos em 03/12/2026 (L22, L23):** (1) a Infra preparou o Redpanda da AWS para TLS e usuário/senha (SASL_SSL, SCRAM-SHA-256) e passa `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_*` e `KAFKA_SSL_CAFILE` a todos os serviços; o nosso código só abria conexão sem TLS e perderia o Kafka quando ela ligasse. Agora `comum/comum/kafka.py` lê essas variáveis (sem elas, nada muda), testado contra um Redpanda com TLS e SCRAM. (2) O Identity-Service não roda na AWS (o JWKS do gateway responde 502), e sim no servidor do grupo de Autenticação, que o site do UX usa para o login. Agora `AUTH_JWKS_URL` aceita vários endereços, e o padrão tenta o gateway e depois `https://identity.matheus-alves.dev/.well-known/jwks.json` (com `User-Agent` próprio, porque o servidor recusa o do Python). Conferido com o JWKS real: a chave do `kid` publicado é encontrada, e um token com assinatura falsa continua 401.

**Situação em 07/12/2026 (L24, L25).** A conta da AWS foi suspensa em 06/12 e voltou em 07/12. O Identity-Service passou a rodar lá, e a AWS injeta `JWT_JWKS_URL`, que o serviço agora tenta primeiro (L24). O grupo de Banco de Dados não aplicou o nosso DDL: reescreveu-o (BDSD `010_logistica_transportadoras.sql`) com solicitação, cotação e transportadora no `public`, em UUID, e só tabelas de detalhe nos nossos schemas. O nosso código não usa essas tabelas, então, na AWS, as rotas que usam o banco continuam falhando. O grupo decidiu adaptar só quando o grupo de Banco terminar a parte dele (L25). A demonstração completa continua no ambiente local. **Atualização da noite de 07/12:** o grupo de Banco fechou a issue #8 (010 e 012 aplicadas no RDS) e abriu a nossa issue #7. O bloqueio da empresa caiu: a 015 e a 016 do BDSD fazem o Identity gravar `public.empresa` e os perfis, e copiaram as empresas que já existiam. O grupo de Pedidos passou a gravar o endereço de destino em `public.endereco` e o liga a `public.pedido.endereco_destino_id` (commit `9d38d52`; a origem é o endereço do fornecedor). Fica do nosso lado: reescrever a persistência dos dois serviços para as tabelas do `public` (UUID, solicitação com `origem_id` e `destino_id` obrigatórios, ligados a `public.endereco`), ler o peso em `produtos.produto_detalhe` (012) e as tabelas de detalhe do outro serviço, e dar uma empresa às transportadoras simuladas, que não existem no Identity. A decisão de demonstrar no ambiente local continua. A rodada de QA de 04/12 aprovou a lógica (213 unitários, 20 de integração e 9 testes do QA) e achou um defeito de build: sem versão exata, um build limpo instalou fastapi 0.165.1 com opentelemetry-api 1.46.0, e toda rota respondia 500 (BUG-LOG-001). As versões exatas agora ficam em `comum/versoes-fixas.txt`, usadas pelos Dockerfiles e pela `.venv` (ADR-031).

**Situação em 09/12/2026 (L25 resolvido do nosso lado).** O QA confirmou na AWS: toda rota que lia a solicitação ou a cotação respondia 500, porque as tabelas mudaram com a 010. Os dois serviços passaram para o modelo do grupo de Banco (ADR-032; [explicação 24](explicacoes/24-modelo-do-banco-do-grupo-de-banco.md)). As nossas migrações são agora uma cópia da 010 (`001_estrutura.sql`), e o ambiente local cria também as tabelas do `public` que usamos (`infra/postgres/public/`). Um teste confere que as duas cópias batem com a 010 (`comum/tests/test_modelo_bdsd.py`). O gerador de DDL (`gerar_ddl_bdsd`) foi apagado: o DDL agora é o deles. Deploy na AWS em 09/12, às 22:18 UTC, com os dois workflows verdes. Para o fluxo completo funcionar lá, falta o seed das transportadoras de demonstração (pedido na issue #7 do nosso repositório, aberta pelo grupo de Banco, e na issue #25 do BDSD).

**Situação em 10/12/2026 (L26).** O relatório diário do QA de 09/12, rodado na AWS depois do deploy, aprovou o grupo (26 de 26 verificações). O grupo de Banco aplicou no RDS as migrações 017 a 022. A 021 liga o RLS por serviço no `public`: cada `svc_*` só lê e grava o que uma matriz deles permite, montada a partir da resposta que demos na issue #25 do BDSD. Conferimos cada consulta dos dois serviços com ela, e tudo bate. A 022 grava uma trilha de auditoria, por trigger, das tabelas dos nossos schemas (menos as de controle). A 018 tirou do Identity-Service a escrita em `public.empresa`: quem grava agora é o fornecimentos-service, ao consumir o mesmo `empresa_cadastrada` que o transportadoras-service consome. Os dois correm juntos, e o nosso mandava o evento direto para a DLT quando chegava primeiro. Agora a empresa que ainda não está lá é tentada de novo (1 s, 2 s e 4 s) antes da DLT (ESP-TRP-001 1.11; dois testes de integração novos). No fim da tarde, com as telas do UX ligadas à nossa API, a conta de transportadora da AWS mostrou que lá não havia nenhuma transportadora: o `empresa_cadastrada` dela é de antes da adaptação e não é lido de novo. O serviço passou a ler também o `empresa_atualizada` (EV-06 do Identity, ligado na AWS em 10/12 com uma carga inicial das empresas existentes; ESP-TRP-001 1.12), e essa empresa vira transportadora real no deploy. As transportadoras simuladas da demonstração continuam dependendo do grupo de Banco. À noite, o QA retestou ao vivo na AWS: 68 de 68 verificações, a issue #8 fechada e o grupo aprovado.

**Situação em 14/12/2026.** Desde 11/12, a AWS só responde pelo domínio oficial (`https://portal-b2b.printf-pedro.com.br`); o endereço cru do balanceador responde 403 (kit `7b50c67`). O QA retestou por ele em 13/12 e aprovou o grupo de novo (48 de 48, com dados reais). O grupo de Pedidos levou um pedido real pelo portal até `FRETE_SELECIONADO`: a solicitação abriu 0,45 s depois do destino, a transportadora cotou, o comprador escolheu pela tela e a entrega foi criada. O grupo de Fornecimento pediu as entregas por produto (issue #9 do nosso repositório): filtro e campo `produto_id` na lista de entregas (ESP-LOG-001 1.16; [explicação 24](explicacoes/24-modelo-do-banco-do-grupo-de-banco.md), seção 10). Os workflows de deploy passaram a falhar quando nenhuma máquina estava ligada, como no modelo do kit. As transportadoras simuladas na AWS continuam esperando a resposta do grupo de Banco (issue #25 do BDSD).

## 11. Testes e validação

### 11.1 Testes automatizados

| Tipo | Onde | Quantidade | Resultado |
|---|---|---|---|
| Unitários (regras puras: escolha, selos, motor de cotação, simulação, relógio, geografia, contratos, PDFs, token, retentativas e DLT, pedido de teste, pedido de leilão, versões fixas das dependências, ids UUID e o modelo do grupo de Banco) | `comum/tests`, `services/*/tests` | 249 | Todos passam |
| Integração (contra Redpanda e PostgreSQL de verdade, conferindo banco e tópicos) | `testes_integracao/` | 26 | Todos passam, com o token RS256 (≈ 2,5 min) |
| Carga (k6) | `testes_carga/leitura.js`, `testes_carga/escrita.js` | 2 cenários | Passaram (seção 11.3) |

```bash
.venv/Scripts/python -m pytest                       # unitários
.venv/Scripts/python -m pytest testes_integracao -v  # integração (ambiente no ar)
docker run --rm -i --network logistica-grupo5_default grafana/k6:0.54.0 run - < testes_carga/leitura.js
docker run --rm -i --network logistica-grupo5_default -e TAXA=10 grafana/k6:0.54.0 run - < testes_carga/escrita.js
```

### 11.2 Os cenários distribuídos

| Cenário | Como | Conferido |
|---|---|---|
| **Mensagem duplicada** | O mesmo `pedido_criado` (mesmo `eventId`) publicado 5 vezes | 5 cópias no tópico; 1 solicitação; 1 linha em `processed_events`; 4 contadas como duplicadas nas métricas; 1 `solicitacao_frete_criada` na outbox e no tópico; 3 cotações (e não 15) |
| **Várias coisas ao mesmo tempo** | 6 escolhas simultâneas, alternando as duas cópias e os tipos de escolha, mais o relógio acelerado 100.000× no mesmo instante (o prazo de 12 h vence em menos de 1 s e a rotina das duas cópias também tenta escolher) | Respostas só 200 ou 409, no máximo um 200; 1 `frete_selecionado` na outbox e no tópico; 1 entrega |
| **Uma cópia caindo** | Com o caminhão em trânsito, `docker compose stop logistica-1 transportadoras-1`; o relógio é acelerado pelo portal (que manda para a cópia que sobrou) até a entrega | Entrega concluída só com as cópias 2; sequência de rastreio 1..N sem buraco nem repetição no banco; a viagem publicou exatamente N eventos; todas as sequências estão no tópico; 1 `entrega_concluida` na outbox |
| **Fora de ordem entre tópicos** | O `pedido_atualizado` com `CANCELADO` é publicado e processado antes; só depois chega um `frete_selecionado` do mesmo pedido | Nenhuma viagem agendada; o `frete_selecionado` foi processado (está em `processed_events`); a solicitação continua `CANCELADA` |

Mais o **fluxo completo**: pedido → 3 cotações → comparação → escolha do comprador → viagem → `entrega_concluida`, com o mesmo `correlationId` do começo ao fim, notificações, pontualidade e os 4 documentos.

### 11.3 Carga

Critério do kit (guia, seção 10.2): p95 de leitura ≤ 500 ms com 200 requisições simultâneas e menos de 1% de erros. Cenário: 200 usuários virtuais, sem pausa, por 30 s, chamando pelo portal a lista de entregas, o rastreio e a comparação.

| Métrica | Resultado |
|---|---|
| Requisições | 26.433 (866 por segundo) |
| Erros | 0% |
| p95 lista de entregas | 477 ms |
| p95 rastreio | 474 ms |
| p95 comparação | 470 ms |

Passou, **com pouca folga**. O limite vem do pool de 5 conexões por cópia (10 no total), que é regra do kit. A carga real da tela é bem menor: 200 telas abertas consultando a cada 5 s dão 40 requisições por segundo, 20 vezes menos que o teste.

**Escrita.** Critério do kit: p95 de escrita ≤ 1000 ms. O script é mais rígido: 500 ms para criar o pedido e para escolher o frete, e 20 s do pedido às cotações. O cenário (`testes_carga/escrita.js`) faz o fluxo inteiro, 10 pedidos novos por segundo durante 60 s: o admin cria o pedido de teste (o `pedidos-falso` publica `pedido_criado`), o teste espera as cotações, o comprador escolhe a mais barata, o teste espera a transportadora escalar o caminhão e, no fim, cancela o pedido para liberar a frota.

| Métrica | Resultado |
|---|---|
| Pedidos | 601 |
| Requisições | 5.238, 0% de erros |
| p95 da escolha do frete (API-06) | 9,7 ms |
| p95 da criação do pedido | 2,8 ms |
| Do pedido às cotações (p95) | 511 ms (o teste consulta a cada 0,5 s, então esse é o mínimo que ele mede) |
| Solicitações duplicadas | 0 |
| Viagens com caminhão escalado | 491 |
| Sem caminhão livre na hora da escolha | 86 |
| Sem cotação (nenhuma transportadora com frota livre) | 24 |
| Caminhão ou motorista em duas viagens ativas ao mesmo tempo | 0, em 233 consultas ao banco durante o teste (a cada 0,3 s) |

Passou com folga. Os 110 pedidos sem caminhão não são erro: a frota do seed tem 7 caminhões de granel, e, com vários pedidos ao mesmo tempo, a disputa é real. O resultado mostra as regras funcionando sob carga: ninguém cotou sem frota livre (D20), a recusa da viagem levou à próxima cotação ou ao `frete_indisponivel` (RN-23 e RN-24 da ESP-LOG-001), e a reserva condicional nunca deu o mesmo caminhão ou motorista a duas viagens.

**Na máquina do QA (rodada de 04/12/2026, BUG-LOG-002).** O grupo de Teste e Qualidade rodou os dois cenários num WSL2 com 3,7 GiB de memória para tudo: Redpanda, PostgreSQL, as 4 cópias, os falsos, o portal e o k6. O resultado foi 0% de erros HTTP e nenhuma solicitação duplicada, mas o p95 passou do limite: 2,48 s na lista de entregas, 2,35 s no rastreio e 2,08 s na comparação; na escrita, 909 ms na escolha do frete e 33 s do pedido às cotações, com 342 iterações descartadas pelo k6. As regras continuaram certas sob carga, e o tempo foi gasto na fila do pool de 5 conexões por cópia (regra do kit) numa máquina com menos memória. Fica como limitação (seção 13): o critério de desempenho depende da máquina, e a folga já era pouca na nossa.

### 11.4 Validação por etapa

Além dos testes automatizados, cada etapa foi validada no ambiente com um roteiro de verificações: 31 na etapa 2, 49 na etapa 3 e 65 na etapa 4, todas passando, e as telas conferidas no navegador. Os resultados estão nas [explicações](explicacoes/).

### 11.5 Especificações para o grupo de Teste e Qualidade

As especificações [ESP-LOG-001](especificacoes/ESP-LOG-001_Logistica.md) (21 requisitos funcionais, 96 critérios de aceitação, todas as 19 rotas do serviço; versão 1.16) e [ESP-TRP-001](especificacoes/ESP-TRP-001_Transportadoras.md) (14 requisitos funcionais, 46 critérios, 17 rotas; versão 1.12) seguem o modelo ERS-LLM v1.2 do QA. Elas descrevem o código como ele é: os exemplos de resposta e de erro foram capturados do ambiente, e os valores de cotação, distância, datas e sorteio foram calculados pelas mesmas funções do código. Os critérios mais específicos (escolha e replay, cancelamento, DLT com 3 retentativas, Redpanda fora do ar, sorteio do motorista, parada, atraso e entrega da viagem) foram conferidos no ambiente. Escrever as especificações revelou quatro defeitos, corrigidos e cobertos por teste (ver a [explicação 07](explicacoes/07-especificacoes-ers-llm.md)). A versão 1.2 da ESP-LOG-001 acrescentou notificações, ocorrências e documentos e revelou um quinto: uma ocorrência só com espaços era gravada vazia ([explicação 09](explicacoes/09-pedido-de-teste-e-carga-de-escrita.md)). Uma caça aos bugs em 23/11/2026 achou mais seis, reproduzidos no ambiente e corrigidos com teste ([explicação 13](explicacoes/13-caca-aos-bugs.md)).

### 11.6 Validação na AWS de integração

| Data | Quem | O que foi conferido | Resultado |
|---|---|---|---|
| 09/12/2026 | QA, relatório diário | Saúde, login, perfis e as rotas de leitura dos dois serviços, depois da adaptação ao banco do grupo de Banco (ADR-032) | Aprovado: 26 de 26; as 16 rotas que respondiam 500 na véspera passaram |
| 10/12/2026 | QA, reteste ao vivo (issue #8) | Rotas por perfil, isolamento entre empresas, erros RFC 7807, `X-Correlation-Id`, notificações e relógio | Aprovado: 68 de 68, nenhum 500; BUG-AWS-LOG-001 fechado |
| 10/12/2026 | Grupo 5 | Transportadora real criada pelo `empresa_atualizada` (EV-06), vendo as cargas reais do grupo de Pedidos; motoristas e veículos cadastrados pelo portal do UX | Funcionando |
| 13/12/2026 | Grupo de Pedidos | Fluxo completo pelo portal: demanda, venda direta, destino, solicitação de frete (aberta 0,45 s depois do destino), cotação da transportadora, escolha do frete pela tela e entrega criada; pedido em `FRETE_SELECIONADO` | Funcionando |
| 13/12/2026 | QA, rodada 5 (commit `1bcbf7d`) | Domínio oficial, com dados reais: transportadora, frota, solicitação `SELECIONADA`, comparação, entrega `EM_TRANSITO` com o rastreio, isolamento entre empresas e perfis; mais os testes unitários | Aprovado: 48 de 48 e 249 de 249 |

Na AWS, só cota a transportadora real, digitando: as 5 transportadoras simuladas da demonstração dependem de uma migração do grupo de Banco (seção 15). O fluxo com cotação automática, os cenários distribuídos e a carga foram validados no ambiente local (seções 11.1 a 11.3), que é o que a seção 10.1 reproduz.

## 12. Registro de decisões (ADRs)

### Índice

| ADR | Decisão | Pauta | Situação |
|---|---|---|---|
| 001 | Dois serviços, como no kit | D1 | Aceita |
| 002 | Integração só por eventos | kit | Aceita |
| 003 | Um schema por serviço, usuário só com DML | kit, K1, K2 | Aceita |
| 004 | Outbox transacional | D13 | Aceita |
| 005 | Consumo idempotente, retentativas e DLT | kit, K5 | Aceita |
| 006 | Ordem por chave de partição e por sequência | kit | Aceita |
| 007 | Gravação condicional para recursos disputados | — | Aceita |
| 008 | `FOR UPDATE SKIP LOCKED` nas rotinas | D14 | Aceita |
| 009 | Relógio do módulo no banco, sem cache | D18 | Aceita |
| 010 | Escolha pelo comprador, regra do kit como padrão | D5 | Depende do professor (P2) |
| 011 | Dados de carga no `pedido_criado` | D2 | Aceita pelo grupo de Pedidos (ESP-PED-001 v2.1); desde 09/12, a carga é lida de `public.pedido` (ADR-032) |
| 012 | Tópicos novos para rastreio, conclusão e indisponibilidade | D12 | Aceita pela Infra em 30/11/2026 |
| 013 | Cancelamento antes do pedido | — | Aceita |
| 014 | Transportadoras simuladas e real | D3, D7 | Aceita |
| 015 | Viagem calculada pelo relógio, com marco | D8, D9 | Aceita |
| 016 | Escala sorteada, recusa e troca | D19, D20 | Aceita |
| 017 | Cópia local da pontualidade | — | Aceita |
| 018 | Tela por consulta a cada 5 s | D10 | Aceita |
| 019 | Telas próprias, portal e usuários de demonstração | D11, D23 | Aceita |
| 020 | Python, FastAPI, `psycopg` 3 e pacote `comum` | D16 | Aceita |
| 021 | Documentos demonstrativos em PDF | D21 | Aceita |
| 022 | Notificações no portal | D22 | Aceita |
| 023 | Contingência com JSON Schema | D23 | Aceita |
| 024 | Ambiente próprio, arquivos dentro das imagens | — | Aceita |
| 025 | CNH mascarada na origem | D19 | Aceita |
| 026 | Token do grupo de Autenticação | D25 | Aceita; em uso na AWS desde 07/12/2026 |

### ADR-001: Dois serviços, como no kit

- **Contexto:** o kit já reserva `logistica-service` e `transportadoras-service`, com porta, schema, usuário e rota.
- **Decisão:** manter os dois. Rastreio na logística; cotação, frota e viagem nas transportadoras.
- **Alternativas:** um terceiro serviço só de rastreio, que exigiria porta, schema e rota novos de dois outros grupos.
- **Consequências:** nenhuma dependência nova de infraestrutura; a logística concentra muito (seção 3.2), aceito.

### ADR-002: Integração só por eventos

- **Contexto:** regra do kit: nenhum serviço avança o fluxo chamando outro por HTTP.
- **Decisão:** todo passo entre serviços é um evento no Redpanda. A única leitura entre serviços (pontualidade) usa cópia local (ADR-017).
- **Alternativas:** HTTP para a comparação perguntar a pontualidade.
- **Consequências:** um serviço fora do ar não trava o outro; o fluxo fica assíncrono, e por isso precisamos de idempotência, ordem e outbox.

### ADR-003: Um schema por serviço, usuário só com DML

- **Contexto:** o kit isola cada serviço num schema, mas dava os GRANTs antes de criar as tabelas (K1) e conectava como superusuário (K2).
- **Decisão:** migrações executadas como `portal_ddl`, com os GRANTs no fim; cada serviço conecta com o seu `svc_*`.
- **Consequências:** um serviço não consegue ler o banco do outro nem por engano. As migrações precisam ir para o grupo de Banco.

### ADR-004: Outbox transacional

- **Contexto:** gravar no banco e publicar no Kafka são duas operações; o serviço pode cair entre elas.
- **Decisão:** o evento é gravado na tabela `outbox` na mesma transação; uma rotina publica em ordem, com uma trava (`pg_try_advisory_xact_lock`) para só uma cópia publicar por vez.
- **Alternativas:** publicar depois do commit e aceitar a perda.
- **Consequências:** nenhum evento se perde; um evento pode sair duas vezes ("pelo menos uma vez"), o que a idempotência resolve. A trava limita a vazão de publicação, suficiente para o volume do portal.

### ADR-005: Consumo idempotente, retentativas e DLT

- **Contexto:** o Kafka e a outbox entregam pelo menos uma vez. O kit guardava os eventos processados em memória (K5).
- **Decisão:** `processed_events` gravado na mesma transação da alteração; 3 novas tentativas (1 s, 2 s, 4 s); evento inválido ou falha permanente vai para `<servico>.dlt`; o offset só é confirmado depois.
- **Consequências:** efeito exatamente uma vez no banco (teste de integração 1); uma mensagem ruim não trava a fila.

### ADR-006: Ordem por chave de partição e por sequência

- **Contexto:** o Kafka só garante ordem dentro de uma partição.
- **Decisão:** chave = `aggregateId` (pedido ou solicitação). No rastreio, cada evento leva `sequencia`, e a logística ignora sequência antiga.
- **Consequências:** o caminhão nunca volta no mapa, mesmo com reentrega (teste de integração 3).

### ADR-007: Gravação condicional para recursos disputados

- **Contexto:** a escolha do frete pode vir do comprador e da rotina de prazos, nas duas cópias, ao mesmo tempo; o mesmo vale para a troca de transportadora e para a reserva de caminhão.
- **Decisão:** gravar só se o recurso ainda estiver livre (`WHERE status = 'COTADA'`, `WHERE cotacao_escolhida_id = <recusada>`, `WHERE viagem_atual_id IS NULL`) e conferir quantas linhas mudaram.
- **Alternativas:** `FOR UPDATE` na lista inteira de caminhões, que fazia a segunda viagem ser recusada mesmo sobrando caminhão (problema encontrado na etapa 3).
- **Consequências:** uma única vencedora sem coordenador central (teste de integração 2; etapa 3, três escolhas para dois caminhões).

### ADR-008: `FOR UPDATE SKIP LOCKED` nas rotinas

- **Contexto:** prazos e passos da viagem são tarefas com hora marcada, e as duas cópias rodam as rotinas.
- **Decisão:** cada cópia pega o trabalho vencido com `FOR UPDATE SKIP LOCKED`; o que a outra está tratando é pulado.
- **Alternativas:** só uma cópia rodar as rotinas (para se ela cair); um lease com expiração.
- **Consequências:** sem coordenador; se uma cópia cai, a outra continua (teste de integração 3).

### ADR-009: Relógio do módulo no banco, sem cache

- **Contexto:** a apresentação precisa mostrar dias de viagem em minutos (D18).
- **Decisão:** toda regra de tempo usa `base_virtual + (agora_real − base_real) × fator`, com estado no banco de cada serviço, propagado por `relogio_ajustado` com versão. Leitura a cada uso, sem cache. A rodada automática de 10 s é tempo técnico e corre na hora real.
- **Alternativas:** cache de 2 s, que na etapa 2 deixou as cópias até 2 horas de módulo uma da outra a 3600×.
- **Consequências:** as cópias e os serviços sempre concordam; o relógio acelerado vale só para o nosso módulo.

### ADR-010: Escolha pelo comprador, regra do kit como padrão

- **Contexto:** o kit chama de "inegociável" a regra do menor preço; o grupo quis que o comprador escolha.
- **Decisão:** o comprador escolhe em até 12 h ou clica em "automático"; a regra do kit vale no botão e quando o prazo vence. `Idempotency-Key` obrigatória, guardada no banco.
- **Consequências:** a regra do kit continua testável; precisa do aval do professor (P2).

### ADR-011: Dados de carga no `pedido_criado`

- **Contexto:** sem origem, destino, tipo e peso não há cotação nem mapa.
- **Decisão:** pedir ao grupo de Pedidos os campos ([proposta](contratos/proposta-grupo-pedidos.md)); plano B: cópias locais dos eventos de Produtos, Fornecimento e Autenticação.
- **Consequências:** maior dependência externa do projeto; até o acordo, o "Pedidos falso" publica no formato proposto, validado pelo mesmo JSON Schema (ADR-023). O grupo de Pedidos aceitou a proposta (ESP-PED-001 v2.1, issue #1). Desde 09/12/2026, com o banco do grupo de Banco, a carga é lida de `public.pedido`, que o grupo de Pedidos grava antes de publicar o evento (ADR-032).

### ADR-012: Tópicos novos

- **Contexto:** o kit não tem como avisar posição, conclusão nem indisponibilidade do frete, e `pedido_atualizado` é do grupo de Pedidos.
- **Decisão:** `rastreio_atualizado`, `entrega_concluida`, `frete_indisponivel` e `relogio_ajustado`.
- **Alternativas:** `PATCH` HTTP no serviço de Pedidos (contra a regra do kit); publicar no tópico de outro grupo.
- **Consequências:** dependia da aprovação da Infra (P3). Aprovado em 30/11/2026: os 4 tópicos estão no kit, com os consumidores no `CONTRACTS.md`.

### ADR-013: Cancelamento antes do pedido

- **Contexto:** `pedido_criado` e `pedido_atualizado` são tópicos diferentes; não há ordem garantida entre eles.
- **Decisão:** um cancelamento de pedido desconhecido é guardado em `pedido_cancelado`; o pedido que chega depois não abre solicitação.
- **Consequências:** nenhum frete é contratado para pedido já cancelado.
- **Complemento (depois da etapa 5):** o mesmo problema existia entre `pedido_atualizado` e `frete_selecionado` nas transportadoras: com o cancelamento chegando primeiro, a escala agendava a viagem e prendia caminhão e motorista. Agora a escala confere se a solicitação foi cancelada. O teste de integração 4 reproduz a ordem ruim; ele falhou antes da correção e passa depois.

### ADR-014: Transportadoras simuladas e real

- **Contexto:** não há transportadoras de verdade; o mockup do UX tem tela para a transportadora digitar a cotação.
- **Decisão:** cinco transportadoras simuladas com perfis diferentes (motor de preço por distância, peso e tipo) e uma real (Rodovia Sul), que só cota digitando. As duas cotações viajam no mesmo evento.
- **Alternativas:** API de agregador (feita para encomendas, não para carga fechada).
- **Consequências:** a comparação tem escolhas reais a fazer; o motor fica atrás de uma interface para trocar depois.

### ADR-015: Viagem calculada pelo relógio, com marco

- **Contexto:** posição sem GPS; o relógio pode ser acelerado.
- **Decisão:** a posição sai do relógio (fração do tempo entre coleta e chegada); quando o atraso aparece, o cálculo parte de um "marco" no ponto atual. A rota segue as estradas: trechos do OSRM entre cidades vizinhas, gravados em `comum/comum/dados/estradas.json` e encadeados pelo caminho mais curto (D9, desde 23/11/2026; antes, linha reta de 60 pontos). Um passo da viagem a cada 30 min da hora do módulo, entre 2 s e 30 s reais (D10, desde 23/11/2026; antes, 30 s reais fixos).
- **Consequências:** acelerar o relógio acelera a viagem sem mudar código; o caminhão nunca volta; o mapa mostra o caminho pelas estradas sem depender de internet. O preço continua usando a distância estimada (D15).

### ADR-016: Escala sorteada, recusa e troca

- **Contexto:** a transportadora vencedora pode não ter caminhão livre no momento da escolha.
- **Decisão:** só cota quem tem frota livre; na escala, sorteio reproduzível (semente = id da entrega) e reserva condicional; sem frota, `VIAGEM_RECUSADA`, e a logística troca para a próxima cotação.
- **Consequências:** nenhum pedido fica parado por falta de caminhão enquanto houver outra cotação.

### ADR-017: Cópia local da pontualidade

- **Contexto:** a comparação precisa da pontualidade, que é das transportadoras.
- **Decisão:** a logística atualiza `desempenho_transportadora` a cada entrega concluída, que ela mesma acompanha. O ranking completo é calculado no serviço de transportadoras com os dados dele.
- **Consequências:** a tela de comparação não depende do outro serviço; os dois números podem divergir por instantes (consistência eventual).

### ADR-018: Tela por consulta a cada 5 s

- **Contexto:** o evento de rastreio chega a uma cópia; a tela pode estar na outra.
- **Decisão:** a tela consulta o banco pela API a cada 5 s.
- **Alternativas:** SSE ou WebSocket, que exigem repassar o evento entre as cópias e ajustes no gateway.
- **Consequências:** simples e funciona com qualquer cópia; até 5 s de atraso na tela (a posição muda a cada 30 s).

### ADR-019: Telas próprias, portal e usuários de demonstração

- **Contexto:** rastreio e comparação foram pedidos a nós; o UX entregou o design.
- **Decisão:** telas próprias no layout do mockup, servidas por um Nginx que também faz o papel do gateway; login de demonstração pelo `usuarios-falso` (só desenvolvimento).
- **Consequências:** demonstração independente dos grupos de UX e Autenticação; o caminho das telas no gateway do kit ainda precisa ser combinado.

### ADR-020: Python, FastAPI, `psycopg` 3 e pacote `comum`

- **Contexto:** o kit usa `psycopg2` (síncrono) e uma pasta `common` que não entrava na imagem (K4).
- **Decisão:** `psycopg` 3 assíncrono com `psycopg_pool`; código compartilhado como pacote `comum` instalado nas duas imagens.
- **Consequências:** nenhuma consulta trava o processo; os boilerplates do kit não foram reaproveitados, e as correções estão registradas na [análise do kit](04-analise-do-kit.md).

### ADR-021: Documentos demonstrativos em PDF

- **Decisão:** CT-e, romaneio, nota fiscal e comprovante de coleta gerados na hora com `fpdf2`, com marca d'água "sem valor fiscal" e número fictício estável.
- **Consequências:** nada guardado; documento fiscal real fica fora do escopo.

### ADR-022: Notificações no portal

- **Decisão:** notificações por empresa e papel, gravadas na mesma transação da mudança; contador no sino.
- **Alternativas:** e-mail ou SMS.
- **Consequências:** nunca avisa algo desfeito; não chega a quem está fora do portal.

### ADR-023: Contingência com JSON Schema

- **Decisão:** `publicar_pedido_falso`, `cancelar_pedido_falso` e o contêiner `pedidos-falso` fazem o papel do grupo de Pedidos, sempre no formato validado pelo mesmo JSON Schema que o serviço usa. O `pedidos-falso` também tem rotas só do admin para criar e cancelar pedidos de teste (botão na tela de solicitações e teste de carga de escrita); elas publicam no Kafka, como o grupo de Pedidos faria, e não chamam nenhum serviço nosso.
- **Consequências:** os testes não passam com um formato que o serviço real recusaria. A demonstração não depende do terminal para criar pedidos.

### ADR-024: Ambiente próprio, arquivos dentro das imagens

- **Contexto:** montar pastas do host não funcionou no drive em que o repositório está.
- **Decisão:** `docker-compose.yml` próprio, com scripts, migrações e telas copiados para dentro das imagens.
- **Consequências:** funciona em qualquer máquina do grupo; mudar uma migração exige `docker compose down -v` e mudar uma tela exige `--build`.

### ADR-025: CNH mascarada na origem

- **Decisão:** a CNH sai do serviço de transportadoras já mascarada; a logística nunca vê o número completo.
- **Consequências:** o dado pessoal fica num lugar só; a transportadora vê a CNH completa só na tela da própria frota.

### ADR-026: Token do grupo de Autenticação

- **Contexto:** o kit usa HS256 com chave compartilhada, o que permite a qualquer serviço emitir tokens. O grupo de Autenticação definiu RS256 com JWKS e os claims `tenant_id` e `active_scope` (L16).
- **Decisão:** validar o token RS256 com a chave pública do `kid` (JWKS com cache de 1 hora), com cada algoritmo conferido só com a sua chave. `BUYER`, `SUPPLIER` e `CARRIER` viram comprador, fornecedor e transportadora; `iss` (`identity-service`) e `aud` (`b2b-platform`) são conferidos; o admin do módulo é o administrador da plataforma (`platform_role` `PLATFORM_ADMIN`, ou a permissão `logistica:admin`); `TENANT_ADMIN` sozinho recebe 403; token sem empresa ou escopo (login, visão de grupo) recebe 403 `CONTEXTO_NAO_SELECIONADO`. `JWT_ALGORITHM=HS256` aceita também o formato do kit. Revisado em 30/11/2026: o RS256 passou a valer qualquer que seja `JWT_ALGORITHM`, porque a AWS injeta `HS256` por padrão e o token real era recusado (L18).
- **Alternativas:** esperar o kit mudar (o login real não funcionaria); tratar `TENANT_ADMIN` como admin (o administrador de uma empresa veria as entregas de todas e mexeria no relógio).
- **Consequências:** nenhum serviço consegue forjar token; o portal entra com o mesmo token dos outros grupos. Revisado em 10/11/2026 com o código do Identity-Service: a primeira versão não conferia `aud`, e o PyJWT recusa um token com `aud` quando a audiência esperada não é informada, então todo token real seria recusado com 401 ([explicação 08](explicacoes/08-token-do-identity-service.md)).

### ADR-027: Frete só depois do fechamento do leilão

- **Contexto:** o professor definiu em 12/11/2026 que o pedido nasce na abertura do leilão e que o comprador só é definido no fechamento. O `pedido_criado` de um leilão chega sem `compradorId` e, como o destino é o local do comprador, sem `destino`. O nosso contrato exigia os dois, e o pedido iria para a DLT.
- **Decisão:** a solicitação de frete só abre quando o pedido tem comprador e destino (D26). Sem eles, o pedido fica em `logistica.pedido_aguardando`; o `pedido_atualizado` que traz `compradorId` ou `destino` (qualquer status, exceto `CANCELADO`) completa o pedido, com o lance vencedor por cima. Pedido e fechamento são guardados em colunas separadas, porque vêm de tópicos sem ordem garantida entre si, e a linha é travada para as duas cópias não abrirem duas solicitações.
- **Alternativas:** cotar já na abertura do leilão (as transportadoras cotariam um frete sem destino, que talvez nunca aconteça); manter os campos obrigatórios (todo pedido de leilão iria para a DLT); ler o fechamento do tópico do leilão (`negociacao_fechada`), o que nos amarraria ao formato de mais um grupo.
- **Consequências:** o prazo de 12 h para o comprador escolher conta a partir do fechamento. O grupo de Pedidos confirmou o formato em 19/11/2026: `VENDA_CONCLUIDA` traz o comprador e `AGUARDANDO_FRETE` traz a carga completa, com o destino; os campos se juntam e a solicitação abre no `AGUARDANDO_FRETE` ([explicação 10](explicacoes/10-pedido-de-leilao.md)).

### ADR-028: Nova rodada de cotação depois do frete indisponível

- **Contexto:** o grupo de Pedidos não cancela o pedido quando o frete fica indisponível, porque a venda já foi concluída e o estoque já teve baixa (ESP-PED-001, RN-22 e D-05). Eles esperam uma nova `solicitacao_frete_criada` (issue #1 do nosso repositório).
- **Decisão:** na mesma transação do `frete_indisponivel`, a logística abre outra solicitação para o mesmo pedido, com `rodada` + 1 e a mesma carga (D27). A solicitação passa a ser única por (pedido, rodada), e a `tentativa` da entrega por solicitação.
- **Alternativas:** manter o cancelamento (o pedido ficaria parado do lado de Pedidos); deixar uma pessoa reabrir pela tela (exigiria uma rota nova e alguém acompanhando cada pedido).
- **Consequências:** um pedido sem transportadora possível fica tentando a cada 12 h do módulo, sem limite. A comparação, o rastreio e a tela de solicitações mostram cada rodada separada ([explicação 11](explicacoes/11-nova-rodada-e-cidades.md)).

### ADR-029: Funcionar sem os falsos

- **Contexto:** o login das telas, as transportadoras e o botão de pedido de teste dependiam dos contêineres falsos. Sem eles, ninguém entrava nas telas e nenhuma transportadora existia para as empresas reais.
- **Decisão:** as telas usam o fluxo de login do Identity-Service (login, troca de contexto, renovação), e o `usuarios-falso` imita essas rotas no mesmo formato. O portal lê o endereço da Autenticação de `AUTH_URL`. O `transportadoras-service` consome `empresa_cadastrada` e cria uma transportadora real para cada empresa com escopo `CARRIER`. Os falsos ficam opcionais (D28).
- **Alternativas:** manter o login de demonstração (as telas só funcionariam com o falso); cadastrar transportadoras por uma tela nossa (duplicaria o cadastro da Autenticação).
- **Consequências:** o mesmo código serve à demonstração e ao ambiente da turma. A transportadora real começa aceitando os 4 tipos de carga, porque o evento não informa quais ela leva ([explicação 12](explicacoes/12-sem-os-falsos.md)).

### ADR-030: Um pedido de cada vez entre tópicos diferentes

- **Contexto:** o QA (30/11/2026) reproduziu um pedido cancelado com a solicitação de frete ABERTA. O `pedido_criado` e o `pedido_atualizado` CANCELADO vêm de tópicos diferentes, sem ordem entre si, e as duas cópias os tratavam ao mesmo tempo. Cada transação conferia a situação antes de a outra gravar (a abertura não via o cancelamento; o cancelamento não via a solicitação). Reproduzido aqui: 1 a 4 pedidos errados em 40.
- **Decisão:** antes de ler ou gravar qualquer linha do pedido, cada tratador trava o pedido com uma trava consultiva do Postgres presa à transação (`pg_advisory_xact_lock` sobre `"pedido:<pedidoId>"`): abertura, fechamento do leilão, cancelamento e rastreio (a viagem recusada abre nova rodada). A rotina de prazos, que já travou a solicitação ao escolhê-la, só tenta a trava e, se o pedido estiver ocupado, deixa para o segundo seguinte (ESP-LOG-001, RN-38).
- **Alternativas:** isolamento `SERIALIZABLE` (resolveria, mas com erros de serialização a tratar em todo o serviço); `FOR UPDATE` numa linha do pedido (não há linha antes de o pedido chegar, que é justamente o caso da corrida); um só tópico para os eventos do pedido (depende do grupo de Pedidos e do kit).
- **Consequências:** os eventos do mesmo pedido passam a ser tratados um por vez; pedidos diferentes continuam em paralelo. A ordem de travar é sempre a mesma (pedido antes de linhas), para não haver espera cruzada. Teste novo: 40 pares de abertura e cancelamento publicados juntos, 6 rodadas sem erro ([explicação 19](explicacoes/19-defeitos-do-qa-cancelamento-e-peso.md)).

### ADR-031: Versões exatas das dependências

- **Contexto:** o QA (04/12/2026) fez um build limpo do commit `a3c25a2` e toda rota respondeu 500 (BUG-LOG-001). O `pyproject.toml` só dava a versão mínima (`fastapi>=0.115`), então cada build baixava a mais nova de tudo. Naquele dia veio o fastapi 0.165.1 com o opentelemetry-api 1.46.0, que mudou o `get_logger`: o fastapi quebrava em toda requisição. Reproduzido aqui no mesmo Python 3.12.7. O fastapi 0.165.2 já corrigiu, mas outro build poderia pegar outra combinação ruim.
- **Decisão:** `comum/versoes-fixas.txt` lista a versão exata de cada pacote instalado, inclusive os que as nossas dependências puxam. É o conjunto da imagem que passou nos testes. Os Dockerfiles e a `.venv` instalam com `pip install -c comum/versoes-fixas.txt`. O `pyproject.toml` ganhou limite superior em cada dependência e exclui o opentelemetry-api 1.46. Um teste confere que toda dependência do `pyproject.toml` tem versão fixa dentro da faixa e que os Dockerfiles usam o arquivo.
- **Alternativas:** só `opentelemetry-api<1.46` (resolve este caso, mas não o próximo); ferramenta de lock (`pip-tools`, `uv`, Poetry), que seria mais uma ferramenta para o grupo aprender; imagem base com as dependências já instaladas (outra imagem para manter).
- **Consequências:** todo build instala as mesmas versões, aqui, no QA e na AWS. Atualizar uma versão passa a ser uma mudança no arquivo, testada antes do commit. As correções de segurança das bibliotecas não chegam sozinhas: é preciso atualizar o arquivo ([explicação 23](explicacoes/23-versoes-fixas-e-rodada-de-qa.md)).

### ADR-032: Persistência no modelo do grupo de Banco de Dados

- **Contexto:** desde 01/12/2026, o banco da AWS é do grupo de Banco de Dados (BDSD). Eles não aplicaram o nosso DDL: reescreveram-no na migração 010. Solicitação, cotação e transportadora foram para o `public`, com ids UUID e chaves estrangeiras para `public.pedido` e `public.empresa`. Os nossos schemas ficaram só com tabelas de detalhe, e colunas que dava para calcular sumiram (rodada, posição, pontualidade). Na AWS, o nosso código não achava as tabelas: as rotas respondiam 500 (QA, 09/12/2026). O grupo decidiu esperar o grupo de Banco terminar a parte dele (07/12) antes de adaptar (L25).
- **Decisão:** usar as tabelas da 010 como estão. Cada serviço tem um `consultas.py` com subconsultas que juntam o `public` e o nosso schema e devolvem os mesmos nomes de campo de antes: a API, as telas e as regras não mudaram. O que pode ser calculado é calculado: a rodada (ordem da solicitação no pedido), a coleta prevista, a posição e o progresso (último rastreio), o `no_prazo` e o atraso (entrega × data prometida, a mesma regra nos dois serviços, em `comum/consultas_bdsd.py`) e a pontualidade. O pedido é lido de `public.pedido`, gravado pelo grupo de Pedidos antes do evento. A cotação nasce `EMITIDA` no `transportadoras-service`, e a logística a aceita (`VALIDA`) ou recusa (`RECUSADA_TARDE`) por gravação condicional. Id que não é UUID responde 404 na rota e vai à DLT no evento (`comum/ids.py`).
- **Alternativas:** pedir ao grupo de Banco para aplicar o nosso DDL original (eles já tinham decidido o modelo, e o banco é deles); manter as nossas tabelas ao lado das do `public` (dados duplicados que divergem); criar views no banco (mudaria a 010, que não é nossa).
- **Consequências:** o mesmo código roda no ambiente local e na AWS, e o ambiente local cria as mesmas tabelas (cópia da 010, conferida por teste). Seguimos a leitura cruzada que a 010 prevê (a logística lê o detalhe da cotação, e as transportadoras, o detalhe da solicitação), embora o kit proíba ler o schema de outro serviço: o banco da AWS é o do grupo de Banco (L25). A logística passou a depender de dados que outros grupos gravam antes de publicar (pedido, empresa): sem eles, o evento vai à DLT. As transportadoras simuladas precisam de empresa no `public` (seed 900). Ao adaptar, uma regra deixou de ser garantida pelo banco, "uma cotação por transportadora em cada solicitação" (RN-07); a logística passou a conferi-la ([explicação 24](explicacoes/24-modelo-do-banco-do-grupo-de-banco.md)).

## 13. Limitações conhecidas

| Limitação | Efeito | Possível evolução |
|---|---|---|
| 132 cidades com coordenadas aproximadas (todas as capitais e os principais polos); rota pelas estradas entre elas, com o traçado gerado uma vez | Cidade fora da lista vai para a DLT; o preço usa a distância estimada, e não a da estrada | Base do IBGE com os 5.570 municípios; preço pela distância da estrada |
| Pedido sem transportadora possível tenta para sempre | Uma nova rodada a cada 12 h do módulo, com notificação a cada vez (ADR-028) | Limite de rodadas combinado com o grupo de Pedidos |
| Transportadoras simuladas só no ambiente local | Na AWS, só a transportadora real cota (digitando); as 5 simuladas dependem do grupo de Banco | Migração de exceção do grupo de Banco com as 5 transportadoras fictícias (issue #25 do BDSD) |
| Migrações sem controle de versão | Só rodam com o banco vazio | Ferramenta de migração (Alembic, Flyway) |
| Publicação da outbox serializada | Vazão de publicação limitada | Trava por chave em vez de global |
| p95 de leitura perto de 500 ms com 200 usuários | Pouca folga no critério do kit; na máquina do QA (WSL2, 3,7 GiB), p95 de 2 a 2,5 s, sem erros (BUG-LOG-002) | Índices específicos, cache de leitura curta, mais cópias |
| Notificações por empresa, não por usuário | Todos da empresa veem as mesmas | Destinatário por usuário |
| Transportadora real começa com os 4 tipos de carga | O `empresa_cadastrada` não diz o que a empresa transporta; ela só cota o que a frota comporta (ADR-029) | A Autenticação incluir os tipos de carga no evento |
| Especificações ERS-LLM sem o parecer formal do gate G1 | O QA as usou como base da auditoria (ESP-LOG-001 1.12 e ESP-TRP-001 1.8), mas não emitiu o parecer do gate | Parecer do QA sobre as versões atuais (ESP-LOG-001 1.16 e ESP-TRP-001 1.12) |
| O relógio do módulo nunca volta, e cada rodada da integração o adianta | Depois de muitas rodadas no mesmo ambiente, as CNHs do seed vencem e as transportadoras param de cotar; a suíte avisa e pede `docker compose down -v` | Seed com CNHs de validade longa, ou recriar o ambiente antes de cada rodada |
| O relógio do módulo só acelera e adianta | Um teste não consegue pôr o relógio num instante exato; os critérios com data conferem relações a partir do `aberta_em` | Rota de teste para fixar o relógio, só no ambiente de desenvolvimento |
| Leitura cruzada e RLS no banco da AWS (L25, L26) | Cada serviço lê, só para consulta, a tabela de detalhe do outro, como a migração 010 do grupo de Banco prevê; na AWS, o que a matriz de permissões da 021 não libera falha, e o ambiente local não tem esse controle | Evento com os dados de que cada lado precisa; toda leitura nova combinada antes com o grupo de Banco |
| DLT sem ferramenta de reprocessamento | Um evento na DLT fica registrado com o motivo, mas voltar a processá-lo exige publicá-lo de novo | Ferramenta que republica um evento da DLT |
| `SEM_TRANSPORTADORA` com dois status | 404 em `/minha`, 403 nas rotas de cargas e cotação | Unificar em 403 junto com a tela |

## 14. Divergências em relação ao kit e ao planejado

| Item | Kit ou plano | Implementado | Motivo |
|---|---|---|---|
| Janela de 10 s e escolha automática | Kit | Rodada de 10 s + prazo de 12 h para o comprador | D4, D5 |
| Quem escolhe | Kit: sempre o menor preço | Comprador; o menor preço é o padrão | ADR-010 |
| Driver do banco | Kit: `psycopg2` | `psycopg` 3 | ADR-020 |
| Código comum | Kit: `services/common` | Pacote `comum` | K4 |
| Tabelas | `01-init.sql` do kit | Migrações próprias, com mais colunas | ADR-003 |
| Consumidores | Kit: só Pedidos consome `frete_selecionado` | Transportadoras também; e `pedido_atualizado` | Escala e cancelamento |
| Tópicos | 15 do kit | +4 novos | ADR-012 |
| Telas | Plano inicial: UX ou nós | Nós, sobre o mockup do UX | D11 |
| Cache do relógio | Primeira versão: 2 s | Sem cache | ADR-009 |
| Reserva de caminhão | Primeira versão: `FOR UPDATE` em lista | Gravação condicional | ADR-007 |
| Conteúdo da DLT | Kit: `originalEvent`, `error`, `stackTrace`, `failedAtAttempt` | Os mesmos, mais `originalTopic` | Corrigido depois da etapa 5 (a primeira versão usava `eventoOriginal`, `erro` e `tentativas`) |
| Token | Kit: HS256, `empresaId`, `perfil` | RS256 da Autenticação; HS256 por configuração | ADR-026 |
| Persistência | Plano: tudo nos nossos schemas, ids de texto | Solicitação, cotação e transportadora no `public` do grupo de Banco, detalhes nos nossos schemas, ids UUID | ADR-032 (L25) |
| Deploy na AWS | Kit: um `Dockerfile` na raiz e um workflow por repositório | Dois workflows, um por serviço, com o build a partir da raiz | Os dois serviços usam o pacote `comum` (L17) |


## 15. Pendências com outros grupos

| Grupo | Pendência |
|---|---|
| Mercado, Negociação e Pedidos | Proposta atendida (ESP-PED-001 v2.1). Respostas à issue #1: início da cotação no `AGUARDANDO_FRETE` (ADR-027), nova rodada no frete indisponível (ADR-028), venda concluída no fechamento. Fluxo real validado por eles na AWS em 13/12/2026, até `FRETE_SELECIONADO` (seção 11.6) |
| Infraestrutura | Atendido em 30/11/2026: 4 tópicos novos oficiais, consumidores no `CONTRACTS.md`, nossas telas em `/logistica/`, Secrets e deploy pelo GitHub Actions. Desde 01/12/2026 o banco da AWS é do grupo de Banco, e o `aws-migrate-logistica.sh` deixou de ser o caminho. O Identity-Service roda na AWS desde 07/12 (L24) |
| Banco de Dados | Atendido do lado deles em 07/12/2026: a `010_logistica_transportadoras.sql` (a versão deles do nosso DDL, L25) e a `012` (peso do produto) estão no RDS, e a `015`/`016` resolvem a empresa pelo Identity. Issue #8 do BDSD fechada. Do nosso lado, os dois serviços passaram para o modelo da 010 em 09/12/2026 (ADR-032). Falta responderem à nossa issue #7: manter as duas permissões de leitura cruzada da 010 e gravar na AWS as transportadoras simuladas de demonstração (empresa e transportadora no `public`; os nossos seeds 900 a 902 fazem isso no ambiente local). Em 10/12, a 021 (RLS por serviço) entrou no RDS com uma matriz que bate com o nosso código (resposta nossa na issue #25 do BDSD), e a empresa passou a ser gravada pelo Fornecimentos (L26). Transportadoras de demonstração na AWS: o grupo de Banco prefere cadastrá-las pelo Identity, como empresas CARRIER (o que as faz nascer reais, cotando digitando); a alternativa, que sugerimos para as simuladas, é uma migração de exceção deles com as 5 fictícias (issue #25 do BDSD) |
| Fornecimento e Produtos | Atendido em 10/11/2026: listas confirmadas, origem do fornecimento em cidade e UF e `pesoUnitarioKg` no produto. Falta só avisar que já usamos RS256. Em 14/12, pediram as entregas por produto (issue #9 do nosso repositório): filtro `produto_id` e o campo na lista de entregas (ESP-LOG-001 1.16) |
| Autenticação | Tipos de carga da transportadora no `empresa_cadastrada` (ADR-029); confirmar que o refresh mantém o contexto escolhido. O administrador do módulo já está resolvido pelo `platform_role` `PLATFORM_ADMIN` (ADR-026) |
| Turma | Padrão único do erro: `codigo` (nós e Produtos) ou `code` (proposta da Autenticação) |
| Teste e Qualidade | Reteste de 07/12/2026 no commit `810f6af`, em build limpo: **aprovado com ressalvas**. 252 de 252 testes (223 unitários, 20 de integração, 9 do QA); BUG-LOG-001 e BUG-LOG-003 e os dois defeitos de 30/11 validados. Ressalvas: BUG-LOG-002 (p95 de carga acima do limite na máquina do QA, com 3,7 GiB de RAM, mas 0% de erro e 0 duplicadas) e a integração com outros grupos (IMP-EXT-001). Relatório diário de 09/12/2026 na AWS de integração, depois do ADR-032 (commits `1a56b9b` e `e5f4719`): **aprovado**, 26 de 26 verificações; as 16 rotas que respondiam 500 por causa do L25 passaram. Reteste ao vivo na AWS em 10/12/2026, depois do ADR-032: 68 de 68 verificações, nenhum 500; BUG-AWS-LOG-001 corrigido, issue #8 fechada e o grupo **aprovado** nos documentos do QA. Rodada 5, em 13/12/2026, no commit `1bcbf7d`: **aprovado** no domínio oficial da AWS, com 48 de 48 verificações sobre dados reais (transportadora real, frota, solicitação `SELECIONADA`, entrega `EM_TRANSITO` com o rastreio, isolamento entre empresas e perfis) e 249 de 249 testes unitários; o `RECUSADO` do relatório automático de 11/12 foi o endereço antigo do balanceador, que passou a responder 403 |
| UX/UI | Guia da tela de rastreamento (27/11/2026) aplicado pelo grupo em 29/11/2026. Na AWS, o portal deles chama a nossa API nas telas de Fretes (solicitações, comparação e escolha, cargas para cotar, frota, ranking, entregas e rastreamento; issue #20 e PRs #23 e #29 do repositório deles). Nada pendente |
| Professor | P1 (posição simulada), P2 (escolha pelo comprador) e P3 (tópicos novos), registradas na pauta. O trabalho seguiu a proposta do grupo nas três |

## 16. Referências

- Kit de infraestrutura: <https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra> (commit `630515c`).
- Grupo de Fornecimento e Produtos (modelo deste relatório e itens K1 a K11): <https://github.com/davicalvarenga/Sistema-MicServ-SD>.
- Grupo de UX/UI (mockups): <https://github.com/HugoParzival007/portal-b2b-UI-UX>.
- Grupo de Teste e Qualidade (modelo ERS-LLM): <https://github.com/AmandaBfa/AED---Processo-e-Artefato-SD->.
- Grupo de Mercado, Negociação e Pedidos (ESP-PED-001 e contratos): <https://github.com/brunnoalexcson/portal-b2b-mercado-negociacao-pedidos>.
- Padrões: RFC 7807 (Problem Details), RFC 7519 (JWT), Transactional Outbox, Idempotent Consumer.

## Histórico de revisões

| Versão | Data | Mudança |
|---|---|---|
| 1.0 | 10/11/2026 | Primeira versão, ao fim da etapa 5 (testes de integração e de carga) |
| 1.1 | 10/11/2026 | Integração com as definições dos outros grupos: token RS256 da Autenticação (ADR-026), DLT no formato do kit, `fornecimentoId` aceito no `pedido_criado`, pendências da seção 15 |
| 1.3 | 10/11/2026 | Token conforme o código do Identity-Service: `iss` e `aud` conferidos, admin pelo `platform_role` (ADR-026) |
| 1.2 | 10/11/2026 | Especificações ESP-LOG-001 e ESP-TRP-001 (seção 11.5) e os quatro defeitos achados ao escrevê-las; 104 testes unitários e 6 de integração |
| 1.4 | 10/11/2026 | Carga de escrita medida (seção 11.3); pedido de teste pela tela (ADR-023); ESP-LOG-001 1.2 com todas as rotas; 132 testes unitários |
| 1.5 | 14/11/2026 | Pedido de leilão: o frete só abre no fechamento (ADR-027, D26); ESP-LOG-001 1.3; 142 testes unitários e 9 de integração |
| 1.6 | 23/11/2026 | Resposta ao grupo de Pedidos: nova rodada no frete indisponível (ADR-028, D27) e fechamento confirmado (ADR-027); 132 cidades; ESP-LOG-001 1.4; 144 testes unitários e 10 de integração |
| 1.7 | 23/11/2026 | Funcionar sem os falsos (ADR-029, D28): login real nas telas, transportadora real pelo `empresa_cadastrada`; ESP-TRP-001 1.2; 158 testes unitários e 12 de integração |
| 1.8 | 23/11/2026 | Caça aos bugs: 6 defeitos corrigidos, entre eles um evento inválido que travava o consumidor e pedidos com `correlationId` longo perdidos ([explicação 13](explicacoes/13-caca-aos-bugs.md)); ESP-LOG-001 1.5, ESP-TRP-001 1.3; 169 testes unitários e 12 de integração |
| 1.9 | 23/11/2026 | Ajustes de tela pedidos pelo grupo e pelo mockup publicado do UX: atualizar a localização com limite, marcar todas as notificações como lidas (API-19), tipo da ocorrência e linha do tempo centralizada ([explicação 15](explicacoes/15-ajustes-de-tela-e-tipo-de-ocorrencia.md)); ESP-LOG-001 1.6; 171 testes unitários e 14 de integração |
| 2.0 | 23/11/2026 | Rota pelas estradas, a pedido do professor (D9, ADR-015); passo da viagem pela hora do módulo, corrigindo o relógio acelerado (D10); telefone e CNH do motorista conforme o perfil, validade da cotação só com a data e entrega desejada na tela da transportadora ([explicação 16](explicacoes/16-rota-pelas-estradas-e-relogio-acelerado.md)); ESP-LOG-001 1.7, ESP-TRP-001 1.4; 183 testes unitários e 17 de integração |
| 2.1 | 24/11/2026 | Logo do mockup do UX, ícones da linha do tempo alinhados, caminhão andando a cada segundo entre as leituras e espera de 5 s no botão "Atualizar localização" ([explicação 17](explicacoes/17-logo-linha-do-tempo-e-caminhao-continuo.md)) |
| 2.2 | 27/11/2026 | Deploy na AWS pelo GitHub Actions (seção 10): dois workflows, um por serviço, e as imagens conferidas com as variáveis da AWS; o que falta para o fluxo funcionar lá. Tela de rastreamento alinhada ao mockup do UX (UX-RAS-06 e UX-RAS-08): aviso de dados fictícios, protocolo da ocorrência e descrição de 1 a 500 caracteres (ESP-LOG-001 1.8) ([explicação 18](explicacoes/18-deploy-na-aws-e-rastreamento-do-ux.md)); 184 testes unitários |
| 2.3 | 30/11/2026 | Dois defeitos da rodada de QA corrigidos: cancelamento simultâneo à abertura do frete (ADR-030, RN-38) e peso de 0,001 kg (3 casas decimais, migrações 009 e 006) ([explicação 19](explicacoes/19-defeitos-do-qa-cancelamento-e-peso.md)); ESP-LOG-001 1.9, ESP-TRP-001 1.5; 192 testes unitários e 20 de integração |
| 2.4 | 30/11/2026 | Login na AWS: o token RS256 do Identity-Service vale qualquer que seja `JWT_ALGORITHM` (a AWS injeta `HS256`), com cada algoritmo conferido só com a sua chave (ADR-026 revisto, L18) ([explicação 20](explicacoes/20-token-do-identity-na-aws.md)); modelo do grupo de Banco de Dados registrado (L20); ESP-LOG-001 1.10, ESP-TRP-001 1.6; 197 testes unitários |
| 2.5 | 03/12/2026 | RDS zerado e banco passado ao grupo de Banco de Dados: DDL dos nossos schemas no formato do BDSD, gerado das migrações e testado (PostgreSQL 17 limpo; 20 testes de integração com os schemas recriados a partir dele); frontend unificado da AWS (L20, L21; [explicação 21](explicacoes/21-banco-zerado-e-ddl-para-o-bdsd.md)); 200 testes unitários |
| 2.6 | 03/12/2026 | Conexão com o Redpanda com TLS e usuário/senha, como a Infra preparou na AWS, e JWKS do servidor da Autenticação quando o do gateway falha (seção 10; L22, L23; [explicação 22](explicacoes/22-kafka-com-senha-e-jwks-da-autenticacao.md)) |
| 2.7 | 07/12/2026 | Rodada de QA de 04/12: versões exatas das dependências (BUG-LOG-001, ADR-031), carga na máquina do QA (BUG-LOG-002) e números de testes atualizados (BUG-LOG-003); JWKS do Identity da AWS (L24), `/health/live` pedido pelo guia de deploy da Infra, deploy no modelo novo (Trivy e rolling update), `GET /api/v1/auth/me` no Identity falso (pedido do UX) e DDL reescrito pelo grupo de Banco (L25) ([explicação 23](explicacoes/23-versoes-fixas-e-rodada-de-qa.md)); ESP-LOG-001 1.12, ESP-TRP-001 1.8; 223 testes unitários e 20 de integração |
| 2.8 | 07/12/2026 | Noite de 07/12: o grupo de Banco terminou a parte dele (010, 012, 015 e 016 no RDS; empresa pelo Identity) e o grupo de Pedidos grava o endereço de destino; a adaptação aos dados do `public` depende só do nosso código (L25). Reteste do QA: aprovado com ressalvas (seção 15). Primeiro teste com o token real do Identity: aceito, com 60 s de tolerância de relógio em `iat`/`exp` (RN-39; ESP-LOG-001 1.13, ESP-TRP-001 1.9; 225 testes unitários) |
| 2.9 | 09/12/2026 | Persistência no modelo do grupo de Banco (L25 resolvido do nosso lado, ADR-032): solicitação e cotação no `public`, ids UUID, pedido lido de `public.pedido`, valores calculados nas consultas; deploy na AWS em 09/12 ([explicação 24](explicacoes/24-modelo-do-banco-do-grupo-de-banco.md)); ESP-LOG-001 1.14, ESP-TRP-001 1.10; 243 testes unitários e 22 de integração |
| 2.10 | 10/12/2026 | Revisão dos repositórios de 10/12 (L26): RLS por serviço da 021 do BDSD conferido com o código; empresa gravada pelo Fornecimentos, com retentativa no `empresa_cadastrada` (ESP-TRP-001 1.11); aprovação do QA de 09/12 na AWS; leitura do `empresa_atualizada` (EV-06, ESP-TRP-001 1.12); 26 testes de integração |
| 2.11 | 14/12/2026 | Revisão dos repositórios de 11 a 14/12: AWS só pelo domínio oficial; rodada 5 do QA (48 de 48 no domínio oficial); fluxo do grupo de Pedidos até `FRETE_SELECIONADO` na AWS; filtro e campo `produto_id` na lista de entregas (issue #9, ESP-LOG-001 1.16); deploy falha sem máquina ligada |
| 3.0 | 15/12/2026 | Entrega final: integrantes, uso de IA (seção 1.4), como reproduzir (seção 10.1), histórico da AWS (seção 10.2), validação na AWS (seção 11.6), limitações, divergências e pendências atualizadas; 249 testes unitários e 26 de integração |
