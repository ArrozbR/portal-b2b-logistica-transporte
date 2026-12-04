# 22. Kafka com senha e a chave do token no servidor da Autenticação

Em 03/12/2026, revisando de novo o kit e o ambiente da AWS, apareceram dois riscos para os nossos serviços lá. Os dois foram resolvidos no pacote `comum/`, que vale para os dois serviços.

## 1. Kafka com TLS e senha

### O que mudou na Infra

No mesmo dia, a Infra preparou o Redpanda da AWS para exigir duas coisas de quem se conecta:

| Exigência | O que é |
|---|---|
| **TLS** | A conexão é cifrada, como o `https` de um site. O cliente confere o certificado do Redpanda com o certificado da "autoridade" que o assinou (`KAFKA_SSL_CAFILE`) |
| **SASL/SCRAM-SHA-256** | Usuário e senha. A senha não trafega aberta: o cliente prova que a conhece |

Juntos, o nome técnico é `SASL_SSL`. O arquivo da AWS (`docker-compose.aws.yml`) já passa a todos os serviços as variáveis `KAFKA_SECURITY_PROTOCOL`, `KAFKA_SASL_MECHANISM`, `KAFKA_SASL_USERNAME`, `KAFKA_SASL_PASSWORD` e `KAFKA_SSL_CAFILE`. Hoje o protocolo ainda está em `PLAINTEXT` (sem TLS nem senha), mas o roteiro da Infra (`checklist_producao.txt`) troca para `SASL_SSL`.

### O problema

O nosso código só sabia abrir conexão sem TLS e sem senha. No dia em que a Infra ligasse o `SASL_SSL`, os dois serviços perderiam o Kafka: nenhum evento entraria ou sairia, e o `/health/ready` ficaria em 503.

### A correção

Uma função só, `kafka.conexao()` em `comum/comum/kafka.py`, monta as opções de conexão a partir dessas variáveis. Todo cliente Kafka a usa: o produtor, o consumidor e as ferramentas de teste (`pedidos-falso`, `publicar_pedido_falso`, `cancelar_pedido_falso`).

| `KAFKA_SECURITY_PROTOCOL` | O que a conexão faz |
|---|---|
| Ausente ou vazio (nosso ambiente) | `PLAINTEXT`, como sempre |
| `SASL_SSL` (AWS, quando a Infra ligar) | TLS conferido com `KAFKA_SSL_CAFILE`, mais usuário e senha |
| `SSL` ou `SASL_PLAINTEXT` | Só TLS, ou só a senha |
| Qualquer outro valor | O serviço não sobe, com a mensagem dizendo os valores aceitos |

### Como foi testado

Além de 8 testes unitários (`comum/tests/test_kafka.py`), subimos aqui um Redpanda configurado como o da Infra (TLS e SCRAM-SHA-256), com um certificado gerado para o teste:

| Caso | Resultado |
|---|---|
| `SASL_SSL` com a senha certa | Publica e lê a mensagem |
| `SASL_SSL` com a senha errada | Conexão recusada |
| `SASL_SSL` sem o certificado da autoridade | Conexão recusada |
| `PLAINTEXT` (sem TLS) num Redpanda que exige TLS | Conexão recusada |

E o nosso ambiente local, sem as variáveis, continua em `PLAINTEXT` (o log mostra `"protocolo": "PLAINTEXT"`).

## 2. A chave do token no servidor da Autenticação

### O problema

O nosso serviço confere a assinatura do token com a chave pública do Identity-Service, que fica num endereço chamado **JWKS** (`/.well-known/jwks.json`). O endereço padrão era o do gateway do kit (`http://gateway:8080/.well-known/jwks.json`).

Na AWS, o Identity-Service não está rodando: o gateway responde **502** nesse endereço (conferido em 30/11 e 03/12). Ele roda no servidor do próprio grupo de Autenticação, `https://identity.matheus-alves.dev`, que é o que o site do UX usa para o login. Resultado: na AWS, todo token real recebia 503 (`AUTENTICACAO_INDISPONIVEL`).

### A correção

`AUTH_JWKS_URL` agora aceita **vários endereços**, separados por vírgula, tentados em ordem até um deles conhecer a chave (`kid`) que assinou o token. O padrão é:

1. `http://gateway:8080/.well-known/jwks.json` (o do kit, que a Autenticação indicou);
2. `https://identity.matheus-alves.dev/.well-known/jwks.json` (o servidor deles).

| Situação | Resposta |
|---|---|
| Um dos endereços conhece o `kid` | Confere a assinatura com essa chave |
| Algum respondeu, nenhum conhece o `kid` | 401 `TOKEN_INVALIDO` |
| Todos fora do ar | 503 `AUTENTICACAO_INDISPONIVEL` |

Um detalhe: o servidor da Autenticação recusa (403) pedidos com a "identidade" padrão do Python (`Python-urllib`). Por isso o nosso serviço se identifica como `portal-b2b-logistica-service` (ou `transportadoras-service`).

### Como foi testado

5 testes unitários novos em `comum/tests/test_auth.py`. E contra o servidor real: a chave do `kid` publicado lá (`key-2026-02`) é encontrada no segundo endereço, e um token com esse `kid` e assinatura falsa continua recusado (401).

**O que ainda falta:** testar com um token real emitido pelo servidor deles. Pelo código do Identity-Service, o emissor (`iss`) e a audiência (`aud`) padrão são `identity-service` e `b2b-platform`, os mesmos que conferimos. Se o servidor deles usar outros, basta configurar `JWT_ISSUER` e `JWT_AUDIENCE`.

## 3. Onde está cada coisa

| Arquivo | O que mudou |
|---|---|
| `comum/comum/kafka.py` | `conexao()`: endereço, TLS e senha para todo cliente Kafka |
| `comum/comum/consumidor.py` e `comum/comum/ferramentas/*` | Usam `conexao()` |
| `comum/comum/auth.py` | Vários endereços de JWKS (`enderecos_jwks()`), `User-Agent` próprio |
| `comum/tests/test_kafka.py`, `comum/tests/test_auth.py` | 13 testes novos (213 no total) |
| ESP-LOG-001 1.11, ESP-TRP-001 1.7 | Configuração e regra do JWKS (sem mudança de rota, campo, erro ou evento) |
| `docs/04-analise-do-kit.md` | L22 (Kafka) e L23 (Identity fora da AWS) |
| Relatório técnico | Seção 10 e versão 2.6 |

## 4. Perguntas que o professor pode fazer

**Por que não deixar o Kafka sem senha, se funciona?**
Quem decide é a Infra, dona do Redpanda. Sem senha, qualquer máquina da rede poderia publicar um `pedido_criado` falso. O nosso código só precisava saber falar do jeito que a Infra escolher.

**Por que o serviço não sobe se o protocolo estiver escrito errado?**
Para o erro aparecer na hora, no log do deploy, e não virar um serviço que sobe mas não recebe eventos.

**Não é perigoso aceitar chaves de dois lugares?**
Os dois são da Autenticação: o endereço do kit e o servidor deles. A chave só serve para conferir a assinatura; quem não tem a chave privada da Autenticação não consegue assinar um token que passe. E o emissor e a audiência continuam conferidos.

**Por que tentar o gateway primeiro?**
Porque é o endereço oficial do kit. Quando a Infra puser o Identity-Service na AWS, ele volta a ser usado, sem mudar nada no nosso código.
