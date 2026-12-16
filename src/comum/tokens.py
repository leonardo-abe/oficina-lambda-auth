"""Emissão e validação do JWT compartilhado com a API (oficina-app).

Contrato: HS256, mesmo segredo (JWT_SECRET_KEY) nos dois lados, claims obrigatórias
sub, perfil e exp. Token de cliente: perfil CLIENTE e sub = id do cliente. Token de
funcionário: perfil ADMIN, ATENDENTE ou MECANICO e sub = id do usuário.
"""

from datetime import UTC, datetime, timedelta

import jwt

ALGORITMO = "HS256"
PERFIL_CLIENTE = "CLIENTE"
PERFIS_FUNCIONARIO = frozenset({"ADMIN", "ATENDENTE", "MECANICO"})
CLAIMS_OBRIGATORIAS = ["sub", "perfil", "exp"]


class TokenInvalidoError(Exception):
    """Token ausente, malformado, com assinatura inválida ou expirado."""


def _emitir(
    sub: int, perfil: str, segredo: str, expiracao_minutos: int, agora: datetime | None
) -> str:
    emitido_em = agora or datetime.now(UTC)
    payload = {
        "sub": str(sub),
        "perfil": perfil,
        "iat": emitido_em,
        "exp": emitido_em + timedelta(minutes=expiracao_minutos),
    }
    return jwt.encode(payload, segredo, algorithm=ALGORITMO)


def emitir_token_cliente(
    cliente_id: int, segredo: str, expiracao_minutos: int, agora: datetime | None = None
) -> str:
    return _emitir(cliente_id, PERFIL_CLIENTE, segredo, expiracao_minutos, agora)


def emitir_token_funcionario(
    usuario_id: int,
    perfil: str,
    segredo: str,
    expiracao_minutos: int,
    agora: datetime | None = None,
) -> str:
    if perfil not in PERFIS_FUNCIONARIO:
        raise ValueError(f"perfil de funcionário desconhecido: {perfil}")
    return _emitir(usuario_id, perfil, segredo, expiracao_minutos, agora)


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
