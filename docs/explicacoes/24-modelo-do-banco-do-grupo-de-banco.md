# 24. O banco do grupo de Banco de Dados (L25)

Em 09/12/2026, o grupo de Teste e Qualidade avisou: na AWS, toda rota que lia uma solicitação de frete ou uma cotação respondia 500. As rotas de notificações e do relógio funcionavam. O motivo era o L25: o banco da AWS mudou, e o nosso código ainda procurava as tabelas antigas.

Esta explicação conta o que mudou no banco, como os dois serviços foram adaptados e o que isso muda para quem testa.

## 1. O que aconteceu

Desde 01/12/2026, o banco da AWS pertence ao grupo de Banco de Dados (BDSD). Mudanças no banco entram pelas migrações do repositório deles. Mandamos o nosso DDL (as tabelas dos dois serviços), mas eles não o aplicaram como estava: reescreveram tudo na migração `010_logistica_transportadoras.sql`.

| Antes (o nosso DDL) | Depois (a 010 do grupo de Banco) |
|---|---|
| Tudo nos nossos schemas (`logistica`, `transportadoras`) | Solicitação, cotação e transportadora no `public`, que é de todos os grupos |
| Ids em texto (`transp-economica`, `mot-eco-1`, `PED-1001`) | Todo id é UUID (`e0000000-0000-4000-8000-000000000002`) |
| A solicitação guardava comprador, produto e valor | Esses dados ficam em `public.pedido`, do grupo de Pedidos |
| Colunas como `rodada`, `progresso`, `no_prazo` | Não existem: o que dá para calcular não é guardado |
| Cada serviço só no próprio schema | Cada serviço lê uma tabela de detalhe do outro |

Em 07/12, o grupo decidiu esperar o grupo de Banco terminar a parte dele antes de adaptar (eles ainda não gravavam as empresas). Eles terminaram na mesma noite. A adaptação foi feita em 09/12.

## 2. Onde cada dado ficou

| Dado | Tabela | Quem grava |
|---|---|---|
| Pedido (comprador, fornecedor, produto, valor) | `public.pedido` | Grupo de Pedidos, **antes** de publicar o `pedido_criado` |
| Produto e o tipo de transporte | `public.produto` | Grupo de Produtos |
| Empresa (nome, telefone) | `public.empresa` | Fornecimentos, ao consumir o `empresa_cadastrada` do Identity-Service (desde 10/12; antes, o próprio Identity) |
| Endereços de origem e destino | `public.endereco` | Pedidos (destino) e a logística (quando falta um com coordenadas) |
| Solicitação: status, abertura, prazo | `public.solicitacao_frete` | Logística |
| Solicitação: peso, distância, escolha | `logistica.solicitacao_frete_detalhe` | Logística |
| Cotação: preço, prazo, status | `public.cotacao_frete` | Transportadoras (status `EMITIDA`); a logística muda o status |
| Cotação: data prevista, validade | `transportadoras.cotacao_frete_detalhe` | Transportadoras |
| Transportadora | `public.transportadora` + `transportadoras.transportadora_detalhe` | Seed ou `empresa_cadastrada` |
| Entrega, rastreio, ocorrência, notificação | `logistica.*` | Logística |
| Motorista, veículo, viagem | `transportadoras.*` | Transportadoras |

## 3. Como o código foi adaptado

### As consultas que montam o que as tabelas antigas tinham

Cada serviço ganhou um arquivo `consultas.py`. Nele, cada constante é uma consulta SQL que junta as tabelas novas e devolve **os mesmos nomes de campo** de antes. Por exemplo, `SOLICITACOES` junta a solicitação do `public`, o detalhe da logística, o pedido, o produto e os dois endereços. O resultado tem `comprador_id`, `tipo_carga`, `origem_cidade` e `rodada`, como a tabela antiga tinha.

As rotas usam assim:

```sql
SELECT ... FROM {SOLICITACOES} s WHERE s.id = %s
```

Por isso a API, as telas e as regras não mudaram: só mudou de onde os dados vêm. O Postgres "desmonta" a consulta e usa os índices das tabelas de verdade, então não fica mais lento.

### O que é calculado

| Campo | Como é calculado |
|---|---|
| `rodada` | A posição da solicitação entre as do mesmo pedido, pela hora de abertura |
| `data_coleta_prevista` | O próximo dia útil depois da abertura |
| Posição e `progresso` da entrega | O último rastreio que trouxe posição ou progresso (1 quando a entrega termina) |
| `com_ocorrencia` | Existe uma ocorrência ou um rastreio `OCORRENCIA` |
| `no_prazo` e atraso | A hora da entrega comparada com o fim do dia prometido no horário de Brasília |
| Pontualidade da transportadora | Contada das entregas concluídas |
| Nome e telefone da transportadora | `public.empresa` |

O cálculo do prazo é o mesmo nos dois serviços e fica num lugar só: `comum/comum/consultas_bdsd.py`.

### Ids em UUID

Um id que não é UUID nunca existe no banco. Se o código mandasse `"abc"` para o Postgres comparar com uma coluna UUID, o Postgres daria erro, e a rota responderia 500. Por isso, antes de consultar, o código confere o formato (`comum/comum/ids.py`):

| Onde | Id que não é UUID |
|---|---|
| Rota (`/solicitacoes/abc`) | 404, como um id que não existe |
| Evento (`pedidoId: "PED-1"`) | Vai direto para a DLT: tentar de novo não adianta |

Os dados de demonstração ganharam UUIDs fáceis de reconhecer pelo começo (`comum/comum/demonstracao.py`): `c0…` comprador, `f0…` fornecedor, `e0…` transportadora, `d1…` motorista, `d2…` veículo.

### O pedido vem do `public`

Antes, a logística copiava do evento o comprador, o produto e o valor. Agora o grupo de Pedidos grava o pedido em `public.pedido` antes de publicar, e a logística lê de lá. Do evento valem a origem, o destino, o peso e a data desejada. Se o pedido não está no `public`, o evento vai para a DLT.

Quem faz o papel do grupo de Pedidos aqui (o `pedidos-falso`, as ferramentas `publicar_pedido_falso` e `cancelar_pedido_falso` e os testes de integração) passou a gravar no `public` antes de publicar, com os mesmos comandos (`comum/comum/ferramentas/pedido_no_public.py`). No leilão, o pedido só vai para o `public` no fechamento, como o grupo de Pedidos faz.

### A cotação nasce nas transportadoras

| Passo | Quem | Status da cotação |
|---|---|---|
| Calcula o preço e grava a cotação, na mesma transação do evento | Transportadoras | `EMITIDA` |
| Recebe o `cotacao_recebida` com a solicitação aberta | Logística | `VALIDA` |
| Recebe com a solicitação já fechada | Logística | `RECUSADA_TARDE` |
| A transportadora escolhida recusa a viagem | Logística | `VIAGEM_RECUSADA` |

A logística muda o status com gravação condicional (`WHERE status = 'EMITIDA'`). Assim, se o mesmo evento chegar duas vezes, a segunda não muda nada.

## 4. Uma regra que deixou de ser garantida pelo banco

A regra "uma cotação por transportadora em cada solicitação" (RN-07) era uma restrição da nossa tabela antiga: o banco recusava a segunda. A 010 não tem essa restrição.

Na prática, nada mudava: o id da cotação é calculado a partir da solicitação e da transportadora, então a mesma transportadora sempre gera o mesmo id. Mas uma linha gravada por outro caminho, com outro id, passaria. Achamos isso ao reescrever os cenários de teste da especificação (CA-10). A logística agora confere antes de aceitar: se a transportadora já tem cotação aceita na solicitação, a segunda fica `EMITIDA` e não aparece. O teste novo `testes_integracao/test_cotacao_no_public.py` cobre esse caso e o da cotação que não está no banco (vai para a DLT).

## 5. A leitura cruzada

A regra do kit é: nenhum serviço lê o schema de outro. A 010 dá duas exceções: a logística lê o detalhe da cotação (`transportadoras.cotacao_frete_detalhe`), e as transportadoras leem o detalhe da solicitação (`logistica.solicitacao_frete_detalhe`). Seguimos a 010, porque o banco da AWS é do grupo de Banco, e registramos a divergência (L25, ADR-032).

Com isso, as transportadoras não precisam mais de uma cópia da solicitação: leem a mesma linha que a logística grava. A situação da solicitação (aberta, encerrada, cancelada, quem venceu) é calculada na hora.

## 6. O ambiente local igual ao da AWS

| Arquivo | O que faz |
|---|---|
| `services/*/migracoes/001_estrutura.sql` | Cópia da 010 (as migrações antigas, 002 a 009, foram apagadas) |
| `infra/postgres/public/01_estrutura.sql` | As tabelas do `public` que usamos, como estão no banco do grupo de Banco |
| `infra/postgres/public/02_dados_outros_grupos.sql` | Empresas de demonstração (comprador, fornecedor, administrador), categoria e produtos. Endereços não: a logística grava os que faltam |
| `services/transportadoras-service/migracoes/900` a `902` | Transportadoras de demonstração (empresa e transportadora no `public`, detalhe e regra no nosso schema), motoristas e veículos, com UUID |
| `comum/tests/test_modelo_bdsd.py` | Confere que as nossas cópias batem com a 010 |

Depois de mudar o banco, é preciso `docker compose down -v` (apaga os dados) e `docker compose up -d --build`.

## 7. O que muda para quem testa

- Antes de publicar um `pedido_criado`, o pedido precisa estar em `public.pedido`. Use `python -m comum.ferramentas.publicar_pedido_falso`, que grava e publica.
- Para publicar um `cotacao_recebida` de teste, a cotação precisa estar em `public.cotacao_frete` com status `EMITIDA`.
- Os ids são UUID. As especificações continuam usando nomes curtos (`PED-1001`, `transp-economica`), agora como apelidos, com a tabela de correspondência no §8.0 de cada uma (ESP-LOG-001 1.14, ESP-TRP-001 1.10).
- Pedidos dos testes de integração começam com `7e57e57e-`; os do teste de carga, com `c4a6e000-`.

## 8. Resultado

| Verificação | Resultado |
|---|---|
| Testes unitários | 243 passam |
| Testes de integração | 26 passam (2 novos em 09/12 e 4 em 10/12, seção 9) |
| Rotas que o QA listou, no ambiente local | Todas 200 |
| Id que não é UUID na rota | 404, nunca 500 |
| Telas (entregas, rastreio, solicitações) | Funcionando |
| Deploy na AWS | 09/12, às 22:18 UTC, os dois workflows verdes |
| Relatório do QA na AWS (09/12, 23:08) | Aprovado: 26 de 26 verificações, inclusive as 16 rotas que davam 500 na véspera |

Para o fluxo completo funcionar na AWS, falta o grupo de Banco gravar lá as transportadoras de demonstração (pedido na issue #7 do nosso repositório e na issue #25 do repositório deles).

## 9. Em 10/12: cada serviço só mexe no que é dele, e a empresa mudou de dono

O grupo de Banco aplicou mais duas mudanças no banco da AWS (L26):

- **RLS por serviço (migração 021).** RLS (*row level security*) é uma regra que o próprio Postgres confere em cada leitura e gravação. Agora, cada usuário de serviço (`svc_logistica`, `svc_transportadoras` etc.) só faz no `public` o que uma tabela de permissões deles diz. Para nós: a logística só muda o `status` da solicitação e da cotação, e só grava endereço de coleta ou de entrega com coordenadas; o transportadoras-service só cria cotação `EMITIDA` e transportadora com o mesmo id da empresa; da empresa, os dois só leem nome e telefone. Conferimos cada consulta do código com essa tabela: tudo bate, sem mudança. A tabela foi feita a partir do que respondemos na issue #25 deles.
- **A empresa passou a ser gravada pelo Fornecimentos.** O Identity-Service decidiu não gravar fora do banco dele (issue #27 do BDSD). Quem grava `public.empresa` agora é o fornecimentos-service, quando recebe o `empresa_cadastrada`. Só que o transportadoras-service recebe o mesmo evento, ao mesmo tempo, e precisa da empresa já gravada para criar a transportadora. Se o nosso chegasse primeiro, o evento ia direto para a DLT, e a transportadora nunca era criada.

**O ajuste:** empresa que ainda não está lá não é mais "evento inválido". É um erro passageiro: o consumidor tenta de novo depois de 1 s, 2 s e 4 s, como faz com o banco fora do ar. Só se a empresa não aparecer em 7 segundos o evento vai para a DLT. Dois testes de integração novos conferem os dois casos: a empresa gravada meio segundo depois do evento (a transportadora é criada) e a empresa que nunca aparece (DLT na quarta tentativa).

A 021 vale só na AWS: o ambiente local não tem o RLS. Por isso, toda leitura ou gravação nova no `public` precisa ser combinada antes com o grupo de Banco.

**Ainda em 10/12: a transportadora que já existia.** Quando o UX ligou as telas à nossa API, a conta de transportadora da AWS mostrou "sua empresa não tem transportadora". O `empresa_cadastrada` dessa empresa foi publicado antes da adaptação, e o serviço não lê de novo um evento que já passou. No mesmo dia, o Identity ligou na AWS um evento novo, o `empresa_atualizada` (EV-06): ele traz a empresa inteira e fica num tópico "compactado", que guarda a última mensagem de cada empresa. Quando o evento foi ligado, o Identity publicou uma mensagem para cada empresa que já existia (a "carga inicial"). O transportadoras-service passou a ler esse tópico também, com a mesma regra: escopo `CARRIER` ativo vira transportadora real. A única diferença é o formato dos escopos, que no EV-06 vêm como `{scope, is_active}`, inclusive os desligados. Como o serviço nunca leu esse tópico, ele começa do início e encontra a carga inicial. Dois testes de integração conferem: `CARRIER` ativo cria a transportadora (e o `empresa_cadastrada` da mesma empresa não cria outra), e `CARRIER` desligado não cria nada.

## 10. Em 14/12: entregas por produto e o endereço oficial da AWS

**Entregas por produto.** O grupo de Fornecimento e Produtos quer mostrar, no módulo deles, as cargas de cada produto (issue #9 do nosso repositório). A lista de entregas (`GET /api/v1/logistica/entregas`) ganhou um filtro opcional, `?produto_id=`, e cada entrega passou a trazer o campo `produto_id` (antes vinha só o nome). O detalhe da entrega também traz o campo. Não precisou de tabela nem de permissão nova: o produto já vinha de `public.pedido`, numa leitura que a matriz da 021 libera. O filtro se soma aos outros (status e recusadas) e respeita a visibilidade de sempre: o fornecedor só vê as entregas dos pedidos dele. Um `produto_id` que não é UUID devolve a lista vazia, como o filtro `pedido_id` das solicitações. O teste de integração do fluxo completo confere o filtro (ESP-LOG-001 1.16).

**O endereço antigo da AWS deixou de funcionar.** Em 11/12, a Infraestrutura passou a aceitar só o domínio oficial (`https://portal-b2b.printf-pedro.com.br`). O endereço cru do balanceador (`portal-b2b-integracao-alb-...elb.amazonaws.com`) agora responde 403 para tudo. Não é defeito nosso, mas quem for demonstrar precisa usar o domínio oficial. O QA caiu nisso em 11/12 e, em 13/12, retestou pelo domínio certo: 48 de 48 verificações, com transportadora real, frota, cotação, entrega em trânsito e o rastreio.

**Deploy com a AWS desligada.** O ambiente desliga das 00:00 às 10:00. Antes, um push nesse horário deixava o workflow verde sem ter atualizado nenhuma máquina. Agora o workflow conta as máquinas atualizadas e falha se não atualizou nenhuma, como no modelo novo do kit.

## Perguntas que o professor pode fazer

**Por que não pediram para o grupo de Banco usar o DDL de vocês?**
O banco é deles: eles decidem o modelo para todos os grupos. O modelo deles também tem vantagens: o pedido e a empresa ficam num lugar só, com chaves estrangeiras, em vez de cópias em cada serviço.

**Se as tabelas mudaram tanto, por que a API não mudou?**
Por causa das consultas de `consultas.py`: elas montam, a partir das tabelas novas, os mesmos campos de antes. O resto do código continua falando de `solicitacao`, `cotacao` e `entrega`.

**Calcular a rodada e a pontualidade toda vez não fica lento?**
Com os dados do trabalho, não: são contagens pequenas, com índice. Num sistema grande, a pontualidade poderia virar uma tabela atualizada a cada entrega, como era antes. Seguimos o modelo do grupo de Banco, que preferiu não guardar o que dá para calcular.

**Ler a tabela do outro serviço não quebra a regra dos microsserviços?**
Quebra, e está registrado (L25). A 010 prevê essa leitura, e o banco da AWS segue a 010. É só leitura de uma tabela de detalhe, com permissão dada pelo grupo de Banco: nenhum serviço grava no schema do outro, e o fluxo continua avançando por eventos.

**O que acontece se o grupo de Pedidos publicar o evento antes de gravar o pedido?**
O evento vai para a DLT, com o motivo "o pedido não existe em `public.pedido`". Nada fica pela metade: a transação inteira é desfeita. Se o mesmo pedido for publicado de novo depois de gravado, a solicitação abre normalmente.

**Por que um id inválido responde 404, e não 400?**
Para quem chama, um id que não é UUID é um id que não existe. É o mesmo 404 de um id bem formado que não existe, e não revela nada sobre o formato interno.

**O que é o RLS da 021 e o que ele mudou para vocês?**
É uma regra do Postgres que diz, para cada usuário do banco, que linhas e colunas ele pode ler e gravar. O grupo de Banco usou isso para garantir que cada tabela do `public` tem um dono e que os outros só leem. Para nós não mudou nada no código, porque a regra deles foi escrita a partir do que o nosso código já fazia. Mas agora o banco impede, por exemplo, que a logística mude o preço de uma cotação: só o `status`.

**Por que tentar de novo, em vez de esperar o Fornecimentos avisar que gravou a empresa?**
Porque os dois serviços recebem o mesmo evento, e nenhum avisa o outro. Esperar alguns segundos resolve o caso normal (o Fornecimentos grava em menos de um segundo) sem criar um evento novo nem acoplar os dois serviços. Se o Fornecimentos estiver fora do ar por mais tempo, o evento fica na DLT com o motivo escrito (o evento original vai junto, em `originalEvent`). Não temos ferramenta para reprocessar a DLT: seria preciso publicar o evento de novo.

**Por que o filtro por produto não devolve erro quando o id é inválido?**
Porque é um filtro, não um endereço de recurso. "Entregas do produto abc" é uma pergunta válida, cuja resposta é "nenhuma". É o mesmo comportamento do filtro `pedido_id` da lista de solicitações.

**Por que o administrador da empresa (`TENANT_ADMIN`) não vê as entregas?**
O módulo decide o que mostrar pelo papel da empresa no pedido: o comprador vê as compras e o fornecedor vê as vendas. O `TENANT_ADMIN` administra a empresa (usuários, cadastro) e não diz se ela está comprando ou vendendo. Quem quiser ver as entregas troca o contexto para `BUYER` ou `SUPPLIER`, e o resultado é o mesmo da tela de cada um (D25).

**Por que ler dois eventos de empresa, e não só o novo?**
O Identity continua publicando os dois. O `empresa_cadastrada` já funcionava e tem teste; o `empresa_atualizada` cobre as empresas que existiam antes e as mudanças de escopo. Ler os dois não cria transportadora repetida: a gravação usa o id da empresa e não faz nada se ela já existe.
