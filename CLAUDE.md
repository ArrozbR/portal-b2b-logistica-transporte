# CLAUDE.md

Orientações para o Claude Code neste repositório.

## Projeto

Grupo 5 (Logística e Transporte) do **Portal B2B Distribuído**, trabalho da disciplina de Sistemas Distribuídos (2026). O portal é dividido entre 9 grupos, e os microsserviços conversam por eventos num cluster Redpanda (API do Kafka).

| Serviço | Porta | Schema | Usuário do banco |
|---|:---:|---|---|
| `logistica-service` | 8108 | `logistica` | `svc_logistica` |
| `transportadoras-service` | 8109 | `transportadoras` | `svc_transportadoras` |

Além do que o kit define (cotação e seleção de frete), o professor pediu **rastreio visual da entrega** e **comparação entre transportadoras**.

**Situação:** etapas 1 a 5 concluídas (fluxo do frete, escolha pelo comprador, relógio, notificações, cancelamento, motoristas e veículos, viagem simulada, comparação, cotação digitada, ranking, documentos, ocorrências, todas as telas do mockup, testes de integração dos 3 cenários distribuídos, teste de carga e relatório técnico) e especificações ERS-LLM dos dois serviços escritas (aguardam o gate G1 do QA). Slides da apresentação prontos (13 slides, com notas do apresentador). Desde 09/12/2026 os dois serviços usam o banco do grupo de Banco de Dados (BDSD, migração 010; L25, ADR-032, explicação 24): solicitação e cotação no `public`, ids UUID, pedido lido de `public.pedido`. Falta o ensaio, e as pendências com outros grupos (relatório, seção 15). As decisões estão em `docs/06-pauta-de-decisoes.md` (D1 a D28, perguntas P1 a P5). Confira a coluna "Situação" antes de implementar: as marcadas "depende de" ainda podem mudar por causa de outro grupo ou do professor. A ordem de trabalho está em `docs/05-plano-de-trabalho.md` (etapas 0 a 5).

O código é gerado por IA, com conhecimento do professor. Cada parte entregue precisa vir com um arquivo em `docs/explicacoes/` (D24): o que a parte faz, em linguagem simples; por que foi feita assim; e as perguntas que o professor pode fazer, com as respostas. O grupo não tem experiência com as ferramentas, então explique sem jargão.

Regras de negócio que fogem do kit: o comprador escolhe o frete em até 12 h (a regra do menor preço vale no modo automático e quando o prazo vence); toda regra de tempo usa o relógio do módulo, nunca a hora do computador (D18); o frete só abre quando o pedido tem comprador e destino: o pedido nasce sem eles e espera o `pedido_atualizado` `AGUARDANDO_FRETE` (D26); frete indisponível não cancela o pedido: abre uma nova rodada (`rodada` + 1, `tentativa` de novo em 1) para o mesmo pedido (D27).

## Git

- **Não faça commit, push, merge, rebase nem crie branches ou repositórios remotos.** O usuário faz todos os commits.
- Ao terminar uma alteração, entregue só os comandos prontos (`git add <arquivos>` e `git commit -m "..."`), sem seções extras de "mensagem" e "arquivos". Mensagem em português, no formato `tipo: descrição` (`docs`, `feat`, `fix`, `refactor`, `test`, `chore`). Se fizer sentido, separe em mais de um commit, na ordem certa.
- Não inclua `Co-Authored-By`, `Claude-Session` nem qualquer menção ao Claude na mensagem.
- Pode usar `git status`, `git diff` e `git log` para consultar.

## Documentação

| Arquivo | Conteúdo |
|---|---|
| `docs/01-contexto-e-escopo.md` | O que o kit define, o que o professor pediu, escopo e glossário |
| `docs/02-arquitetura-proposta.md` | Responsabilidades, fluxo, estados, escolha, rastreio, relógio, notificações, modelo de dados, API, pontos de sistemas distribuídos |
| `docs/03-eventos-e-integracoes.md` | Payloads, tópicos novos e pedidos a outros grupos |
| `docs/04-analise-do-kit.md` | Problemas do kit e divergências com outros grupos (K1 a K11 do grupo de Produtos; L1 a L26 nossos) |
| `docs/05-plano-de-trabalho.md` | Etapas 0 a 5, testes e roteiro da demonstração |
| `docs/06-pauta-de-decisoes.md` | Decisões D1 a D25 e perguntas ao professor |
| `docs/07-relatorio-tecnico.md` | Relatório técnico: arquitetura, testes e resultados, limitações, ADR-001 a ADR-032 |
| `docs/contratos/` | Propostas de contrato com outros grupos e, quando aprovados, JSON Schemas |
| `docs/especificacoes/` | ESP-LOG-001 e ESP-TRP-001: especificação de cada serviço no modelo ERS-LLM do grupo de QA (rotas, erros na ordem de verificação, eventos, regras e critérios de aceitação) |
| `docs/explicacoes/` | Explicação de cada parte implementada, para o grupo estudar (uma por etapa) |

Convenções:

- Tudo em português do Brasil, frases curtas, tabelas quando houver comparação.
- O que ainda não foi decidido aparece como **proposta**. Ao mudar uma decisão, atualize a pauta e os documentos que apontam para ela (`D#`).
- Mantenha os identificadores estáveis (`D#`, `P#`, `K#`, `L#`). Não renumere; acrescente no fim.
- Quando uma decisão for aceita ou mudar, atualize o ADR correspondente no relatório técnico (`docs/07-relatorio-tecnico.md`, seção 12). ADRs novos entram no fim (ADR-026 em diante).
- Contratos de eventos aprovados ganham JSON Schema e exemplo em `docs/contratos/`.
- Especificações dos serviços seguem o modelo ERS-LLM do grupo de QA (ESP-LOG-001 e ESP-TRP-001, em `docs/especificacoes/`). Elas descrevem o comportamento real do código: ao mudar uma rota, um campo, um código de erro, a ordem das verificações, um evento ou uma regra, atualize a ESP do serviço (e registre a versão no §15 dela). Mantenha os IDs `RF`, `RN`, `CA`, `API` e `Q` estáveis.

## Fontes e precedência

1. Orientação do professor.
2. Código e scripts do kit de infraestrutura (<https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra>, commit `630515c`): `database/01-init.sql`, `scripts/init_topics.sh`, `services/`.
3. `CONTRACTS.md` do kit.
4. `ORIENTACOES-ARQUITETURA-GRUPOS.md` do kit.

Quando duas fontes divergirem, siga a de maior precedência e registre a divergência em `docs/04-analise-do-kit.md`.

Repositórios dos outros grupos usados como referência (só leitura):

- Fornecimento e Produtos: <https://github.com/davicalvarenga/Sistema-MicServ-SD>
- UX/UI (mockups das telas de fretes e rastreamento): <https://github.com/HugoParzival007/portal-b2b-UI-UX>
- Teste e Qualidade (modelo ERS-LLM): <https://github.com/AmandaBfa/AED---Processo-e-Artefato-SD->
- Mercado, Negociação e Pedidos (ESP-PED-001 e contratos dos eventos que eles consomem de nós): <https://github.com/brunnoalexcson/portal-b2b-mercado-negociacao-pedidos>
- Autenticação (Identity-Service, em C#; token, JWKS, switch-context, `empresa_cadastrada`): <https://github.com/Matheus-Allvz/Identity-Service>

## Regras de arquitetura do kit (valem para todo código)

- Rotas de negócio em `/api/v1/logistica/...` e `/api/v1/transportadoras/...`.
- `/health`, `/health/ready` (testando banco e Redpanda), `/metrics` e `/docs` em cada serviço.
- Erros em RFC 7807 (`application/problem+json`, com `type`, `title`, `status`, `detail`, `correlationId`, `timestamp`).
- `X-Correlation-Id` lido da requisição (ou gerado) e repassado em logs e eventos.
- Logs em JSON no stdout. Nada de `print()`.
- Listagens paginadas com `?page=&size=`; `size > 100` retorna 422.
- Pool de no máximo 5 conexões por instância.
- **Nunca** ler ou escrever no schema de outro serviço. Dados de outros domínios chegam por evento.
- **Nunca** avançar o fluxo de negócio chamando outro serviço por HTTP.
- Eventos com o envelope do kit (`eventId`, `eventType`, `eventVersion`, `timestamp`, `source`, `correlationId`, `aggregateId`, `payload`) e `aggregateId` como chave de partição.
- Consumo idempotente com `processed_events` gravado na mesma transação da alteração; 3 tentativas (1 s, 2 s, 4 s) e depois `logistica.dlt` ou `transportadoras.dlt`.
- Cada serviço roda em duas instâncias (`app1` e `app2`). Nada de estado só em memória; tarefas com hora marcada não podem rodar duas vezes.
- Tópicos novos (`rastreio_atualizado`, `entrega_concluida`, `frete_indisponivel`, `relogio_ajustado`) são proposta até a Infraestrutura aprovar.

## Stack (D16)

Python 3.12 nos contêineres, FastAPI, `aiokafka`, `psycopg` 3 (assíncrono, com `psycopg_pool`), `jsonschema`, `prometheus-client`, `pytest`; k6 para carga. Telas em HTML, JavaScript e Leaflet sobre OpenStreetMap, seguindo o mockup do UX (D11).

## Organização do código

- `comum/comum/`: pacote compartilhado (instalado nas duas imagens). Use o que já existe antes de escrever de novo:
  - `outbox.gravar_evento(conn, ...)` para publicar qualquer evento, sempre dentro da transação da alteração;
  - `consumidor.ConsumidorIdempotente` para consumir; tratadores recebem `(conn, envelope)` e levantam `EventoInvalido` para mandar direto à DLT (payload no formato do kit: `originalEvent`, `error`, `stackTrace`, `failedAtAttempt`);
  - `erros.Problema(status, codigo, titulo, detalhe)` para erros de negócio (vira RFC 7807);
  - `auth.exigir_perfis(...)`, `web.paginacao`, `web.resposta_paginada`. O token é o RS256 do grupo de Autenticação, validado pelo JWKS (`AUTH_JWKS_URL`: um ou mais endereços separados por vírgula, tentados em ordem; sem ela, o `JWT_JWKS_URL` (ou `JWKS_URL`) que a AWS injeta, o Identity de lá (L24), e depois o gateway e `https://identity.matheus-alves.dev`, L23), com `iss`/`aud` conferidos (`JWT_ISSUER`, `JWT_AUDIENCE`) e 60 s de tolerância de relógio em `iat`/`exp` (`JWT_TOLERANCIA_SEGUNDOS`) e `active_scope` traduzido para os perfis do módulo; admin é o `platform_role` `PLATFORM_ADMIN` (ou a permissão `logistica:admin`); token sem empresa ou escopo → 403 `CONTEXTO_NAO_SELECIONADO` (D25). Referência do token: o repositório do Identity-Service (`TokenIssuer.cs`). O RS256 vale qualquer que seja `JWT_ALGORITHM` (a AWS injeta `HS256`); `JWT_ALGORITHM=HS256` aceita também o formato do kit; cada algoritmo só é conferido com a sua chave;
  - `geo.rota_da_viagem(origem, destino)` para a rota da viagem: caminho pelas estradas de `comum/dados/estradas.json` (D9), que é gerado uma vez com `python -m comum.ferramentas.gerar_estradas` (com internet; baixa pelo `curl`);
  - `relogio.Relogio.agora(conn)` para qualquer hora de negócio (nunca `datetime.now()` em regra de negócio). Exceção: tempos técnicos de espera da rede, como a rodada de 10 s, usam hora real. Não coloque cache no relógio: com fator alto, as cópias divergem;
  - `logs.correlacao(id)` em rotinas de segundo plano, para os logs levarem o `correlationId`;
  - notificações com `logistica/notificacoes.notificar(conn, ...)`, na mesma transação da mudança;
  - `eventos.validar_payload(nome, payload)` com os JSON Schemas de `comum/comum/contratos/`;
  - `ids.eh_uuid(valor)` antes de consultar por um id que vem de fora (rota: não UUID → 404 do recurso; evento: `ids.exigir_uuid`, que manda à DLT). Todo id do banco é UUID;
  - `demonstracao.py`: os UUIDs fixos dos dados de demonstração (`c0…` comprador, `f0…` fornecedor, `a0…` portal, `e0…` transportadora = empresa, `d1…` motorista, `d2…` veículo, `b0…` produto). Os seeds SQL usam os mesmos, e um teste confere;
  - `consultas_bdsd.py`: os pedaços de SQL calculados igual nos dois serviços (limite do prazo, `no_prazo`, atraso, coleta prevista);
  - `ferramentas/pedido_no_public.py`: os comandos que gravam um pedido no `public` como o grupo de Pedidos (produto, negociação, endereço, pedido), usados pelo `pedidos-falso`, pelo `publicar_pedido_falso` e pelos testes.
- `services/<servico>/<pacote>/`: `servico.py` (regras, recebe `conn`), `api.py` (rotas), `main.py` (montagem e rotinas), `consultas.py` (subconsultas que juntam o `public` e o nosso schema e devolvem os nomes de campo antigos: use `{SOLICITACOES}`, `{COTACOES}`, `{ENTREGAS}`, `{TRANSPORTADORAS}` etc. em vez das tabelas, e trave a linha da tabela de verdade com um `SELECT ... FOR UPDATE` separado). O que dá para calcular (rodada, posição, progresso, pontualidade, `no_prazo`) não tem coluna. Regras puras ficam em módulos sem banco nem Kafka (`regras.py`, `cotacao.py`, `simulacao.py`) e têm teste unitário.
- Reserva de recurso disputado entre as cópias (caminhão, motorista, escolha do frete): gravação condicional (`UPDATE ... WHERE <ainda livre>` e conferir `rowcount`), não `FOR UPDATE` em listas inteiras.
- Eventos do mesmo pedido em tópicos diferentes (`pedido_criado`, `pedido_atualizado`, `rastreio_atualizado`) podem ser tratados ao mesmo tempo pelas duas cópias: o tratador chama `servico.travar_pedido(conn, pedido_id)` antes de ler ou gravar qualquer linha do pedido (RN-38, ADR-030). Quem já travou uma linha antes de saber o pedido usa `tentar_travar_pedido` e desiste se não conseguir, para não haver espera cruzada.
- `frontend/`: telas estáticas (HTML, CSS, JS puro e Leaflet), servidas pelo contêiner `portal` (`infra/portal/`), que também faz o papel do gateway (depois de mudar o `frontend/`, rode `docker compose up -d --build portal`). `assets/portal.js` tem a sessão, a chamada à API (com erros RFC 7807), o relógio e o sino; para atualizar uma tela de tempos em tempos, use `Portal.repetir(funcao)` (5 s, ou 2 s com o relógio acelerado), e não `setInterval`; o que depende só da hora (o caminhão no mapa) anda no evento `portal:segundo`, sem consultar a API; cada página tem o seu `.js`. Não use `alert()` nem `confirm()`: use `Portal.avisoRapido` e `Portal.modal`. Arquivos com autenticação (PDF) são baixados com `Portal.baixar`. Cada página declara os perfis que a usam em `Portal.iniciar({ perfis })`. Teste a sintaxe com `node --check`.
- Transportadora `simulada = TRUE` cota sozinha; `simulada = FALSE` (Rodovia Sul, no seed) só cota digitando (`cotar_manualmente`).
- `pedidos-falso` (`comum/comum/ferramentas/pedidos_falso.py`, porta 8102, `/api/v1/pedidos-falso/` no portal): papel do grupo de Pedidos (D23). Rotas só do admin para criar, fechar (leilão, D26) e cancelar pedidos de teste (gravam o pedido no `public`, com o usuário `svc_pedidos`, e depois publicam `pedido_criado` e `pedido_atualizado` no Kafka; o pedido de leilão só vai para o `public` no fechamento; o botão "Novo pedido de teste" da tela de solicitações usa a de criar). Não é rota do nosso serviço nem entra nas ESPs.
- Login (D28): as telas usam o fluxo do Identity-Service (`/api/v1/auth/login`, `switch-context`, `refresh`, `logout`, `me`), com o `usuarios-falso` imitando essas rotas (senha `demo`); o portal manda `/api/v1/auth/*` para `AUTH_URL`. O `transportadoras-service` cria transportadora real (`simulada` false) a partir do `empresa_cadastrada` e do `empresa_atualizada` (EV-06, tópico compactado com carga inicial; `scopes` como objetos `{scope, is_active}`) com escopo `CARRIER`. A empresa em `public.empresa` é gravada pelo fornecimentos-service, que consome o mesmo evento (BDSD #27): se ainda não estiver lá, o evento é tentado de novo antes da DLT (L26). Os falsos são opcionais: o portal sobe sem eles.
- `testes_integracao/`: rodam contra o ambiente no ar. Use `apoio.py` (`consultar`, `publicar_pedido`, `publicar`, `mensagens_do_topico`, `esperar`, `docker_compose`, `metrica`) e as fixtures `api`, `entrar` e `relogio` do `conftest.py`. Confira o resultado no banco, na outbox e no tópico, não só na resposta da API. Pedidos de teste têm id UUID com o prefixo `7e57e57e-` (`apoio.novo_pedido_id()`) e são gravados no `public` antes do evento (`publicar_pedido` faz isso quando há comprador e destino; o leilão usa `gravar_no_public` no fechamento; o cancelamento, `cancelar_no_public`). Antes e depois de cada teste, os que ficaram em aberto são cancelados (senão o relógio acelerado os escolhe e ocupa a frota do teste seguinte). O relógio nunca volta: depois de muitas rodadas, a hora do módulo passa da validade das CNHs do seed e a suíte para no começo pedindo `docker compose down -v`. O teste de carga de escrita usa o prefixo `c4a6e000-` e cancela cada pedido no fim.
- `services/<servico>/migracoes/NNN_*.sql`: DDL executado como `portal_ddl`; terminar com os GRANTs para o `svc_*`. Migrações só rodam com o volume do Postgres vazio (`docker compose down -v`). Na AWS, o banco é do grupo de Banco de Dados (BDSD, desde 01/12/2026): o `001_estrutura.sql` de cada serviço é a cópia da migração 010 deles (`docs/contratos/bdsd/010_logistica_transportadoras.sql`), e o `comum/tests/test_modelo_bdsd.py` confere que batem. As tabelas do `public` que usamos ficam em `infra/postgres/public/` (aplicadas por `05-modelo-public.sh`). Não mude a estrutura sem combinar com o grupo de Banco: a mudança tem de entrar no `migrations/` deles. No RDS, a migração 021 deles liga o RLS por serviço no `public` (L26): cada `svc_*` só faz o que a matriz dela permite. A logística muda só o `status` de `solicitacao_frete` e `cotacao_frete` e grava `endereco` `COLETA` ou `ENTREGA` não principal, com coordenadas; o transportadoras-service grava `cotacao_frete` `EMITIDA` e `transportadora` com `id` = `empresa_id`; de `public.empresa`, os dois só leem `id`, `nome_fantasia`, `razao_social` e `telefone`. `SELECT ... FOR UPDATE` só em tabela com `UPDATE` liberado. Desde o kit `58e29f7` (10/12), o script de permissões da Infra não dá mais o GRANT geral nas tabelas com RLS, e a migração 024 do BDSD refaz o limite por coluna de `public.empresa`: na AWS, o que a matriz não libera falha. Leitura ou gravação nova no `public` precisa entrar antes na matriz deles (issue #25 do BDSD). O ambiente local não tem o RLS.
- `.github/workflows/deploy-logistica.yml` e `deploy-transportadoras.yml`: deploy na AWS de integração da Infra (`docs/GUIA-DEPLOY-GRUPOS.md` do kit) a cada push na `main` que mude o serviço ou o `comum/`, no modelo novo do kit: testes unitários, Trivy (0 CRITICAL; por isso os Dockerfiles rodam `apt-get upgrade`), push no ECR e `app1` antes da `app2`; um deploy por vez de cada serviço (`concurrency`), e a tag da imagem leva a tentativa, para o "Re-run" não repetir tag no ECR. Na AWS o contêiner só recebe `DB_*`, `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_*`, `KAFKA_SSL_CAFILE`, `JWT_JWKS_URL`, `JWKS_URL`, `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `PORT` e `SERVICE_NAME` (e outras que não usamos): qualquer configuração nova precisa de um padrão que funcione lá. Todo cliente Kafka (produtor ou consumidor) usa `kafka.conexao()`, que aplica TLS e usuário/senha quando a Infra liga o SASL_SSL (L22). O ambiente desliga das 00:00 às 10:00; o relógio do módulo acelerado nessa hora salta (relatório técnico, seção 10).
- Dependências: versões exatas em `comum/versoes-fixas.txt` (BUG-LOG-001 do QA, ADR-031), usadas pelos Dockerfiles e pela `.venv` (`pip install -c`). Dependência nova ou versão nova: mude o `pyproject.toml` e o arquivo juntos, rode os testes unitários e os de integração; `comum/tests/test_versoes_fixas.py` confere os dois.
- Os boilerplates do kit não consomem Kafka, guardam dados em memória e têm os problemas listados em `docs/04-analise-do-kit.md`. Não copie código deles sem aplicar as correções.

## Comandos

```bash
docker compose up -d --build          # ambiente completo (portal 8088, Postgres 15432, Redpanda 29092, Console 8091, serviços 8108/8118/8109/8119)
docker compose down -v                # derruba e apaga os dados (necessário após mudar migrações)
docker compose restart portal         # depois de recriar só alguns serviços (o Nginx guarda o IP antigo e responde 502)
docker compose exec logistica-1 python -m comum.ferramentas.publicar_pedido_falso [--repetir 5]
docker compose exec logistica-1 python -m comum.ferramentas.gerar_token --perfil admin
docker compose exec logistica-1 python -m comum.ferramentas.cancelar_pedido_falso --pedido-id <id>
docker compose logs -f pedidos-falso  # papel do grupo de Pedidos (D23)
.venv/Scripts/python -m pytest        # testes unitários (criar a .venv com: pip install -c comum/versoes-fixas.txt -e "comum[testes]")
.venv/Scripts/python -m pytest testes_integracao -v   # integração, com o ambiente no ar (acelera o relógio e derruba contêineres)
docker run --rm -i --network logistica-grupo5_default grafana/k6:0.54.0 run - < testes_carga/leitura.js   # carga de leitura
docker run --rm -i --network logistica-grupo5_default -e TAXA=10 grafana/k6:0.54.0 run - < testes_carga/escrita.js   # carga de escrita (relógio em 1x)
```

As senhas do `docker-compose.yml` são padrões de desenvolvimento, sobrescritas pelo `.env`. As credenciais do `.env.example` do kit são só de desenvolvimento; não copie senhas do kit para este repositório.
