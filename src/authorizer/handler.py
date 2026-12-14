"""Lambda authorizer do API Gateway (HTTP API, payload 2.0, respostas simples).

Barra no gateway qualquer requisição às rotas protegidas sem um JWT válido (assinatura,
expiração e claims). A autorização fina (perfil exigido pela rota, OS pertencer ao
cliente) continua na API, que valida o token de novo.
"""

from typing import Any

from comum import tokens
from comum.configuracao import segredo_jwt
from comum.observabilidade import configurar_logger, registrar_metrica

logger = configurar_logger("oficina.authorizer")

METRICA_DECISOES = "oficina.authorizer.decisoes"


def _cabecalho_authorization(evento: dict[str, Any]) -> str | None:
    cabecalhos = evento.get("headers") or {}
    return next((v for k, v in cabecalhos.items() if k.lower() == "authorization"), None)


def handler(evento: dict[str, Any], _contexto: Any = None) -> dict[str, Any]:
    req_id = (evento.get("requestContext") or {}).get("requestId")
    try:
        token = tokens.extrair_bearer(_cabecalho_authorization(evento))
        claims = tokens.validar_token(token, segredo_jwt())
    except tokens.TokenInvalidoError as erro:
        registrar_metrica(METRICA_DECISOES, tags=["resultado:negado"])
        logger.info("token_recusado", extra={"motivo": str(erro), "request_id": req_id})
        return {"isAuthorized": False}

    registrar_metrica(METRICA_DECISOES, tags=["resultado:autorizado", f"perfil:{claims['perfil']}"])
    return {
        "isAuthorized": True,
        "context": {"sub": claims["sub"], "perfil": claims["perfil"]},
    }
