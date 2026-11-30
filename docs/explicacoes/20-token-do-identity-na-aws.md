# 20. Login na AWS: o token do Identity-Service vale sempre

Em 30/11/2026, revisando os repositórios dos outros grupos, apareceu um risco: na AWS, ninguém conseguiria fazer login nas nossas rotas.

## 1. O problema

O nosso serviço confere o token de quem chama a API. Até agora, **uma configuração** dizia qual tipo de token aceitar:

| `JWT_ALGORITHM` | Token aceito |
|---|---|
| `RS256` (padrão, nosso ambiente) | O do Identity-Service, conferido pela chave pública dele (o JWKS) |
| `HS256` | O formato antigo do kit, conferido por um segredo compartilhado |

Na AWS, quem define essa configuração é a Infra, e o arquivo dela põe **`HS256` como padrão**. O Identity-Service assina os tokens em **RS256**. Resultado: com a AWS como está, o nosso serviço recusaria todo token real com 401. A Infra foi perguntada (issue #7 do kit), mas ainda não respondeu.

Testado aqui, com a nossa imagem rodando só com as variáveis da AWS: o token do Identity-Service recebia **401**.

## 2. A correção

Agora o token RS256 do Identity-Service **vale sempre**, qualquer que seja a configuração:

| Token que chega | Configuração `RS256` | Configuração `HS256` (AWS hoje) |
|---|---|---|
| RS256 do Identity-Service | Aceito | **Aceito** (antes: 401) |
| HS256 do formato do kit | 401 | Aceito |
| Qualquer outro (inclusive sem assinatura, `none`) | 401 | 401 |

Testado de novo com as variáveis da AWS: o token do Identity-Service recebe **200**, e sem token continua 401.

## 3. Por que isso continua seguro

O cuidado clássico com tokens JWT é a **confusão de algoritmo**: um atacante pega a chave pública (que é pública) e a usa como se fosse o segredo de um token HS256. Se o serviço deixasse o cabeçalho do token escolher o algoritmo **e** a chave ao mesmo tempo, esse token falso passaria.

Aqui, o cabeçalho só escolhe entre dois caminhos, e cada caminho tem a sua chave fixa:

- **RS256:** conferido só com a chave pública do JWKS, com emissor (`identity-service`) e audiência (`b2b-platform`) conferidos. Sem a chave privada do Identity-Service, ninguém assina um RS256 válido.
- **HS256:** conferido só com o segredo `JWT_SECRET_KEY`, e só quando a configuração é `HS256`. Nunca com a chave pública.

Há testes automáticos para os ataques: token `none`, token HS256 assinado com a chave pública e token RS256 assinado com outra chave. Todos recebem 401.

## 4. Onde está cada coisa

| Arquivo | O que mudou |
|---|---|
| `comum/comum/auth.py` | `_algoritmo_do_token`: escolhe o caminho pelo cabeçalho, com a regra da tabela acima |
| `comum/tests/test_auth.py` | 5 testes novos (RS256 com `HS256` configurado, HS256 sem a configuração, chave pública como segredo, `none`) |
| ESP-LOG-001 1.10, ESP-TRP-001 1.6 | Regra do token (§6) e três casos novos no CA-20 |
| Relatório técnico, pauta e análise do kit | ADR-026 e D25 revistos; L18 resolvido do nosso lado |

## 5. Perguntas que o professor pode fazer

**Antes a regra era "o algoritmo vem da configuração, nunca do token". Por que mudou?**
Porque a configuração da AWS não está nas nossas mãos e estava errada para o token real. O que a regra antiga protegia continua protegido: o token não escolhe a chave. Ele só escolhe entre dois caminhos, cada um com a sua chave fixa.

**E se a Infra mudar o segredo para RS256 depois?**
Continua funcionando. Com `RS256` configurado, só o token do Identity-Service é aceito, como antes.

**O formato antigo do kit (HS256) ainda serve para alguma coisa?**
Para rodar com o kit original, que usa um segredo compartilhado. Ele só vale quando a configuração pede `HS256`. Com o segredo compartilhado, qualquer serviço poderia emitir um token, por isso o padrão do nosso ambiente é `RS256`.
