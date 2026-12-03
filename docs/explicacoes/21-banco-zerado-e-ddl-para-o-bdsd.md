# 21. Banco da AWS zerado e o nosso DDL para o grupo de Banco de Dados

Em 03/12/2026 (dia da entrega), a revisão dos repositórios mostrou duas mudanças da Infraestrutura que afetam os nossos serviços na AWS.

## 1. O que aconteceu

| Data | Mudança | Efeito para nós |
|---|---|---|
| 01/12 | A Infra **zerou o banco da AWS** (o RDS) e o recriou só com o SQL do grupo de Banco de Dados (13 tabelas no schema `public`) | Os schemas `logistica` e `transportadoras` deixaram de existir lá. Os serviços sobem, mas não têm tabelas |
| 01/12 | O controle do banco passou ao grupo de Banco: mudanças entram como arquivos numerados na pasta `migrations/` do repositório deles (BDSD) | O nosso script antigo (`aws-migrate-logistica.sh`) não é mais o caminho |
| 01/12 | O frontend da AWS virou **um contêiner só**, montado a partir do repositório do UX | A cópia das nossas telas que a Infra tinha posto em `/logistica/` não é mais servida |
| 02/12 | O grupo de Banco disse que vai seguir o "script-base elaborado pelo professor" | Os outros grupos (Identity, Produtos, Mercado, Pedidos, Negociação) pediram, por issue no BDSD, que o DDL deles entre em `migrations/` |

## 2. Por que não adaptar os nossos serviços às tabelas do `public`

| Ponto | Tabelas do grupo de Banco (`public`) | Nossos serviços |
|---|---|---|
| Tabelas | 3 para frete: `transportadora`, `solicitacao_frete`, `cotacao_frete` | 23: entrega, rastreio, motoristas, veículos, viagens, notificações, ocorrências, relógio, outbox, eventos processados... |
| Dependências | Chave estrangeira para `pedido`, `endereco` e `empresa`, que outros grupos teriam de preencher | Cada serviço guarda o que recebe por evento, sem depender do banco dos outros (regra do kit) |
| Isolamento | Um schema compartilhado; a própria spec deles marca como não atendido o "nove serviços com bancos próprios" (CA-050) | Um schema e um usuário por serviço |

Sem as nossas tabelas, não há rastreio nem comparação, que são o que o professor pediu.

## 3. O que fizemos: o nosso DDL no formato do grupo de Banco

O CI do grupo de Banco testa cada arquivo de `migrations/` num PostgreSQL **limpo, sem os usuários dos serviços**. As nossas migrações davam permissão a `svc_logistica` logo depois de criar cada tabela, e isso falharia lá.

Uma ferramenta nova (`comum/comum/ferramentas/gerar_ddl_bdsd.py`) junta as nossas migrações num arquivo só: `docs/contratos/bdsd/logistica-transportadoras.sql`.

1. Cria os schemas `logistica` e `transportadoras` (se não existirem).
2. Copia, na ordem, as 15 migrações dos dois serviços e os seeds 900 e 901 (transportadoras simuladas e frota), sem as permissões.
3. No fim, dá as permissões **só se o usuário existir**. No CI, só avisa. No banco da AWS, onde os usuários existem, dá as permissões.

As nossas migrações continuam sendo a fonte da verdade. Se uma mudar, basta rodar a ferramenta de novo, e um teste automático avisa se alguém esquecer.

## 4. Como foi testado

| Teste | Resultado |
|---|---|
| PostgreSQL 17 limpo, sem os usuários (como o CI do grupo de Banco) | Aplica sem erro, com 2 avisos; cria 13 + 10 tabelas e os seeds (5 transportadoras, 10 veículos) |
| Nosso ambiente com as tabelas do grupo de Banco no `public`, e os nossos schemas apagados e recriados só a partir do arquivo | Estrutura idêntica à das migrações; cada serviço só acessa o próprio schema |
| Os 20 testes de integração nesse banco | 20 de 20 passaram |
| Testes unitários | 200 passam (3 novos para a ferramenta) |

## 5. O que falta (depende de outros grupos)

- **Grupo de Banco:** aplicar o arquivo no `migrations/` deles (pedido por issue no BDSD, como os outros grupos).
- **Grupo de UX:** pôr a nossa pasta `frontend/` em `projeto-final/public/logistica/` e ligar o menu Fretes a `/logistica/`.

Até lá, a demonstração completa roda no ambiente local (`docker compose up -d --build`), com tudo funcionando.

## 6. Perguntas que o professor pode fazer

**Por que vocês não usam o banco do grupo de Banco de Dados?**
Usamos o mesmo servidor e o mesmo banco. As tabelas deles ficam no `public`, e as nossas em `logistica` e `transportadoras`, lado a lado; testamos as duas coisas juntas. As tabelas deles não têm o que o rastreio e a comparação precisam, e dependem de dados que outros serviços teriam de gravar.

**O que acontece se o grupo de Banco não aplicar o arquivo?**
Na AWS, os nossos serviços ficam sem tabelas: respondem, mas as rotas que usam o banco falham. No ambiente local, nada muda.

**Por que gerar o arquivo por uma ferramenta, e não escrever à mão?**
Para não ter duas versões do banco que se desencontram. As migrações são a fonte, e um teste falha se o arquivo do BDSD ficar diferente delas.
