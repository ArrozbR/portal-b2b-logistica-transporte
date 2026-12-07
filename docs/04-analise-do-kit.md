# 04. Análise do kit de infraestrutura

Leitura do kit ([portal-b2b-kit-infra](https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra), commit `630515c`) focada nos nossos dois serviços. Nada foi executado ainda: tudo abaixo é **análise estática** (leitura do código). Antes de levar à Infraestrutura, vale confirmar os itens principais rodando o kit.

## 1. Problemas gerais já apontados por outro grupo

O grupo de Fornecimento e Produtos analisou o kit no [Relatório Técnico](https://github.com/davicalvarenga/Sistema-MicServ-SD/blob/main/docs/relatorio-tecnico.md), seção 3.4. Os itens abaixo afetam todos os serviços, inclusive os nossos:

| # | Problema | Efeito para nós |
|---|---|---|
| K1 | `01-init.sql` dá os GRANTs antes de criar as tabelas. Eles **testaram** e o `svc_*` recebe `permission denied` | `svc_logistica` e `svc_transportadoras` não acessam as próprias tabelas |
| K2 | O `docker-compose.yml` raiz não passa `DB_USER`/`DB_PASSWORD`, e `common/db.py` usa `portal_admin` por padrão | Confirmado em `app1-logistica` e `app1-transportadoras` |
| K3 | Nenhum `requirements.txt` instala `aiokafka`, e `common/events.py` engole a falha de import | Confirmado no nosso `requirements.txt`: os eventos nunca chegam ao Redpanda |
| K4 | O contexto de build é a pasta do serviço, mas o `main.py` importa `common` da pasta de cima | O contêiner tende a falhar ao iniciar |
| K5 | Eventos processados e chaves de idempotência ficam em memória | Perde a idempotência ao reiniciar e entre `app1` e `app2` |
| K6 | Um produtor Kafka novo por evento, e a falha de publicação vira só um aviso | Lento e perde eventos sem avisar |
| K8 | `require_roles` dá erro de tipo (500) quando o token não tem `perfil` | Tratar como 403 |
| K9 | Erro RFC 7807 sem `timestamp`, e o 422 de validação do FastAPI fora do padrão | Precisamos do tratador próprio |
| K10 | `/health/ready` não testa nada e `/metrics` devolve número fixo | Implementar de verdade |
| K11 | Guia, `CONTRACTS.md`, script de tópicos e código divergem em nomes, chaves e campos | Ver L11 abaixo |

## 2. Problemas específicos de logística e transportadoras

| # | Problema | Onde | Efeito | Encaminhamento |
|---|---|---|---|---|
| L1 | **Nenhum consumidor Kafka.** A solicitação é criada por `POST /api/v1/logistica/solicitacoes`, a cotação por `POST /api/v1/logistica/cotacoes` e as transportadoras respondem por `POST /api/v1/transportadoras/responder-solicitacao` | `main.py` dos dois serviços | O fluxo por eventos do guia não existe; alguém precisa chamar as rotas na mão | Implementar os consumidores de `pedido_criado`, `cotacao_recebida` e `solicitacao_frete_criada`. As rotas HTTP de criação saem ou viram ferramenta de teste |
| L2 | `selecionar_frete` com menos de 2 cotações e **sem corpo** faz `dto.cotacao_id` com `dto = None` | `logistica-service/main.py` | 500 em vez de 422 | Corrigir no nosso código |
| L3 | A seleção exige pelo menos 2 cotações (comentário "RF-12"), mas o guia só diz "aguarda até 10 s". Não está definido o que fazer com 1 cotação ou nenhuma | Boilerplate e guia | Comportamento indefinido quando só uma transportadora atende a carga (ex.: refrigerada) | Decidir na pauta (D4) |
| L4 | A janela de 10 s não está implementada; a seleção só acontece quando alguém chama a rota | `logistica-service/main.py` | Sem seleção automática | Rotina de fechamento de janela (D14) |
| L5 | Nem `registrar_cotacao` nem `selecionar_frete` olham o status da solicitação | `logistica-service/main.py` | Aceita cotação depois da seleção, e uma segunda chamada sem `Idempotency-Key` seleciona de novo e publica outro `frete_selecionado` | Atualização condicional de status (arquitetura, seção 9) |
| L6 | Empate em preço e prazo fica decidido pela ordem de chegada das cotações | `sorted(...)` em `selecionar_frete` | Resultado não determinístico, ruim para teste | Desempate final (arquitetura, seção 5.1) |
| L7 | Só 2 transportadoras em memória, com preço e prazo fixos, que não dependem de distância, peso ou tipo de carga, e sem filtro de compatibilidade | `transportadoras-service/main.py` | Toda solicitação recebe as mesmas duas cotações. Comparação sem sentido | Motor de cotação (arquitetura, seção 5.3) |
| L8 | Tabelas sem origem, destino, tipo de carga e peso; nada para entrega e rastreio; `cotacao` sem unicidade por (`solicitacao_id`, `transportadora_id`) | `database/01-init.sql` | Não dá para cotar nem rastrear; uma reentrega duplica cotação | Proposta de DDL (arquitetura, seção 7) |
| L9 | Rotas sem autenticação nem RBAC | Os dois `main.py` | Qualquer um seleciona frete ou cota em nome de qualquer transportadora | Exigir JWT; `transportadoraId` sai do token, não do corpo |
| L10 | Listagens sem paginação | `listar_solicitacoes`, `listar_transportadoras` | Contraria a seção 4.6 do guia, e o QA vai cobrar | Paginar |
| L11 | Divergências no catálogo: o guia diz que `pedido_atualizado` vai para "Front-end, Auditoria" e o `CONTRACTS.md` diz `logistica-service`; o guia usa a chave `solicitacao_id` e o `CONTRACTS.md` `solicitacaoFreteId`; o guia chama o campo de versão de `version` e o código `eventVersion` | Guia e `CONTRACTS.md` | Risco de cada grupo seguir um arquivo diferente | Seguir `CONTRACTS.md` e o código; pedir unificação |
| L12 | Só o `pedidos-service` consome `frete_selecionado`, e ninguém publica nada depois disso. O próprio `pedidos-service` não tem consumidor: só muda status por `PATCH` | `CONTRACTS.md`, `pedidos-service/main.py` | O pedido nunca chega a `FRETE_SELECIONADO` nem a `ENTREGUE` por evento | Tópicos novos e consumidores (eventos, seção 4) |
| L13 | O front de logística do kit é um formulário genérico ("ID da Solicitação", "Status"), e o gateway o serve em `/logistica/`, enquanto o guia fala em `/app/logistica` | `frontends/apps/logistica/index.html`, `gateway/common_routes.conf` | Não atende aos mockups do UX | Combinar com UX (D11) e confirmar o caminho com a Infra |
| L14 | Janela de 10 s não combina com cotação manual: o mockup do UX tem a transportadora preenchendo valor, prazo e validade, o que leva minutos | Guia (seção 8.1) e mockup `portal_b2b_06_fretes.png` | Cotação manual nunca entraria na janela | Janela configurável (D3, D4) |
| L15 | A auditoria da seleção registra o usuário como `"system"` | `selecionar_frete` | Perde quem escolheu quando a seleção é manual | Usar o `sub` do token quando houver |
| L16 | O kit valida o token com HS256 e chave compartilhada e lê `empresaId` e `perfil` (em minúsculas). O grupo de Autenticação definiu outro token: RS256, chaves públicas no `/.well-known/jwks.json` e claims `tenant_id` e `active_scope` (`BUYER`, `SUPPLIER`, `CARRIER`, `TENANT_ADMIN`). Fonte: issue #2 do repositório de Fornecimento e Produtos (09/11/2026), que já mudou para RS256 | `services/common/auth.py` do kit | Seguindo o kit, um token real da Autenticação seria recusado com 401 | Seguir a Autenticação (D25), com o formato do kit por configuração |
| L17 | O deploy na AWS supõe um serviço por repositório, com o `Dockerfile` na raiz, e o guia pede para mudar só o `SERVICE_NAME` do modelo. Este repositório tem os dois serviços do grupo, que usam o mesmo pacote `comum/` (K4) | `docs/GUIA-DEPLOY-GRUPOS.md` e `docs/templates/deploy-microservico.yml` do kit (commit `4720748`) | Com o modelo como está, o build falha (não há `Dockerfile` na raiz) | Um workflow por serviço, com o build `-f services/<serviço>/Dockerfile` a partir da raiz; avisado na issue #5 do kit |
| L18 | O `docker-compose.aws.yml` injeta `JWT_ALGORITHM` com padrão `HS256`, e o segredo `auth-jwt` foi modelado para HS256, mas o Identity-Service assina em RS256 (L16) | `docker-compose.aws.yml` e `scripts/aws-sync-env.sh` do kit | Na AWS, o nosso serviço espera o token antigo do kit e recusa o do Identity-Service | O segredo passar a `RS256` (issue #7 do kit, aberta pela Autenticação); os padrões do nosso código já servem |
| L19 | Na AWS não há caminho para os grupos aplicarem as migrações no RDS (o guia de arquitetura cita "jobs de migração com `portal_ddl`", sem dizer quem roda), e o `01-init.sql` ainda cria as tabelas de exemplo do kit nos nossos schemas (L8) | `docs/arquitetura-aws.md` e `database/01-init.sql` do kit | Os serviços sobem, mas sem as nossas tabelas; a nossa `001` falha se as tabelas do kit existirem | Pedido na issue #5 do kit (27/11/2026): apagar as tabelas do kit nos dois schemas e aplicar as nossas migrações, com os seeds 900 e 901 para a demonstração |
| L20 | O DR-BD-002 v1.0, do grupo de Banco de Dados (repositório `zzMaverick/BDSD`, 30/11/2026), propõe um banco único no schema `public`, com `transportadora`, `solicitacao_frete` e `cotacao_frete` próprias (UUID, origem e destino por chave estrangeira, `valor_frete` em `DECIMAL(18,4)`). O próprio documento diz que não atende à divisão por domínio ("nove serviços com bancos próprios", CA-050, não atendido). Em 30/11/2026 a Infra avisou que vai aplicar esse SQL no kit, por orientação do professor | `01_estrutura.sql` do BDSD | O SQL só cria 13 tabelas no `public`: não cria usuários (`svc_*`), schemas nem permissões, e não apaga nada. **Aplicado junto** com o que existe, os nossos serviços continuam funcionando (todo o nosso SQL usa `logistica.` ou `transportadoras.` no nome). **Aplicado no lugar** do `01-init.sql`, os nossos serviços (e os dos grupos com schema próprio) param: o usuário e os schemas deixam de existir | Testado em 30/11/2026: com o `01_estrutura.sql` do BDSD aplicado no nosso banco local, por cima do nosso, os 20 testes de integração passaram (13 tabelas no `public`, 13 em `logistica`, 10 em `transportadoras`). Pedido à Infra: aplicar na ordem usuários e schemas do kit, SQL do grupo de Banco, `aws-migrate-logistica.sh`. Combinar com o grupo de Banco que o DDL oficial dos nossos schemas são as nossas migrações **Atualização de 03/12/2026:** a Infra zerou o RDS em 01/12 (`DROP/CREATE DATABASE`, PostgreSQL 17) e o recriou só com o baseline do BDSD; os schemas `logistica` e `transportadoras` deixaram de existir na AWS. O grupo de Banco passou a controlar o banco: mudanças entram por `migrations/` do BDSD, validadas num PostgreSQL limpo sem as roles `svc_*`. Os outros grupos com schema próprio pediram o seu DDL por issue no BDSD (#2 a #7). Nosso DDL no formato do BDSD: `docs/contratos/bdsd/logistica-transportadoras.sql`, gerado das nossas migrações (`gerar_ddl_bdsd`), com as permissões num bloco condicional. Testado: aplica sem erro num PostgreSQL 17 limpo sem roles (só avisos), e com os nossos schemas recriados só a partir dele, ao lado do baseline do BDSD, a estrutura é idêntica à das migrações e os 20 testes de integração passam. Adaptar os serviços às tabelas do `public` não é viável: faltam 20 das nossas 23 tabelas, e as do `public` têm chave estrangeira para `pedido`, `endereco` e `empresa`, que outros domínios teriam de preencher |
| L21 | A Infra unificou o frontend na AWS (kit `e36991a`, 01/12/2026): `/` e todas as telas vão para um contêiner só, montado a partir do repositório do grupo de UX (`projeto-final/public`). A cópia das nossas telas em `frontends/apps/logistica/` deixou de ser servida | `gateway/nginx.aws.conf` e `docs/GUIA-DEPLOY-FRONTEND.md` do kit | Na AWS, `/logistica/` não abre mais as nossas telas. Em 03/12/2026 o repositório do UX ainda não tinha `Dockerfile` nem workflow de deploy | Pedir ao grupo de UX que copie a nossa pasta `frontend/` para `projeto-final/public/logistica/` (as páginas usam caminhos relativos e chamam a API por `/api/v1/...`) e ligue o menu Fretes a `/logistica/` |
| L22 | A Infra preparou o Redpanda da AWS para TLS e usuário/senha (SASL_SSL com SCRAM-SHA-256; kit `b14d5ee` e `79faf74`, 03/12/2026): o `docker-compose.aws.yml` passa `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_*` e `KAFKA_SSL_CAFILE` a todos os serviços, e o `aws-setup-redpanda-cluster.sh` troca o protocolo para `SASL_SSL` | `docker-compose.aws.yml`, `scripts/aws-setup-redpanda-cluster.sh` e `checklist_producao.txt` do kit | O nosso código só abria conexão sem TLS nem senha: quando a Infra ligar o SASL_SSL, os dois serviços perdem o Kafka (sem eventos, `/health/ready` em 503). Em 03/12/2026 o `.env` da AWS ainda estava em `PLAINTEXT` | Resolvido do nosso lado: `comum/comum/kafka.py` lê as mesmas variáveis. Testado contra um Redpanda com TLS e SCRAM-SHA-256 (publica e lê; senha errada e certificado ausente são recusados) |
| L23 | O Identity-Service não roda na AWS: `/.well-known/jwks.json` e `/api/v1/auth/*` respondem 502 no gateway (conferido em 30/11 e 03/12/2026). Ele roda no servidor do grupo de Autenticação (`https://identity.matheus-alves.dev`), que o site do UX usa para o login. Esse servidor recusa (403) o `User-Agent` padrão do Python | Gateway da AWS; `.github/workflows/deploy-vps.yml` do Identity-Service | O nosso JWKS padrão era só o do gateway: na AWS, todo token real recebia 503 `AUTENTICACAO_INDISPONIVEL` | Resolvido do nosso lado: `AUTH_JWKS_URL` aceita vários endereços, e o padrão tenta o gateway e depois o servidor da Autenticação, com `User-Agent` próprio. O emissor e a audiência padrão do código deles (`identity-service`, `b2b-platform`) são os que conferimos. Falta testar com um token real emitido lá |
| L24 | A conta da AWS foi suspensa em 06/12/2026 e voltou em 07/12 (kit `5c1565a` e issue #10). Desde 07/12 o Identity-Service roda na AWS (`usuarios-service`, kit `9f37b77`): o JWKS responde pelo ALB com o `kid` `portal-b2b-integracao-rsa-1`, e o `docker-compose.aws.yml` injeta em todos os serviços `JWT_JWKS_URL` e `JWKS_URL` (`http://usuarios-service:8101/.well-known/jwks.json`), `JWT_ISSUER` e `JWT_AUDIENCE` | `docker-compose.aws.yml` e `docs/GUIA-DEPLOY-GRUPOS.md` do kit | O nosso serviço não lia `JWT_JWKS_URL`. O token emitido pelo Identity da AWS seria procurado no gateway e no servidor da Autenticação, que tem outra chave | Resolvido do nosso lado (07/12): sem `AUTH_JWKS_URL`, o `JWT_JWKS_URL` (ou `JWKS_URL`) é tentado primeiro, e depois o padrão da L23. Assim valem os dois tokens: o do Identity da AWS e o do servidor da Autenticação (login do site do UX). `JWT_ISSUER` e `JWT_AUDIENCE` da AWS são iguais aos nossos padrões |
| L25 | O grupo de Banco de Dados não aplicou o nosso DDL: reescreveu-o como `migrations/010_logistica_transportadoras.sql` (BDSD, 07/12/2026; issue #8). Solicitação, cotação e transportadora passam para `public.solicitacao_frete`, `public.cotacao_frete` e `public.transportadora`, com UUID e chaves estrangeiras para `public.pedido` e `public.empresa`. Os nossos schemas ficam só com tabelas de detalhe, e cada serviço lê uma tabela do outro (`svc_transportadoras` lê `logistica.solicitacao_frete_detalhe`; `svc_logistica` lê `transportadoras.cotacao_frete_detalhe`). As transportadoras simuladas, motoristas e veículos de exemplo ficaram de fora, e o gerador do DDL deixa de valer para eles | BDSD `migrations/010_logistica_transportadoras.sql` e comentário de 07/12 na issue #8 | O código dos dois serviços não bate com essas tabelas: na AWS, toda rota que usa o banco continua falhando. Adaptar é reescrever a persistência dos dois serviços. A leitura cruzada contraria a regra do kit (nenhum serviço lê o schema de outro). Sem transportadora simulada, ninguém cota | **Decisão do grupo (07/12): adaptar só quando o grupo de Banco terminar a parte dele** (ninguém grava em `public.empresa`, e as FKs da transportadora e do pedido falham, BDSD #7, #10 e #16). Até lá, a demonstração completa roda no ambiente local, onde as nossas migrações valem. **Atualização da noite de 07/12:** o grupo de Banco fechou a issue #8 (010 e 012 aplicadas no RDS) e abriu a nossa issue #7. O bloqueio da empresa caiu: a 015 e a 016 do BDSD fazem o Identity gravar `public.empresa` e os perfis, e copiaram as empresas que já existiam. O grupo de Pedidos passou a gravar o endereço de destino em `public.endereco` e o liga a `public.pedido.endereco_destino_id` (commit `9d38d52`; a origem é o endereço do fornecedor). Fica do nosso lado: reescrever a persistência dos dois serviços para as tabelas do `public` (UUID, solicitação com `origem_id` e `destino_id` obrigatórios, ligados a `public.endereco`), ler o peso em `produtos.produto_detalhe` (012) e as tabelas de detalhe do outro serviço, e dar uma empresa às transportadoras simuladas, que não existem no Identity. A decisão de demonstrar no ambiente local continua |

## 3. Conclusão

Os boilerplates servem como ponto de partida para estrutura de pastas, middleware de `X-Correlation-Id`, tratamento RFC 7807 e envelope de eventos. O resto (consumo de eventos, persistência, janela de cotação, RBAC, paginação) precisa ser escrito. A proposta é copiar o boilerplate e a pasta `common` para este repositório, aplicar as correções acima e registrar cada uma no relatório técnico, como fez o grupo de Fornecimento e Produtos.

## 4. O que já foi corrigido no nosso código

Na etapa 1, o código foi escrito do zero no pacote `comum/` e nos dois serviços, seguindo o kit nas convenções (rotas, envelope, erros, portas, schemas) e corrigindo os problemas acima:

| Item | Como ficou | Onde |
|---|---|---|
| K1 | GRANTs depois do `CREATE TABLE`, mais `ALTER DEFAULT PRIVILEGES` | `services/*/migracoes/001_estrutura.sql` |
| K2 | Cada serviço conecta com o seu `svc_*` | `docker-compose.yml`, `comum/comum/db.py` |
| K3 | `aiokafka` é dependência; falha de conexão é tentada de novo, não engolida | `comum/pyproject.toml`, `comum/comum/kafka.py` |
| K4 | Código compartilhado é um pacote instalado na imagem; build a partir da raiz | `comum/`, `services/*/Dockerfile` |
| K5 | `processed_events` no banco, na mesma transação da alteração | `comum/comum/consumidor.py` |
| K6 | Um produtor por processo; publicação pela outbox | `comum/comum/kafka.py`, `comum/comum/outbox.py` |
| K8 | Token sem perfil devolve 403 | `comum/comum/auth.py` |
| K9 | `timestamp` no corpo e 422 de validação em RFC 7807 | `comum/comum/erros.py` |
| K10 | `/health/ready` testa banco e Redpanda; `/metrics` com métricas reais | `comum/comum/web.py` |
| L1 | Consumidores Kafka de `pedido_criado`, `cotacao_recebida` e `solicitacao_frete_criada` | `services/*/.../main.py` |
| L4 | Rotina de prazos a cada segundo nas duas cópias, com `FOR UPDATE SKIP LOCKED` | `logistica/servico.py` |
| L5 | Cotação e escolha conferem o status; escolha com gravação condicional | `logistica/servico.py` |
| L6 | Desempate final por pontualidade e `transportadoraId` | `logistica/regras.py` |
| L7 | Motor de cotação por distância, peso e tipo de carga, com filtro de compatibilidade | `transportadoras/cotacao.py` |
| L8 | Tabelas com origem, destino, carga, peso e unicidade das cotações | `services/*/migracoes/` |
| L9 | JWT obrigatório e perfis por rota | `comum/comum/auth.py`, `*/api.py` |
| L10 | Listagens paginadas, `size > 100` → 422 | `comum/comum/web.py` |

Na etapa 2:

| Item | Como ficou | Onde |
|---|---|---|
| L2 | Corpo da escolha validado (`cotacaoId` ou `modo`); corpo errado → 422, nunca 500 | `logistica/api.py` |
| L3 | Mínimo de 1 cotação; sem cotação, `SEM_COTACAO` e depois `frete_indisponivel` (D4) | `logistica/servico.py` |
| L14 | Cotações aceitas até a escolha do comprador (12 h), não só nos 10 s | `logistica/servico.py` |
| L15 | Quem escolheu fica em `escolhida_por` | `migracoes/002_*.sql`, `logistica/servico.py` |

Na etapa 3:

| Item | Como ficou | Onde |
|---|---|---|
| L13 | Telas próprias no layout do mockup do UX (lista de entregas e rastreamento com mapa), em vez do formulário genérico do kit; servidas pelo contêiner `portal`, que também reparte as chamadas entre as cópias | `frontend/`, `infra/portal/` |

Depois da etapa 5:

| Item | Como ficou | Onde |
|---|---|---|
| L16 | Token RS256 da Autenticação validado pelo JWKS, com a tradução de `active_scope` para os perfis do módulo; `JWT_ALGORITHM=HS256` volta ao formato do kit (D25) | `comum/comum/auth.py` |

Com o ambiente da AWS (27/11/2026):

| Item | Como ficou | Onde |
|---|---|---|
| L17 | Dois workflows de deploy, um por serviço, com o build a partir da raiz | `.github/workflows/deploy-*.yml` |
| L13 | O caminho das telas está confirmado: o gateway da AWS manda `/logistica/` para `frontends/apps/logistica/`. Falta a Infra trocar a página genérica pela nossa pasta `frontend/` | `gateway/nginx.aws.conf` do kit |

Em 30/11/2026 a Infra aprovou os 4 tópicos novos (22 tópicos oficiais), registrou os nossos consumidores no `CONTRACTS.md`, tirou as tabelas do kit dos nossos schemas (L8, L19) e criou o script que aplica as nossas migrações no RDS (`aws-migrate-logistica.sh`, que lista os arquivos um a um: as migrações novas precisam entrar nele). Fica pendente: L12 (depende do grupo de Pedidos), L20 (o DDL dos nossos schemas precisa entrar no `migrations/` do BDSD; combinar com o grupo de Banco de Dados) e L21 (nossas telas no frontend unificado do UX). L18 foi resolvido do nosso lado: o token RS256 do Identity-Service vale qualquer que seja `JWT_ALGORITHM` (`comum/comum/auth.py`).

Em 03/12/2026, revisando o ambiente da AWS: L22 e L23 resolvidos do nosso lado (`comum/comum/kafka.py` e `comum/comum/auth.py`). Sobre a L21: às 20h40 de 03/12, `/logistica/` da AWS ainda servia a cópia das nossas telas que a Infra fez em 30/11 (igual à nossa `frontend/`, menos a correção do peso em kg de `fd648ad`).

Em 07/12/2026, revisando os repositórios: L24 resolvido do nosso lado (`comum/comum/auth.py`); L25 fica para quando o grupo de Banco terminar a parte dele (decisão do grupo). À noite, o grupo de Banco terminou a parte dele (empresa pelo Identity, 010 e 012 no RDS; issue #8 fechada), e o grupo de Pedidos passou a gravar o endereço de destino: a adaptação agora depende só do nosso código (L25). O deploy passou para o modelo novo da Infra (Trivy com 0 CRITICAL e rolling update app1 → app2); para passar no Trivy, as imagens atualizam os pacotes do Debian no build. O QA (rodada de 04/12) aprovou a lógica e achou um defeito de build (BUG-LOG-001): as dependências não tinham versão exata. Corrigido com `comum/versoes-fixas.txt` ([explicação 23](explicacoes/23-versoes-fixas-e-rodada-de-qa.md)).
