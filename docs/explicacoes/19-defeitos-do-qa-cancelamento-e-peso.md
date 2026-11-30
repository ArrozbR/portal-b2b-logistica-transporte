# 19. Defeitos achados pelo QA: cancelamento simultâneo e peso de 0,001 kg

Em 30/11/2026, o grupo de Teste e Qualidade terminou a rodada de QA de Logística e Transporte. Passaram os 184 testes unitários, o pedido de Sorriso a Santos (três cotações, 47 eventos de rastreio, `ENTREGUE`) e duas escolhas de frete ao mesmo tempo (uma só entrega, como esperado). O parecer foi de **aprovação parcial**, por dois defeitos. Os dois foram corrigidos no mesmo dia.

## 1. Cancelamento ao mesmo tempo que a abertura do frete (prioridade alta)

**O que o QA viu:** com a abertura do frete e o cancelamento do pedido acontecendo juntos, o pedido podia ficar cancelado e a solicitação de frete continuar `ABERTA`.

**Por quê:** os dois eventos vêm por tópicos diferentes (`pedido_criado` e `pedido_atualizado`), e o Kafka não garante ordem entre tópicos. As duas cópias do serviço podiam tratar cada um ao mesmo tempo:

| Instante | Cópia A: abre o frete | Cópia B: cancela |
|---|---|---|
| 1 | O pedido foi cancelado? Não (B ainda não gravou) | Existe solicitação? Não (A ainda não gravou) |
| 2 | Grava a solicitação `ABERTA` | Anota "pedido cancelado" para não abrir depois |
| 3 | Confirma (commit) | Confirma (commit) |

Cada uma decidiu olhando o banco **antes** de a outra gravar. Resultado: cancelado e aberto ao mesmo tempo.

**Reproduzido aqui antes de corrigir:** um teste novo publica 40 pedidos de uma vez, cada um com a abertura e o cancelamento juntos. Em 2 de 3 rodadas, 1 e 4 pedidos terminaram cancelados com frete aberto.

**A correção:** uma **trava por pedido**. Antes de ler ou gravar qualquer coisa do pedido, cada tratador pede ao Postgres a trava "pedido:<id>". Se a outra cópia está com ela, espera o commit dela. Assim, quem vem depois sempre vê o que o primeiro gravou:

- se a abertura vem primeiro, o cancelamento encontra a solicitação e a cancela;
- se o cancelamento vem primeiro, a abertura encontra o "pedido cancelado" e não abre.

| Quem trava o pedido | Por quê |
|---|---|
| Abertura do frete (`pedido_criado`) | É um dos lados da corrida |
| Fechamento do leilão e cancelamento (`pedido_atualizado`) | O outro lado |
| Rastreio (`rastreio_atualizado`) | A viagem recusada pode abrir uma nova rodada (D27), e o cancelamento precisa ver essa rodada |
| Rotina de prazos | O frete indisponível também abre uma nova rodada. Ela só **tenta** a trava: se o pedido está ocupado, deixa para o segundo seguinte |

**Depois da correção:** o mesmo teste passou 6 vezes seguidas (240 pares de abertura e cancelamento simultâneos).

### Por que a rotina só "tenta" a trava?

Para não haver espera cruzada (deadlock). A rotina escolhe a solicitação e a trava antes de saber de qual pedido ela é. Se depois esperasse a trava do pedido, poderia acontecer:

- a rotina segura a solicitação e espera o pedido;
- o cancelamento segura o pedido e espera a solicitação.

Os dois ficariam parados. A regra geral é **travar o pedido antes de qualquer linha**, sempre na mesma ordem. Quem não consegue seguir essa ordem (a rotina) só tenta e, se não conseguir, desiste por enquanto.

## 2. Peso de 0,001 kg

**O que o QA viu:** o contrato aceita `pesoKg` 0,001, mas o banco arredondava para 0,00 e recusava a solicitação (o peso precisa ser maior que zero).

**Por quê:** a coluna `peso_kg` guardava 2 casas decimais. O contrato do grupo de Pedidos diz "quilos, até 3 casas decimais" (gramas).

**A correção:**

| Parte | Antes | Agora |
|---|---|---|
| `logistica.solicitacao_frete.peso_kg` | 2 casas | 3 casas (migração `009_peso_tres_casas.sql`) |
| `transportadoras.solicitacao_recebida.peso_kg` | 2 casas | 3 casas (migração `006_peso_tres_casas.sql`) |
| Peso com mais de 3 casas (fora do contrato) | Falhava no banco, tentava 3 vezes e ia para a DLT | Vai direto para a DLT, com a mensagem "pesoKg com mais de 3 casas decimais" |
| Telas (listas, comparação, rastreio) | O peso aparecia em toneladas com 1 casa: 0,001 kg virava "0 t" | Abaixo de 1 t, aparece em kg, com até 3 casas ("0,001 kg"); de 1 t para cima, continua em toneladas |

O máximo continua o mesmo (10 dígitos antes da vírgula). Conferido: um pedido de 0,001 kg abre o frete com o peso exato nos dois serviços e recebe cotações (o preço tem um mínimo, então nunca sai zero).

**Alinhamento com Pedidos:** não precisou de conversa nova. O contrato deles já dizia 3 casas, e o nosso banco é que estava diferente.

## 3. Onde está cada coisa

| Arquivo | O que mudou |
|---|---|
| `services/logistica-service/logistica/servico.py` | `travar_pedido` e `tentar_travar_pedido`; a trava na abertura, no `pedido_atualizado`, no cancelamento e na rotina; conferência do peso |
| `services/logistica-service/logistica/rastreio.py` | A trava antes de travar a entrega |
| `services/logistica-service/logistica/regras.py` | `peso_dentro_das_casas` (com teste unitário) |
| `services/*/migracoes/` | `009_peso_tres_casas.sql` (logística) e `006_peso_tres_casas.sql` (transportadoras) |
| `testes_integracao/test_corrida_cancelamento.py`, `test_peso_da_carga.py` | Os dois cenários do QA |
| ESP-LOG-001 1.9, ESP-TRP-001 1.5 | RN-38 (nova), RN-01, RN-06, CA-92, CA-93 |
| Relatório técnico | ADR-030 |

**Na AWS:** o script da Infra (`aws-migrate-logistica.sh`) lista as migrações uma a uma, de 001 a 008 e de 001 a 005. Ele precisa incluir as duas novas, e é preciso avisar a Infra.

## 4. Perguntas que o professor pode fazer

**Por que o Kafka não resolve isso sozinho, se os eventos têm a mesma chave (o pedido)?**
A chave garante ordem dentro de um tópico. O `pedido_criado` e o `pedido_atualizado` são tópicos diferentes, consumidos por laços diferentes, às vezes em cópias diferentes do serviço. Entre tópicos não há ordem.

**O que é uma trava consultiva (advisory lock)?**
É uma trava com nome escolhido por nós, guardada no próprio Postgres. Não trava nenhuma tabela, só o nome ("pedido:ped-123"). Como fica no banco, vale para as duas cópias do serviço. A versão usada sai sozinha no fim da transação, então não há risco de ficar presa se o serviço cair.

**Isso deixa o sistema mais lento?**
Só os eventos do mesmo pedido esperam uns pelos outros, e cada espera dura uma transação curta. Pedidos diferentes continuam em paralelo.

**Por que não usar o isolamento SERIALIZABLE do banco?**
Também resolveria, mas faria o banco recusar transações em conflito em qualquer parte do serviço. Cada tratador teria de saber repetir a transação. A trava resolve só onde o problema existe.

**E se o grupo de Pedidos mandar 0,0001 kg?**
É fora do contrato deles (até 3 casas). O evento vai direto para a DLT, com o motivo, sem as 3 tentativas que não adiantariam.
