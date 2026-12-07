# 23. Versões fixas das dependências e a rodada de QA de 04/12

Em 04/12/2026, o grupo de Teste e Qualidade testou o commit `a3c25a2` e abriu a issue #6 no nosso repositório. A lógica foi aprovada: 213 testes unitários, 20 de integração e 9 testes do próprio QA passaram. Mas apareceu um defeito crítico de build, que impedia a aprovação, e dois menores.

| Defeito | Gravidade | O que era | Como ficou |
|---|---|---|---|
| BUG-LOG-001 | Crítico | Num build limpo, toda rota respondia 500 | Versões exatas em `comum/versoes-fixas.txt` |
| BUG-LOG-002 | Média | Na máquina do QA, a carga passou do tempo limite | Registrado no relatório como limitação |
| BUG-LOG-003 | Baixa | Números de testes antigos no README e no relatório, e um trecho da ESP-LOG-001 §5 | Corrigidos |

## 1. O defeito crítico (BUG-LOG-001)

### O que acontecia

Quem instala um programa em Python usa o `pip`, que baixa as bibliotecas da internet. O nosso `comum/pyproject.toml` dizia só a versão **mínima** de cada uma, por exemplo `fastapi>=0.115` ("0.115 ou mais nova"). Então cada build baixava a versão **mais nova** que existisse naquele dia.

Em 04/12, o build do QA baixou o `fastapi` 0.165.1 e, junto, o `opentelemetry-api` 1.46.0, uma biblioteca que o `fastapi` usa por dentro. A 1.46 mudou o jeito de chamar uma função (`get_logger`), e o `fastapi` 0.165.1 ainda chamava do jeito antigo. Resultado: erro em **toda** requisição, e o serviço respondia 500 até no `/health/ready`.

O nosso código não mudou. O que mudou foi o que o `pip` baixou. Por isso, aqui tudo funcionava (a nossa imagem tinha sido montada antes, com versões que combinavam), e no QA nada funcionava.

Reproduzimos aqui, num Python 3.12.7 limpo, igual ao da imagem:

| Versões | Resultado |
|---|---|
| fastapi 0.165.1 + opentelemetry-api 1.46.0 (as do QA) | `TypeError: get_logger() takes 1 positional argument...` em toda requisição |
| fastapi 0.165.0 + opentelemetry-api 1.45.2 (as da nossa imagem) | 200 |
| fastapi 0.165.2 + opentelemetry-api 1.46.1 (as mais novas em 07/12) | 200: o fastapi já corrigiu, mas outro dia poderia vir outra combinação ruim |

### A correção

O problema não era uma versão específica, e sim **não saber** qual versão vai entrar. A correção fixa todas:

| Arquivo | O que faz |
|---|---|
| `comum/versoes-fixas.txt` (novo) | A versão **exata** de cada pacote instalado (`fastapi==0.165.0`), inclusive os que as nossas bibliotecas puxam, como o `opentelemetry-api`. É o conjunto da imagem que passou nos testes |
| `services/*/Dockerfile` | Instalam com `pip install -c /opt/comum/versoes-fixas.txt /opt/comum`. O `-c` diz ao `pip`: "se for instalar este pacote, use esta versão" |
| `comum/pyproject.toml` | Cada dependência ganhou um limite superior (`fastapi>=0.115,<0.166`), e o `opentelemetry-api` 1.46 ficou de fora. É uma segunda proteção, para quem instalar sem o `-c` |
| `comum/tests/test_versoes_fixas.py` (novo) | Confere que toda dependência do `pyproject.toml` tem versão fixa dentro da faixa, que a combinação do defeito ficou de fora e que os dois Dockerfiles usam o arquivo |

A `.venv` dos testes unitários também passa a usar o arquivo:

```bash
.venv/Scripts/python -m pip install -c comum/versoes-fixas.txt -e "comum[testes]"
```

Assim, todo build instala as mesmas versões: aqui, no QA e na AWS (o deploy usa os mesmos Dockerfiles).

### Como foi testado

| Teste | Resultado |
|---|---|
| Testes unitários, com a `.venv` refeita pelo arquivo | 221 passam (213 de antes, 4 das versões fixas, 2 do JWKS da seção 3 e 2 de saúde da seção 4) |
| `docker compose up -d --build` com as imagens novas | `fastapi` 0.165.0 e `opentelemetry-api` 1.45.2 dentro da imagem; `/health/ready` 200 nas 4 cópias e `/api/v1/usuarios/demonstracao` 200 no portal |
| Testes de integração | 20 passam |

### Como atualizar uma versão

1. Mude a versão em `comum/versoes-fixas.txt` (e a faixa no `pyproject.toml`, se precisar).
2. Refaça a `.venv` com o comando acima e rode os testes unitários.
3. `docker compose up -d --build` e rode os testes de integração.
4. Só então faça o commit.

## 2. Os defeitos menores

**Carga (BUG-LOG-002).** O QA rodou o k6 num WSL2 com 3,7 GiB de memória para tudo: Redpanda, Postgres, 4 cópias, falsos, portal e o próprio k6. Deu 0% de erros e nenhuma solicitação duplicada, ou seja, as regras funcionaram sob carga. Mas o p95 ficou entre 2 e 2,5 s na leitura, e o limite é 500 ms. O tempo vai para a fila do pool de 5 conexões por cópia, que é regra do kit. Na nossa máquina já passava com pouca folga (477 ms). Registramos no relatório (seções 11.3 e 13) que o critério de desempenho depende da máquina.

**Documentação (BUG-LOG-003).**

| Onde | Antes | Agora |
|---|---|---|
| Relatório, seção 11.1 | 142 unitários e 9 de integração | 219 e 20 |
| README | "10 testes" de integração | 20 |
| Relatório, seção 11.3 | Critério de escrita de 1000 ms, e o script usa 500 ms | Diz os dois: o do kit (1000 ms) e o do script, mais rígido (500 ms) |
| ESP-LOG-001 §5 | `notificacoes.py` e `documentos.py` "fora desta versão", mas o §3.1 diz que notificações e PDFs estão no escopo | A estrutura lista os dois (e o `pedidos.py`); o `fpdf2` aponta para o §3.1 |

## 3. Junto: o JWKS do Identity que agora roda na AWS (L24)

Revisando o kit no mesmo dia, vimos duas novidades:

- A conta da AWS foi suspensa em 06/12 e voltou em 07/12.
- O Identity-Service passou a rodar na AWS. O arquivo da AWS agora injeta em todos os serviços `JWT_JWKS_URL` (e `JWKS_URL`) com o endereço do JWKS dele.

O nosso serviço não lia essa variável. Um token emitido pelo Identity da AWS seria procurado no gateway e no servidor do grupo de Autenticação, que usa **outra** chave, e seria recusado.

Agora a lista de endereços do JWKS é montada assim:

| Situação | Lista, na ordem |
|---|---|
| `AUTH_JWKS_URL` definida (nosso ambiente local) | Só ela |
| Sem `AUTH_JWKS_URL` (AWS) | `JWT_JWKS_URL`, `JWKS_URL` (se definidas), o gateway e o servidor da Autenticação. Endereço repetido conta uma vez |

Como cada endereço é tentado até um conhecer a chave (explicação 22), valem os dois tokens: o do Identity da AWS e o do servidor da Autenticação, que o site do UX usa no login.

## 4. `/health/live`

O guia de deploy da Infra (`docs/GUIA-DEPLOY-GRUPOS.md`, item 3) pede `GET /health` **e** `GET /health/live`, os dois com 200 e `{"status": "UP"}`. Os grupos de Produtos e de Compra e Demanda acrescentaram a rota no dia 06/12. A nossa só tinha `/health`. Agora `/health/live` é a mesma rota, criada em `comum/comum/web.py`, e vale nos dois serviços (teste em `comum/tests/test_saude.py`).

## 5. Deploy no modelo novo da Infra (Trivy e atualização em sequência)

A Infra atualizou o modelo de deploy (`docs/templates/deploy-microservico.yml` do kit), e o guia passou a pedir que todos o usem. Os nossos dois workflows foram refeitos a partir dele:

| Passo | O que faz |
|---|---|
| Testes unitários | Acréscimo nosso: com as versões de `comum/versoes-fixas.txt`. Teste falhando não vai para a AWS |
| Build | Igual a antes: `-f services/<serviço>/Dockerfile`, a partir da raiz |
| **Trivy** | Procura vulnerabilidades conhecidas na imagem. Se achar uma **CRITICAL** que já tenha correção, o deploy para (RNF-26 do kit) |
| Push no ECR | Só a imagem aprovada |
| **Atualização em sequência** | Atualiza a `app1`, espera ela ficar saudável e só então a `app2`. Se a `app1` falhar, a `app2` continua com a versão antiga: o serviço não sai do ar (RFI-15) |

Antes de trocar, passamos o Trivy aqui na nossa imagem. As bibliotecas Python estavam limpas, mas o Debian da imagem base (`python:3.12.7-slim`, Debian 12.8) tinha **7 vulnerabilidades CRITICAL** já corrigidas (gnutls, openssl e perl). Com o modelo novo, o deploy pararia. Os dois Dockerfiles passaram a atualizar os pacotes do sistema no build (`apt-get upgrade`), como o grupo de Pedidos fez: a imagem foi para Debian 12.15, com 0 CRITICAL.

Repare na diferença com a seção 1: as bibliotecas Python ficam **fixas** (para o comportamento não mudar), e os pacotes do sistema são **atualizados** a cada build (para receber as correções de segurança). O nosso código não usa esses pacotes diretamente.

## 6. O que ainda depende de outro grupo (L25)

O grupo de Banco de Dados não aplicou o nosso DDL do jeito que mandamos. Reescreveu-o (`migrations/010_logistica_transportadoras.sql` do BDSD):

- solicitação, cotação e transportadora ficam no `public`, com UUID;
- os nossos schemas ficam só com tabelas de "detalhe";
- cada serviço lê uma tabela do outro;
- as transportadoras de demonstração ficaram de fora.

O nosso código não usa essas tabelas. Por isso, na AWS, as rotas que usam o banco continuam falhando. Adaptar significa reescrever a parte de banco dos dois serviços. **O grupo decidiu esperar o grupo de Banco terminar a parte dele** (hoje ninguém grava em `public.empresa`, e sem isso a transportadora e o pedido nem entram, por causa das chaves estrangeiras). Até lá, a demonstração completa continua no ambiente local.

### O que mudou na noite de 07/12

| Quem | O que fez | O que significa |
|---|---|---|
| Grupo de Banco | Aplicou a 010 (nossas tabelas, na versão deles) e a 012 (peso do produto) no RDS e fechou a issue #8 | O banco da AWS está pronto do lado deles |
| Grupo de Banco e Identity | 015 e 016: o Identity grava `public.empresa` e os perfis, e as empresas que já existiam foram copiadas | Caiu o bloqueio da nossa decisão: a transportadora já consegue entrar em `public.transportadora` |
| Grupo de Pedidos | Grava o endereço de destino em `public.endereco` e o liga ao pedido (`endereco_destino_id`); a origem é o endereço do fornecedor | A solicitação já tem de onde tirar a origem e o destino que o `public` exige |
| Grupo de Banco | Abriu a issue #7 no nosso repositório: quem grava a empresa da transportadora e os endereços da solicitação | Precisa de resposta nossa |

Agora, **o que falta é só o nosso código**: reescrever a parte de banco dos dois serviços para as tabelas do `public`, ler o peso e o detalhe do outro serviço, e dar uma empresa às transportadoras simuladas (elas não existem no Identity). A demonstração continua no ambiente local.

**Reteste do QA (07/12, commit `810f6af`, build limpo): aprovado com ressalvas.** Os 252 testes passaram (223 unitários, 20 de integração e 9 do próprio QA), e os defeitos BUG-LOG-001 e BUG-LOG-003 foram validados. As ressalvas são o p95 do teste de carga na máquina do QA, que tem pouca memória (BUG-LOG-002; 0% de erro e nenhuma duplicada), e a integração com os outros grupos.

## 7. `GET /api/v1/auth/me` no Identity falso

A tela de rastreamento do UX (PR #17 do repositório deles) foi testada contra o nosso ambiente local. Eles notaram que, ao recarregar a página, a tela pedia login de novo: ela chama `GET /api/v1/auth/me` para saber quem está logado, e o nosso `usuarios-falso` não tinha essa rota. Agora tem, com a mesma resposta do Identity-Service de verdade (`MeEndpoint.cs`): os claims do token (`sub`, `tenant_id`, `active_scope`, `view_mode` e os outros), sem cache, e 401 sem token válido. Conferido pelo portal: login, troca de contexto e `/me` com o comprador. Com os 2 testes novos (`comum/tests/test_usuarios_falso.py`), são 223 testes unitários.

## 8. Primeiro teste com o token real do Identity (07/12)

O grupo de Autenticação passou usuários de demonstração do Identity-Service de verdade. Testamos o comprador contra os nossos serviços locais: login, troca de contexto para BUYER e chamada às nossas rotas com o token.

| O que conferimos | Resultado |
|---|---|
| Login e troca de contexto no Identity (`identity.matheus-alves.dev`) | Funcionaram |
| Claims do token (`iss`, `aud`, `tenant_id`, `active_scope`) | Os que o nosso código espera |
| Chave do token (`kid` `key-2026-02`) | Está no JWKS do Identity |
| Primeira chamada às nossas rotas, logo depois do login | **401**: recusado |
| A mesma chamada, alguns segundos depois | 200 |

**O defeito.** O token diz a hora em que foi emitido (`iat`). A biblioteca que confere o token recusa um token "emitido no futuro". O relógio do Docker estava uns 4 segundos atrás do relógio do Identity, então o token, usado logo depois do login, parecia vir do futuro. Com o token de mentira isso nunca acontecia, porque ele é emitido na mesma máquina que o confere. Na AWS, onde o Identity roda em outra máquina, podia acontecer igual.

**A correção.** O serviço aceita até 60 segundos de diferença de relógio, nos dois sentidos (`JWT_TOLERANCIA_SEGUNDOS`, padrão 60; RN-39). Um token expirado há menos de 60 segundos também passa, o que é o preço da tolerância. É prática comum: no .NET, a linguagem do Identity, a conferência de token tem 5 minutos de tolerância por padrão. São 3 testes unitários novos (225 no total).

**Depois da correção**, o comprador recebeu 200 já na primeira chamada. A transportadora (escopo CARRIER) também foi aceita: `/transportadoras/minha` respondeu 404 `SEM_TRANSPORTADORA`, porque a empresa dela só entra no nosso banco quando o Identity publica o `empresa_cadastrada` (D28), e a lista de entregas da logística respondeu 403, porque é só para comprador, fornecedor e admin. São as respostas que as regras mandam.

Isso é um problema clássico de sistemas distribuídos: **cada máquina tem o seu relógio, e eles nunca batem exatamente**. Por isso o nosso relógio do módulo fica no banco (D18), e por isso a conferência do token precisa de folga.

## Perguntas que o professor pode fazer

**Por que o erro só apareceu no QA, e não aqui?**
Porque a nossa imagem tinha sido montada antes, com versões que funcionavam juntas. O QA montou do zero no dia 04/12 e recebeu versões mais novas. O código era o mesmo; as bibliotecas, não.

**Isso é problema de sistemas distribuídos?**
É de implantação, que pesa mais num sistema distribuído: várias cópias, vários ambientes (local, QA, AWS) e builds em momentos diferentes. Se cada build pode instalar versões diferentes, duas cópias do mesmo serviço podem se comportar diferente. Com as versões fixas, o mesmo código vira a mesma imagem em qualquer lugar.

**Por que não usaram uma ferramenta de lock, como Poetry ou `uv`?**
Resolveria do mesmo jeito, mas seria mais uma ferramenta para o grupo aprender e para os Dockerfiles instalarem. O `pip install -c` já vem com o Python, e o arquivo é uma lista simples, `pacote==versão`.

**O que é o Trivy e por que ele pode barrar o deploy?**
É um programa que compara cada pacote da imagem com uma lista pública de vulnerabilidades. O kit exige zero vulnerabilidades CRITICAL que já tenham correção: se o Trivy achar uma, a imagem não vai para a AWS. Com a atualização em sequência, mesmo um deploy com problema não derruba o serviço, porque a `app2` só é atualizada depois de a `app1` ficar saudável.

**E as correções de segurança das bibliotecas?**
Com versão fixa, elas não chegam sozinhas. É o preço da previsibilidade: para atualizar, muda-se o arquivo e roda-se a bateria de testes antes do commit (seção 1).

**Por que o `opentelemetry-api` aparece no `pyproject.toml`, se o nosso código não o usa?**
Porque o `fastapi` o puxa, e foi a versão 1.46 dele que quebrou o `fastapi` 0.165.1. Declarar `opentelemetry-api<1.46` impede essa combinação mesmo para quem instalar sem o arquivo de versões.
