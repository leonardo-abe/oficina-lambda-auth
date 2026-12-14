# oficina-lambda-auth

**API Gateway** e **Functions serverless** do sistema da oficina mecânica (Tech
Challenge FIAP SOAT, Fase 3):

- **auth-cpf**: autentica o cliente pelo CPF e emite o JWT.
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

Ser a porta de entrada do sistema. Todo acesso passa pelo API Gateway: o cliente se
autentica pelo CPF numa Function, sem senha, e recebe um token que a API aceita; as
rotas protegidas só chegam à API com um token válido. A notificação ao cliente roda
fora da API, de forma assíncrona.

## Tecnologias

- Python 3.13 (AWS Lambda), PyJWT, pg8000 (PostgreSQL com TLS)
- AWS API Gateway (HTTP API) com Lambda authorizer e VPC Link, SNS, SES, SSM Parameter Store
- Terraform (state remoto no S3), GitHub Actions
- Datadog Serverless (layer `datadog_lambda` + extensão): logs, métricas e traces
- pytest, ruff, Checkov

## Arquitetura

```mermaid
flowchart LR
    Cliente(["Cliente / Funcionário"]) -->|HTTPS| GW

    subgraph GW["API Gateway HTTP API (por ambiente)"]
        R1["POST /auth"]
        R2["GET /health, /docs, /openapi.json\nPOST /api/v1/auth/login"]
        R3["ANY /api/{proxy+}"]
    end

    R1 --> Auth["λ auth-cpf\n(subnets privadas)"]
    R3 -. "valida o JWT" .-> Authz["λ authorizer"]
    R2 & R3 -->|"VPC Link"| NLB["NLB interno\n(oficina-app no EKS)"]

    Auth -->|"TLS"| RDS[("RDS PostgreSQL\n(oficina-infra-db)")]
    Auth & Authz -->|"segredos"| SSM["SSM Parameter Store"]

    API["oficina-api"] -->|"evento de OS"| SNS["SNS oficina-notificacoes"]
    SNS --> Notif["λ notificacao"] -->|"e-mail"| SES["Amazon SES"]

    Auth & Authz & Notif -.->|"logs, métricas, traces\n(via NAT)"| DD[("Datadog")]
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

    C->>GW: POST /auth {"cpf": "529.982.247-25"}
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

### Rotas protegidas

O authorizer valida assinatura, expiração e as claims `sub`, `perfil` e `exp` de qualquer
token (cliente ou funcionário) e guarda a decisão em cache por 5 minutos. A API valida o
token de novo e aplica a regra fina: perfil exigido pela rota e, nas rotas do cliente, se
a OS é dele. O gateway também sobrescreve o `X-Request-ID` com o `requestId` dele, que
vira o identificador de correlação nos logs da API.

### Notificação

A API publica no SNS um evento por mudança de status (`ORCAMENTO_GERADO` ou
`STATUS_ALTERADO`) e não espera o envio. A Function monta o e-mail (itens e total do
orçamento, ou o novo status) e envia pelo SES. Sem remetente configurado
(`EMAIL_REMETENTE`), ela registra a notificação no log. Falha no envio volta para o SNS,
que tenta de novo, e aparece na métrica.

## O que é criado

**Rede, compartilhada pelos ambientes** (`terraform/rede`):

| Recurso | Para quê |
|---|---|
| 2 subnets privadas na VPC default | auth-cpf e VPC Link |
| NAT Gateway + Elastic IP | Saída para a internet das subnets privadas (SSM, Datadog) |
| Security groups | Functions (sem entrada) e VPC Link (saída só para o NLB) |

**Por ambiente** (`terraform/ambiente`, um state para `homolog` e outro para `prod`):

| Recurso | Configuração |
|---|---|
| 3 Functions (`oficina-<nome>-<ambiente>`) | Python 3.13, `LabRole`, layers do Datadog; auth-cpf nas subnets privadas |
| API Gateway HTTP API | Rotas acima, authorizer, VPC Link, logs de acesso em JSON, limite de requisições |
| SNS `oficina-notificacoes-<ambiente>` | Criptografado; a Function de notificação é assinante |
| SES | Identidade do remetente, quando `EMAIL_REMETENTE` está definido |
| SSM | `/oficina/<ambiente>/auth/jwt_secret` (SecureString), `/sns/topic_arn`, `/api/gateway_url` |

## Integração com os outros repositórios

| Parâmetro no SSM | Gravado por | Uso aqui |
|---|---|---|
| `/oficina/<ambiente>/db/*` | oficina-infra-db | Conexão da auth-cpf com o banco |
| NLB com a tag `kubernetes.io/service-name=oficina-<ambiente>/oficina-api` | oficina-app | Destino do VPC Link |
| `/oficina/<ambiente>/sns/topic_arn` | este repositório | A API publica os eventos de OS |
| `/oficina/<ambiente>/api/gateway_url` | este repositório | Synthetic test (oficina-infra-k8s) e resumo do deploy da API |

Ordem para subir o projeto do zero: oficina-infra-db e oficina-infra-k8s → oficina-app
→ **oficina-lambda-auth**. Depois, rode de novo o deploy do oficina-app (para ele passar a
publicar no SNS) e o apply do oficina-infra-k8s (para criar o Synthetic test).

## Observabilidade

As três Functions usam a layer e a extensão do Datadog: logs JSON, traces e métricas
vão para o Datadog com `env` e `service` (`oficina-auth-cpf`, `oficina-authorizer`,
`oficina-notificacao`).

| Métrica | Tags |
|---|---|
| `oficina.auth.tentativas` | `resultado`: sucesso, cpf_invalido, nao_encontrado, inativo, corpo_invalido, erro |
| `oficina.authorizer.decisoes` | `resultado`: autorizado ou negado; `perfil` |
| `oficina.notificacao.enviadas` | `tipo`; `resultado`: enviada, log, falha, descartada |

## Executar os testes

```bash
uv sync
uv run ruff check src tests
uv run pytest            # 71 testes, cobertura mínima de 90% (atual: 99%)
```

## Testar no ambiente

Com a URL do gateway (resumo do pipeline ou `/oficina/<ambiente>/api/gateway_url`):

```bash
URL=https://<id>.execute-api.us-east-1.amazonaws.com

# 1. login do cliente (CPF de um cliente ativo cadastrado na API)
TOKEN=$(curl -s -X POST "$URL/auth" -H 'Content-Type: application/json' \
  -d '{"cpf":"529.982.247-25"}' | jq -r .access_token)

# 2. ordens de serviço do cliente
curl -s "$URL/api/v1/ordens-servico/minhas" -H "Authorization: Bearer $TOKEN"

# sem token: 401 no próprio gateway
curl -i "$URL/api/v1/ordens-servico/minhas"
```

O Swagger fica em `$URL/docs`, e a collection do Postman em
[`docs/openapi.json`](https://github.com/leonardo-abe/oficina-app/blob/main/docs/openapi.json)
do oficina-app.

## CI/CD

| Evento | O que roda |
|---|---|
| Pull Request para `develop` ou `main` | ruff, pytest, `terraform fmt` e `validate`, Checkov |
| Merge em `develop` | Build, rede, deploy em **homologação** e smoke test |
| Merge em `main` | Build, rede, deploy em **produção** e smoke test |
| Manual (Actions → ci-cd → Run workflow) | `apply` ou `destroy` de um ambiente; `destroy-rede` remove o NAT (destrua os dois ambientes antes) |

O smoke test confere, pelo gateway, `GET /health` (200), `POST /auth` com CPF inválido
(400) e uma rota protegida sem token (401). `main` e `develop` são protegidas, e o deploy
automático só roda com a variável `DEPLOY_HABILITADO=true`.

### Secrets e variáveis

| Escopo | Nome | Observação |
|---|---|---|
| Secret do repositório | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Credenciais da sessão atual do AWS Academy |
| Secret do repositório | `DATADOG_API_KEY` | Extensão do Datadog nas Functions |
| Secret dos environments `homolog` e `production` | `JWT_SECRET_KEY` | **Mesmo valor** do environment correspondente no oficina-app |
| Variável | `DATADOG_SITE` | Padrão `datadoghq.com` |
| Variável | `EMAIL_REMETENTE` | Opcional: remetente verificado no SES |
| Variável | `DEPLOY_HABILITADO` | `true` para o pipeline aplicar na AWS |

## Segurança

- CPF validado antes de qualquer consulta; consulta parametrizada; resposta igual para
  CPF inexistente e cliente inativo; limite de 5 requisições por segundo no `/auth`.
- Segredos (senha do banco, segredo do JWT) lidos do SSM em runtime, nunca em variável
  de ambiente; conexão com o RDS por TLS com verificação do certificado.
- auth-cpf em subnet privada, sem nenhuma porta de entrada; a API fica atrás de um NLB
  interno, acessível só pelo VPC Link.
- Checkov roda em todo Pull Request; as exceções estão justificadas no código
  (`#checkov:skip`). A principal: a API key do Datadog fica em variável de ambiente da
  Function (chave só de ingestão de dados, sem acesso de leitura à conta).

## AWS Academy

- As Functions e o authorizer usam a `LabRole` (o lab não permite criar IAM roles).
- O NAT Gateway cobra por hora enquanto existir: ao encerrar a sessão, destrua os dois
  ambientes e depois a rede (`destroy-rede`).
- O SES começa em sandbox: remetente e destinatário precisam estar verificados. Para a
  demonstração, use o mesmo e-mail verificado como remetente e como e-mail do cliente.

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
