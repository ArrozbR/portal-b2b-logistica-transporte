# Modelo do grupo de Banco de Dados (BDSD) para os nossos serviços

Desde 01/12/2026, o banco da AWS é do grupo de Banco de Dados (repositório `zzMaverick/BDSD`). Uma tabela só entra ou muda lá por uma migração deles.

| | |
|---|---|
| Arquivo | [`010_logistica_transportadoras.sql`](010_logistica_transportadoras.sql): cópia da migração 010 do BDSD (commit `449647e`, 07/12/2026), aplicada no RDS |
| O que ela faz | Solicitação, cotação e transportadora no `public` (`public.solicitacao_frete`, `public.cotacao_frete`, `public.transportadora`); nos nossos schemas, só as tabelas de detalhe e as de controle (outbox, relógio, idempotência) |
| Nossas migrações | `services/logistica-service/migracoes/001_estrutura.sql` e `services/transportadoras-service/migracoes/001_estrutura.sql` copiam as tabelas da 010, cada uma a parte do seu schema. O ambiente local fica igual ao da AWS |
| Conferência | `comum/tests/test_modelo_bdsd.py` falha se uma tabela das nossas migrações ficar diferente da cópia da 010 |
| `public` local | `infra/postgres/public/01_estrutura.sql`: as tabelas do `public` que usamos, copiadas do `01_estrutura.sql` do BDSD |

## Como mudar uma tabela

1. Combinar com o grupo de Banco (issue no repositório deles). Na AWS, só a migração deles muda o banco.
2. Quando a migração nova deles sair, copiar a mudança para a nossa `001_estrutura.sql` e atualizar a cópia aqui.
3. Rodar `docker compose down -v` e `docker compose up -d --build`, os testes unitários e os de integração.

## Histórico

Até 07/12/2026, este diretório tinha o DDL que **nós** mandávamos para o BDSD (gerado das nossas migrações). O grupo de Banco não o aplicou: reescreveu-o na 010, no modelo dele (L25). Desde 09/12/2026, o caminho é o inverso: a 010 é a fonte, e as nossas migrações a copiam.
