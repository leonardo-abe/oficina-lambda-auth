# oficina-lambda-auth

**API Gateway** e **Functions serverless** do sistema da oficina mecânica (Tech
Challenge FIAP SOAT, Fase 3):

- **auth-cpf**: autentica o cliente pelo CPF e emite o JWT.
- **auth-funcionario**: autentica o funcionário (admin, atendente, mecânico) por e-mail e
  senha e emite o JWT.
- **authorizer**: Lambda authorizer do API Gateway, que barra requisições sem token válido.
- **notificacao**: assina o tópico de eventos das Ordens de Serviço e avisa o cliente por e-mail.

Faz parte de um projeto com 4 repositórios; a visão geral do sistema está no
[oficina-app](https://github.com/leonardo-abe/oficina-app#readme).

| Repositório | Responsabilidade |
|---|---|
| [oficina-app](https://github.com/leonardo-abe/oficina-app) | API FastAPI e deploy no Kubernetes |
| **oficina-lambda-auth** (este) | API Gateway e Functions serverless |
| [oficina-infra-k8s](https://github.com/leonardo-abe/oficina-infra-k8s) | Cluster EKS, Datadog Agent, dashboards e monitores |
| [oficina-infra-db](https://github.com/leonardo-abe/oficina-infra-db) | Bancos PostgreSQL gerenciados (RDS) |

## Propósito

Ser a porta de entrada do sistema. Todo acesso passa pelo API Gateway e **toda
autenticação é serverless**: o cliente se autentica pelo CPF, sem senha, e o funcionário
por e-mail e senha, cada um numa Function que emite o token. A API não emite tokens, só
os valida; as rotas protegidas só chegam a ela com um token válido. A notificação ao cliente roda
fora da API, de forma assíncrona.

## Tecnologias

- Python 3.13 (AWS Lambda), PyJWT, bcrypt, pg8000 (PostgreSQL com TLS)
- AWS API Gateway (HTTP API) com Lambda authorizer e VPC Link, SNS (eventos e e-mail), SSM Parameter Store; SES opcional
- Terraform (state remoto no S3), GitHub Actions
- Datadog Serverless (layer `datadog_lambda` + extensão): logs, métricas e traces
- pytest, ruff, Checkov

## Arquitetura

```mermaid
flowchart LR
    Cliente(["Cliente / Funcionário"]) -->|HTTPS| GW

    subgraph GW["API Gateway HTTP API (por ambiente)"]
        R1["POST /auth/cliente"]
        R4["POST /auth/funcionario"]
        R2["GET /health, /docs, /openapi.json"]
        R3["ANY /api/{proxy+}"]
    end

    R1 --> Auth["λ auth-cpf\n(subnets privadas)"]
    R4 --> AuthF["λ auth-funcionario\n(subnets privadas)"]
    R3 -. "valida o JWT" .-> Authz["λ authorizer"]
    R2 & R3 -->|"VPC Link"| NLB["NLB interno\n(oficina-app no EKS)"]

    Auth & AuthF -->|"TLS, só leitura"| RDS[("RDS PostgreSQL\n(oficina-infra-db)")]
    Auth & AuthF & Authz -->|"segredos"| SSM["SSM Parameter Store"]

    API["oficina-api"] -->|"evento de OS"| SNS["SNS oficina-notificacoes"]
    SNS --> Notif["λ notificacao"] -->|"e-mail"| Emails["SNS oficina-emails\n(ou SES, se disponível)"]

    Auth & AuthF & Authz & Notif -.->|"logs, métricas, traces\n(via NAT)"| DD[("Datadog")]
```

### Autenticação por CPF

```mermaid
sequenceDiagram
    autonumber
    actor C as Cliente
    participant GW as API Gateway
    participant LA as λ auth-cpf
    participant SSM as SSM
    participant DB as RDS

    C->>GW: POST /auth/cliente {"cpf": "529.982.247-25"}
    GW->>LA: invoca (limite: 5 req/s, rajada 10)
    LA->>LA: valida formato e dígitos verificadores
    alt CPF inválido
        LA-->>C: 400 CPF inválido
    end
    LA->>SSM: credenciais do banco e segredo do JWT (1ª invocação do container)
    LA->>DB: SELECT id, ativo FROM clientes WHERE documento = :cpf
    alt não encontrado ou inativo
        LA-->>C: 401 CPF não autorizado (mesma resposta nos dois casos)
    end
    LA-->>C: 200 {"access_token", "token_type": "bearer", "expires_in": 3600}
```

O token é um JWT HS256 com `sub` = id do cliente, `perfil` = `CLIENTE` e validade de 60
minutos, assinado com o mesmo segredo que a API usa (`JWT_SECRET_KEY`). A resposta é a
mesma para CPF não cadastrado e cliente inativo, para não revelar quais CPFs existem; o
motivo real fica no log e na métrica.

### Autenticação do funcionário

```mermaid
sequenceDiagram
    autonumber
    actor F as Funcionário
    participant GW as API Gateway
    participant LF as λ auth-funcionario
    participant DB as RDS

    F->>GW: POST /auth/funcionario {"email", "senha"}
    GW->>LF: invoca (limite: 5 req/s, rajada 10)
    alt corpo malformado
        LF-->>F: 400
    end
    LF->>DB: SELECT id, senha_hash, perfil, ativo FROM usuarios WHERE email = :email
    LF->>LF: confere a senha com bcrypt (sempre, mesmo sem usuário)
    alt e-mail inexistente, inativo ou senha errada
        LF-->>F: 401 E-mail ou senha inválidos (mesma resposta nos três casos)
    end
    LF-->>F: 200 {"access_token", "token_type": "bearer", "expires_in": 3600}
```

O token tem `sub` = id do usuário e `perfil` = `ADMIN`, `ATENDENTE` ou `MECANICO`. Os
funcionários são cadastrados pela API (`POST /api/v1/usuarios`, só admin), que grava o
hash bcrypt da senha; a Function só lê a tabela `usuarios`. Quando o e-mail não existe, a
Function verifica a senha contra um hash aleatório, para que o tempo de resposta não
revele quais e-mails estão cadastrados.

### Rotas protegidas

O authorizer valida assinatura, expiração e as claims `sub`, `perfil` e `exp` de qualquer
token (cliente ou funcionário) e guarda a decisão em cache por 5 minutos. A API valida o
token de novo e aplica a regra fina: perfil exigido pela rota e, nas rotas do cliente, se
a OS é dele. O gateway também sobrescreve o `X-Request-ID` com o `requestId` dele, que
vira o identificador de correlação nos logs da API.

### Notificação

A API publica no SNS um evento por mudança de status (`ORCAMENTO_GERADO` ou
`STATUS_ALTERADO`) e não espera o envio. A Function monta o e-mail (itens e total do
orçamento, ou o novo status) e entrega pelo primeiro canal configurado:

1. **SES** (`EMAIL_REMETENTE`): e-mail direto para o endereço do cliente.
2. **Tópico SNS de e-mail** (`EMAIL_NOTIFICACAO`): a Function publica o e-mail já
   formatado no tópico `oficina-emails-<ambiente>`, e o SNS entrega na caixa assinante.
   É o canal usado no AWS Academy, que bloqueia o SES. O endereço precisa confirmar a
   assinatura pelo link que a AWS envia.
3. **Nenhum**: a notificação fica registrada no log.

Falha no envio volta para o SNS, que tenta de novo, e aparece na métrica
`oficina.notificacao.enviadas` (tags `canal` e `resultado`).

## O que é criado

**Rede, compartilhada pelos ambientes** (`terraform/rede`):

| Recurso | Para quê |
|---|---|
| 2 subnets privadas na VPC default | Functions de login e VPC Link |
| NAT Gateway + Elastic IP | Saída para a internet das subnets privadas (SSM, Datadog) |
| Security groups | Functions (sem entrada) e VPC Link (saída só para o NLB) |

**Por ambiente** (`terraform/ambiente`, um state para `homolog` e outro para `prod`):

| Recurso | Configuração |
|---|---|
| 4 Functions (`oficina-<nome>-<ambiente>`) | Python 3.13, `LabRole`, layers do Datadog; as de login nas subnets privadas |
| API Gateway HTTP API | Rotas acima, authorizer, VPC Link, logs de acesso em JSON, limite de requisições |
| SNS `oficina-notificacoes-<ambiente>` | Criptografado; a Function de notificação é assinante |
| SES | Identidade do remetente, quando `EMAIL_REMETENTE` está definido |
| SNS `oficina-emails-<ambiente>` | Tópico e assinatura de e-mail, quando `EMAIL_NOTIFICACAO` está definido |
| SSM | `/oficina/<ambiente>/auth/jwt_secret` (SecureString), `/sns/topic_arn`, `/api/gateway_url` |

## Integração com os outros repositórios

| Parâmetro no SSM | Gravado por | Uso aqui |
|---|---|---|
| `/oficina/<ambiente>/db/*` | oficina-infra-db | Conexão das Functions de login com o banco |
| NLB com a tag `kubernetes.io/service-name=oficina-<ambiente>/oficina-api` | oficina-app | Destino do VPC Link |
| `/oficina/<ambiente>/sns/topic_arn` | este repositório | A API publica os eventos de OS |
| `/oficina/<ambiente>/api/gateway_url` | este repositório | Synthetic test (oficina-infra-k8s) e resumo do deploy da API |

Ordem para subir o projeto do zero: oficina-infra-db e oficina-infra-k8s → oficina-app
→ **oficina-lambda-auth**. Depois, rode de novo o deploy do oficina-app (para ele passar a
publicar no SNS) e o apply do oficina-infra-k8s (para criar o Synthetic test).

## Observabilidade

As quatro Functions usam a layer e a extensão do Datadog: logs JSON, traces e métricas
vão para o Datadog com `env` e `service` (`oficina-auth-cpf`, `oficina-auth-funcionario`,
`oficina-authorizer`, `oficina-notificacao`).

| Métrica | Tags |
|---|---|
| `oficina.auth.tentativas` | `tipo`: cliente ou funcionario; `resultado`: sucesso, cpf_invalido, nao_encontrado, inativo, senha_invalida, corpo_invalido, erro |
| `oficina.authorizer.decisoes` | `resultado`: autorizado ou negado; `perfil` |
| `oficina.notificacao.enviadas` | `tipo`; `resultado`: enviada, log, falha, descartada |

## Executar os testes

```bash
uv sync
uv run ruff check src tests
uv run pytest            # 95 testes, cobertura mínima de 90% (atual: 100%)
```

## Testar no ambiente

A URL do gateway sai do SSM (também aparece no resumo do pipeline), e a senha do admin é
a do secret `SEED_ADMIN_SENHA` do environment no oficina-app, exportada antes em
`SENHA_ADMIN`:

```bash
URL=$(aws ssm get-parameter --name /oficina/prod/api/gateway_url \
  --query Parameter.Value --output text)

# 1. login do funcionário (admin criado pelo seed do oficina-app)
ADMIN=$(curl -s -X POST "$URL/auth/funcionario" -H 'Content-Type: application/json' \
  -d "{\"email\":\"admin@oficina.com.br\",\"senha\":\"$SENHA_ADMIN\"}" | jq -r .access_token)

# 2. admin cadastra um cliente
curl -s -X POST "$URL/api/v1/clientes" -H "Authorization: Bearer $ADMIN" \
  -H 'Content-Type: application/json' \
  -d '{"nome":"Maria","documento":"529.982.247-25","email":"maria@exemplo.com","telefone":"11999999999"}'

# 3. login do cliente pelo CPF
TOKEN=$(curl -s -X POST "$URL/auth/cliente" -H 'Content-Type: application/json' \
  -d '{"cpf":"529.982.247-25"}' | jq -r .access_token)

# 4. ordens de serviço do cliente
curl -s "$URL/api/v1/ordens-servico/minhas" -H "Authorization: Bearer $TOKEN"

# sem token: 401 no próprio gateway
curl -i "$URL/api/v1/ordens-servico/minhas"
```

O Swagger fica em `$URL/docs`. A collection do Postman com o fluxo completo está em
[`docs/postman/oficina-fluxo-completo.postman_collection.json`](https://github.com/leonardo-abe/oficina-app/blob/main/docs/postman/oficina-fluxo-completo.postman_collection.json)
do oficina-app.

## CI/CD

| Evento | O que roda |
|---|---|
| Pull Request para `develop` ou `main` | ruff, pytest, `terraform fmt` e `validate`, Checkov |
| Merge em `develop` | Build, rede, deploy em **homologação** e smoke test |
| Merge em `main` | Build, rede, deploy em **produção** e smoke test |
| Manual (Actions → ci-cd → Run workflow) | `apply` ou `destroy` de um ambiente; `destroy-rede` remove o NAT (destrua os dois ambientes antes) |

O smoke test confere, pelo gateway, `GET /health` (200), as duas rotas de login com
corpo inválido (400) e uma rota protegida sem token (401). `main` e `develop` são protegidas, e o deploy
automático só roda com a variável `DEPLOY_HABILITADO=true`.

### Secrets e variáveis

| Escopo | Nome | Observação |
|---|---|---|
| Secret do repositório | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Credenciais da sessão atual do AWS Academy |
| Secret do repositório | `DATADOG_API_KEY` | Extensão do Datadog nas Functions |
| Secret dos environments `homolog` e `production` | `JWT_SECRET_KEY` | **Mesmo valor** do environment correspondente no oficina-app |
| Variável | `DATADOG_SITE` | Padrão `datadoghq.com` |
| Variável | `EMAIL_REMETENTE` | Opcional: remetente verificado no SES |
| Variável | `EMAIL_NOTIFICACAO` | Opcional: caixa que recebe os e-mails pelo tópico SNS (contas sem SES) |
| Variável | `DEPLOY_HABILITADO` | `true` para o pipeline aplicar na AWS |

## Segurança

- CPF validado antes de qualquer consulta; consultas parametrizadas; resposta igual para
  CPF inexistente e cliente inativo, e para e-mail inexistente, funcionário inativo e
  senha errada (com o mesmo custo de bcrypt nos três casos); limite de 5 requisições por
  segundo em cada rota de login.
- Segredos (senha do banco, segredo do JWT) lidos do SSM em runtime, nunca em variável
  de ambiente; conexão com o RDS por TLS com verificação do certificado.
- Functions de login em subnet privada, sem nenhuma porta de entrada; a API fica atrás de um NLB
  interno, acessível só pelo VPC Link.
- Checkov roda em todo Pull Request; as exceções estão justificadas no código
  (`#checkov:skip`). A principal: a API key do Datadog fica em variável de ambiente da
  Function (chave só de ingestão de dados, sem acesso de leitura à conta).

## AWS Academy

- As Functions e o authorizer usam a `LabRole` (o lab não permite criar IAM roles).
- O NAT Gateway cobra por hora enquanto existir: ao encerrar a sessão, destrua os dois
  ambientes e depois a rede (`destroy-rede`).
- O AWS Academy bloqueia o SES (`ses:VerifyEmailIdentity` é negado). Por isso o e-mail
  ao cliente sai pelo tópico SNS `oficina-emails-<ambiente>`: defina a variável
  `EMAIL_NOTIFICACAO` e confirme a assinatura pelo link que a AWS envia para essa caixa.

## Colaboradores

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/leonardo-abe">
        <img src="https://github.com/leonardo-abe.png" width="100px;" alt="Foto de Leonardo Tadanory Abe no GitHub"/>
        <br />
        <sub><b>Leonardo Tadanory Abe</b></sub>
      </a>
    </td>
  </tr>
</table>
