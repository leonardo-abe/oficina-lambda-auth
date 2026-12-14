"""Emissão e validação do JWT compartilhado com a API (oficina-app).

Contrato: HS256, mesmo segredo (JWT_SECRET_KEY) nos dois lados, claims obrigatórias
sub, perfil e exp. O token de cliente tem perfil CLIENTE e sub = id do cliente.
"""

from datetime import UTC, datetime, timedelta

import jwt

ALGORITMO = "HS256"
PERFIL_CLIENTE = "CLIENTE"
CLAIMS_OBRIGATORIAS = ["sub", "perfil", "exp"]


class TokenInvalidoError(Exception):
    """Token ausente, malformado, com assinatura inválida ou expirado."""


def emitir_token_cliente(
    cliente_id: int, segredo: str, expiracao_minutos: int, agora: datetime | None = None
) -> str:
    emitido_em = agora or datetime.now(UTC)
    payload = {
        "sub": str(cliente_id),
        "perfil": PERFIL_CLIENTE,
        "iat": emitido_em,
        "exp": emitido_em + timedelta(minutes=expiracao_minutos),
    }
    return jwt.encode(payload, segredo, algorithm=ALGORITMO)


def validar_token(token: str, segredo: str) -> dict:
    """Valida assinatura, expiração e claims obrigatórias. Vale para cliente e funcionário."""
    try:
        claims = jwt.decode(
            token,
            segredo,
            algorithms=[ALGORITMO],
            options={"require": CLAIMS_OBRIGATORIAS},
        )
    except jwt.PyJWTError as erro:
        raise TokenInvalidoError(type(erro).__name__) from erro
    if not isinstance(claims.get("sub"), str) or not isinstance(claims.get("perfil"), str):
        raise TokenInvalidoError("claims com tipo inválido")
    return claims


def extrair_bearer(cabecalho: str | None) -> str:
    if not cabecalho:
        raise TokenInvalidoError("cabeçalho Authorization ausente")
    tipo, _, token = cabecalho.partition(" ")
    if tipo.lower() != "bearer" or not token.strip():
        raise TokenInvalidoError("formato esperado: Bearer <token>")
    return token.strip()
