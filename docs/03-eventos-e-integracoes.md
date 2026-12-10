# 03. Eventos e integrações

Payloads que o grupo publica e o que precisamos nos eventos dos outros grupos. Quando um contrato for aprovado, ele ganha JSON Schema e exemplo em `docs/contratos/`. O pedido ao grupo de Pedidos está pronto para envio em [`contratos/proposta-grupo-pedidos.md`](contratos/proposta-grupo-pedidos.md).

## 1. Envelope

Todos os eventos usam o envelope do kit (`services/common/events.py`):

```json
{
  "eventId": "uuid",
  "eventType": "nome_do_topico",
  "eventVersion": "1.0",
  "timestamp": "2026-11-09T21:30:00.000Z",
  "source": "logistica-service",
  "correlationId": "uuid herdado da requisição ou do evento de origem",
  "aggregateId": "chave de partição",
  "payload": {}
}
```

O guia do kit chama o campo de versão de `version`, mas o código e o `CONTRACTS.md` usam `eventVersion`. Seguimos o código.

O `correlationId` do `pedido_criado` é repassado em todos os eventos que ele origina, para dar para seguir um pedido inteiro nos logs.

O `timestamp` do envelope é a **hora real**. As datas de negócio dentro do `payload` (previsão, coleta, entrega) estão no **relógio do módulo** (D18).

## 2. Tópicos do grupo

| Tópico | Produtor | Consumidores | Chave | Situação |
|---|---|---|---|---|
| `pedido_criado` | pedidos | **logística**, fornecimentos | `pedidoId` | Kit. Precisamos de campos a mais (seção 3.1) |
| `pedido_atualizado` | pedidos | **logística**, **transportadoras** (novo consumidor), fornecimentos | `pedidoId` | Kit. Usamos só o cancelamento |
| `empresa_cadastrada` | Autenticação (Identity-Service) | **transportadoras**, outros | `tenantId` | Kit. Empresa com escopo `CARRIER` vira transportadora real (D28); falta o que ela transporta (seção 4) |
| `empresa_atualizada` | Autenticação (Identity-Service) | **transportadoras**, outros | `tenantId` | Kit (EV-06, 10/12/2026; compactado). Estado completo da empresa, com carga inicial das que já existiam; o mesmo tratamento do `empresa_cadastrada`, com `scopes` como objetos `{scope, is_active}` |
| `solicitacao_frete_criada` | **logística** | **transportadoras** | `solicitacaoFreteId` | Kit |
| `cotacao_recebida` | **transportadoras** | **logística** | `solicitacaoFreteId` | Kit |
| `frete_selecionado` | **logística** | pedidos, **transportadoras** (novo consumidor) | `pedidoId` | Kit, com consumidor e campos a mais |
| `rastreio_atualizado` | **transportadoras** | **logística** | `pedidoId` | **Novo** (D12) |
| `entrega_concluida` | **logística** | pedidos | `pedidoId` | **Novo** (D12) |
| `frete_indisponivel` | **logística** | pedidos | `pedidoId` | **Novo** (D12) |
| `relogio_ajustado` | **logística** | **transportadoras** | `"relogio"` | **Novo** (D18), interno ao grupo |
| `logistica.dlt`, `transportadoras.dlt` | nós | — | a do evento original | Kit |

## 3. Payloads

### 3.1 `pedido_criado` (consumido)

O exemplo do guia traz `pedidoId`, `negociacaoId`, `compradorId`, `fornecedorId`, `produtoId`, `quantidade`, `valorTotal` e `status`. **Pedimos ao grupo de Pedidos** que inclua também:

| Campo novo | Tipo | Exemplo | Para quê |
|---|---|---|---|
| `produtoNome` | texto | `"Soja em grão"` | Dados da carga na tela |
| `unidade` | texto | `"KG"` | Converter `quantidade` em peso |
| `pesoKg` | número | `24000` | Peso para cotar e escalar o veículo |
| `tipoTransporte` | texto | `"GRANEL"` | Filtrar transportadoras e veículos (P-27 do grupo de Produtos) |
| `origem` | objeto | `{"cidade": "Sorriso", "uf": "MT"}` | Local de coleta (vem do fornecimento) |
| `destino` | objeto | `{"cidade": "Santos", "uf": "SP"}` | Local de entrega (vem da demanda ou do cadastro do comprador) |
| `dataEntregaDesejada` | data | `"2026-11-20"` | Prazo prometido, para medir atraso (opcional) |

`valorTotal`, que já existe, vira o **valor da carga** na tela. Plano B, se Pedidos não puder: cópias locais de `produto_cadastrado`, `fornecimento_criado` e `empresa_cadastrada` (D2).

**Pedido de leilão (D26).** Segundo o professor (12/11/2026), o pedido nasce na abertura do leilão, e o comprador só é definido no fechamento. Por isso `compradorId` e `destino` podem vir nulos ou ausentes no `pedido_criado`. Nesse caso, a logística guarda o pedido e só abre a solicitação quando chega o fechamento: um `pedido_atualizado` (qualquer status, exceto `CANCELADO`) com `compradorId` e `destino`, e opcionalmente `valorTotal`, `quantidade` e `pesoKg` do lance vencedor, que valem no lugar dos do pedido. Os dois eventos podem chegar em qualquer ordem. O evento e o status do fechamento ainda dependem do grupo de Pedidos ([proposta](contratos/proposta-grupo-pedidos.md), seção 1.1 e perguntas 5 a 9).

### 3.2 `solicitacao_frete_criada` (publicado pela logística)

```json
{
  "solicitacaoFreteId": "sol-5521",
  "pedidoId": "ped-998811",
  "produtoId": "prod-1",
  "produtoNome": "Soja em grão",
  "compradorId": "emp-12",
  "fornecedorId": "emp-34",
  "tipoCarga": "GRANEL",
  "pesoKg": 24000,
  "origem": { "cidade": "Sorriso", "uf": "MT", "lat": -12.5453, "lon": -55.7114 },
  "destino": { "cidade": "Santos", "uf": "SP", "lat": -23.9608, "lon": -46.3336 },
  "distanciaKm": 2091,
  "dataColetaPrevista": "2026-11-10",
  "prazoDecisaoEm": "2026-11-10T09:30:00.000Z",
  "status": "ABERTA"
}
```

O boilerplate do kit publica só `solicitacaoFreteId`, `pedidoId` e `status`. `prazoDecisaoEm` é o fim do prazo de 12 h (D4): até lá, transportadoras podem cotar.

### 3.3 `cotacao_recebida` (publicado pelas transportadoras)

```json
{
  "cotacaoId": "cot-8890",
  "solicitacaoFreteId": "sol-5521",
  "transportadoraId": "transp-expressa",
  "preco": 9850.00,
  "prazoDias": 4,
  "dataEntregaPrevista": "2026-11-16",
  "validaAte": "2026-11-11T21:30:00.000Z",
  "origemCotacao": "SIMULADA",
  "observacoes": null
}
```

`origemCotacao`: `SIMULADA` ou `DIGITADA` (D3). Os campos novos são opcionais para o consumidor, para não quebrar a compatibilidade `BACKWARD` do kit.

### 3.4 `frete_selecionado` (publicado pela logística)

```json
{
  "pedidoId": "ped-998811",
  "solicitacaoFreteId": "sol-5521",
  "entregaId": "ent-3301",
  "tentativa": 1,
  "cotacaoId": "cot-8890",
  "transportadoraId": "transp-expressa",
  "preco": 9850.00,
  "prazoDias": 4,
  "dataEntregaPrevista": "2026-11-16",
  "criterio": "ESCOLHA_COMPRADOR",
  "status": "FRETE_SELECIONADO"
}
```

- `criterio`: `ESCOLHA_COMPRADOR` ou `AUTOMATICO_MENOR_PRECO` (D5).
- `tentativa`: começa em 1. Se a transportadora recusar a viagem por falta de motorista ou veículo (D20), a logística publica **outro** `frete_selecionado` para o mesmo pedido, com `tentativa` 2 e outra transportadora. O grupo de Pedidos precisa aceitar isso como atualização do frete, não como erro.
- `entregaId`: o simulador usa para publicar o rastreio.

### 3.5 `rastreio_atualizado` (novo, publicado pelas transportadoras)

```json
{
  "pedidoId": "ped-998811",
  "entregaId": "ent-3301",
  "transportadoraId": "transp-expressa",
  "sequencia": 14,
  "tipo": "POSICAO",
  "descricao": "Veículo em deslocamento conforme rota planejada",
  "posicao": { "lat": -20.4697, "lon": -54.6201 },
  "progresso": 0.68,
  "previsaoChegada": "2026-11-16T14:30:00.000Z",
  "ocorridoEm": "2026-11-14T10:42:00.000Z"
}
```

| `tipo` | Campos extras |
|---|---|
| `VIAGEM_ALOCADA` | `motorista` (`nome`, `telefone`, `cnhMascarada`), `veiculo` (`placa`, `tipo`), `transportadora` (`nome`, `telefone`), `coletaPrevista`, `rota` (60 pontos `[lat, lon]`) |
| `VIAGEM_RECUSADA` | `motivo` (`SEM_MOTORISTA`, `SEM_VEICULO`) |
| `COLETA_REALIZADA` | — |
| `POSICAO` | — |
| `PARADA` | `duracaoPrevistaMin` |
| `PREVISAO_ATUALIZADA` | `previsaoAnterior` |
| `OCORRENCIA` | — |
| `ENTREGA_REALIZADA` | `noPrazo`, `atrasoHoras` |

`sequencia` cresce a cada evento da mesma entrega. Com a chave `pedidoId`, os eventos de um pedido chegam em ordem; mesmo assim, a logística ignora `sequencia` menor ou igual à última aplicada, para o caminhão não voltar no mapa depois de uma reentrega.

A CNH vai **mascarada** (ex.: `"***.***.789-10"`): a logística só precisa mostrá-la, e assim o dado pessoal completo fica só com a transportadora (D19).

### 3.6 `entrega_concluida` (novo, publicado pela logística)

```json
{
  "pedidoId": "ped-998811",
  "entregaId": "ent-3301",
  "transportadoraId": "transp-expressa",
  "entregueEm": "2026-11-16T15:10:00.000Z",
  "prazoPrometido": "2026-11-16T23:59:59.000Z",
  "noPrazo": true,
  "atrasoHoras": 0
}
```

O `pedidos-service` consome e move o pedido para `ENTREGUE`.

### 3.7 `frete_indisponivel` (novo, publicado pela logística)

```json
{
  "pedidoId": "ped-998811",
  "solicitacaoFreteId": "sol-5521",
  "motivo": "SEM_COTACAO",
  "detalhe": "Nenhuma transportadora cotou em 12 h",
  "ocorridoEm": "2026-11-10T09:30:00.000Z"
}
```

`motivo`: `SEM_COTACAO` (12 h sem nenhuma cotação) ou `SEM_TRANSPORTADORA_DISPONIVEL` (todas as cotações recusaram a viagem). O `pedidos-service` consome e **não** cancela o pedido, porque a venda já foi concluída (ESP-PED-001, RN-22). Na mesma transação, a logística abre uma nova rodada de cotação para o mesmo pedido: outra `solicitacao_frete_criada`, com `rodada` + 1 e a `tentativa` recomeçando em 1 (D27).

**Por que tópicos novos:** o pedido só muda de status hoje por `PATCH` HTTP no `pedidos-service`, o que vai contra a regra do guia de não avançar o fluxo por chamada síncrona. E `pedido_atualizado` pertence ao `pedidos-service`, então não podemos publicar nele.

### 3.8 `relogio_ajustado` (novo, interno ao grupo)

```json
{
  "versao": 7,
  "baseReal": "2026-11-09T21:30:00.000Z",
  "baseVirtual": "2026-11-12T08:00:00.000Z",
  "fator": 360,
  "ajustadoPor": "usr-admin-1"
}
```

Só os nossos dois serviços usam. O `transportadoras-service` grava o ajuste na sua tabela `relogio`, que as duas cópias dele leem (arquitetura, seção 7). Chave fixa `"relogio"`, para os ajustes ficarem em ordem; mesmo assim, um ajuste com `versao` antiga é ignorado.

## 4. O que precisamos de cada grupo

| Grupo | Pedido | Prioridade |
|---|---|---|
| **Mercado, Negociação e Pedidos** | Tudo o que está em [`contratos/proposta-grupo-pedidos.md`](contratos/proposta-grupo-pedidos.md): campos no `pedido_criado`, consumo de `frete_selecionado` (inclusive a troca de transportadora), `entrega_concluida` e `frete_indisponivel`, e, desde 14/11/2026, o evento do fechamento do leilão com `compradorId` e `destino` (D26) | Alta |
| **Fornecimento e Produtos** | ✅ Respondido e incorporado por eles em 10/11/2026 (contrato de eventos 1.1 e 1.2): P-06 e P-27 resolvidas, `origem` do `fornecimento_criado` em `{cidade, uf}` e `pesoUnitarioKg` opcional no produto. Eles também pediram ao grupo de Pedidos que o `pedido_criado` leve `tipoTransporte`, `origem` e `pesoKg` (KG; TON × 1000; demais unidades × `pesoUnitarioKg`). Falta avisá-los de que já usamos RS256 (o documento deles ainda diz HS256) | Baixa |
| **Autenticação** | `empresa_cadastrada` passou a camelCase em 10/11/2026 (`tenantId`, `groupId`, `cnpj`, `legalName`, `branchType`, `geoLat`, `geoLng`, `scopes`): o tipo da empresa vem em `scopes` (`CARRIER`) e a localização em `geoLat`/`geoLng`, mas sem cidade e UF (issue #2 de Fornecimento e Produtos) | Média |
| | ✅ Administrador do módulo: o Identity-Service tem `platform_role` `PLATFORM_ADMIN` no token (código e seed, 10/11/2026); passamos a usar esse claim, e `TENANT_ADMIN` continua administrando só a empresa | — |
| **Turma (formato de erro)** | A Autenticação propôs `code` (ex.: `ERR-AUTH-001`) e `correlationId`, sem `instance` e `timestamp`; nós e Produtos usamos `codigo`, `correlationId`, `instance` e `timestamp`. Produtos mantém `codigo` até haver consenso. Se mudar, mudam o `comum/erros.py`, os testes e as duas ESPs | Média |
| **Compra e Demanda** | ✅ O `demanda_criada` (repositório `LuccaStuart/portal-b2b-compra-demanda`, commit `f7cdf10`, 12/11/2026) já traz `destino` `{cidade, uf}`. Falta o grupo de Pedidos levá-lo até o pedido (no `pedido_criado` ou no fechamento do leilão) | Baixa |
| **Infraestrutura** | Criar `rastreio_atualizado`, `entrega_concluida`, `frete_indisponivel` e `relogio_ajustado` no `init_topics.sh` e no `CONTRACTS.md` (pedido na [issue #5 do kit](https://github.com/Printf-PedroCardoso/portal-b2b-kit-infra/issues/5), com o build e as variáveis dos dois serviços) | Alta |
| | Registrar `transportadoras-service` como consumidor de `frete_selecionado` e de `pedido_atualizado` | Média |
| | Correções do kit listadas na [análise](04-analise-do-kit.md) | Alta |
| **Banco de Dados** | Aplicar a proposta de DDL dos schemas `logistica` e `transportadoras` ([arquitetura](02-arquitetura-proposta.md), seção 9) e a correção dos GRANTs (K1) | Alta |
| **UX/UI** | Nenhuma pendência: o design está entregue e as telas são nossas (D11). Avisar que vamos implementá-las | Baixa |
| **Teste e Qualidade** | Enviar as especificações [ESP-LOG-001](especificacoes/ESP-LOG-001_Logistica.md) e [ESP-TRP-001](especificacoes/ESP-TRP-001_Transportadoras.md) (versão 1.0, escritas no modelo ERS-LLM) para o gate G1. Avisar que o comprador escolhe o frete e que a regra do kit vale no modo automático (D5) | Alta |
