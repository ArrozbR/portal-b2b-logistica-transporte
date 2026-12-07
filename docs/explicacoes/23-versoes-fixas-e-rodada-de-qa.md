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

## 5. O que ainda depende de outro grupo (L25)

O grupo de Banco de Dados não aplicou o nosso DDL do jeito que mandamos. Reescreveu-o (`migrations/010_logistica_transportadoras.sql` do BDSD):

- solicitação, cotação e transportadora ficam no `public`, com UUID;
- os nossos schemas ficam só com tabelas de "detalhe";
- cada serviço lê uma tabela do outro;
- as transportadoras de demonstração ficaram de fora.

O nosso código não usa essas tabelas. Por isso, na AWS, as rotas que usam o banco continuam falhando. Adaptar significa reescrever a parte de banco dos dois serviços, e isso depende de decisão do grupo. A demonstração completa continua no ambiente local.

## Perguntas que o professor pode fazer

**Por que o erro só apareceu no QA, e não aqui?**
Porque a nossa imagem tinha sido montada antes, com versões que funcionavam juntas. O QA montou do zero no dia 04/12 e recebeu versões mais novas. O código era o mesmo; as bibliotecas, não.

**Isso é problema de sistemas distribuídos?**
É de implantação, que pesa mais num sistema distribuído: várias cópias, vários ambientes (local, QA, AWS) e builds em momentos diferentes. Se cada build pode instalar versões diferentes, duas cópias do mesmo serviço podem se comportar diferente. Com as versões fixas, o mesmo código vira a mesma imagem em qualquer lugar.

**Por que não usaram uma ferramenta de lock, como Poetry ou `uv`?**
Resolveria do mesmo jeito, mas seria mais uma ferramenta para o grupo aprender e para os Dockerfiles instalarem. O `pip install -c` já vem com o Python, e o arquivo é uma lista simples, `pacote==versão`.

**E as correções de segurança das bibliotecas?**
Com versão fixa, elas não chegam sozinhas. É o preço da previsibilidade: para atualizar, muda-se o arquivo e roda-se a bateria de testes antes do commit (seção 1).

**Por que o `opentelemetry-api` aparece no `pyproject.toml`, se o nosso código não o usa?**
Porque o `fastapi` o puxa, e foi a versão 1.46 dele que quebrou o `fastapi` 0.165.1. Declarar `opentelemetry-api<1.46` impede essa combinação mesmo para quem instalar sem o arquivo de versões.
