# DDL do grupo 5 para o `migrations/` do BDSD

Para o grupo de Banco de Dados (repositório `zzMaverick/BDSD`).

| | |
|---|---|
| Arquivo | [`logistica-transportadoras.sql`](logistica-transportadoras.sql) |
| Schemas | `logistica` (13 tabelas) e `transportadoras` (10 tabelas), mais os dados de demonstração (5 transportadoras simuladas e a frota delas) |
| Convivência com o DR-BD-002 | Não toca no `public` nem tem chave estrangeira para ele |
| Roles | Só no bloco `DO` do fim: permissões de DML para `svc_logistica` e `svc_transportadoras` se existirem; senão, `NOTICE` |
| Origem | Gerado das migrações do grupo (`services/*/migracoes/`) por `python -m comum.ferramentas.gerar_ddl_bdsd`. Não edite à mão |

## Testes (03/12/2026)

1. PostgreSQL 17 limpo, sem as roles `svc_*` (como o CI do BDSD), com `psql -v ON_ERROR_STOP=1 --single-transaction`: sem erro, 2 `NOTICE`.
2. Banco com o `01_estrutura.sql` do BDSD e as roles `svc_*`, schemas recriados só a partir deste arquivo: estrutura idêntica à das migrações e 20 testes de integração aprovados.

## Uso no BDSD

Copiar como `migrations/<próximo número>_logistica_transportadoras.sql`. Roda uma vez, sobre o banco já com o baseline.
