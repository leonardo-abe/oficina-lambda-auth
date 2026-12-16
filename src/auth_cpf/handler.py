"""POST /auth/cliente — autenticação do cliente por CPF.

1. Valida o CPF (formato e dígitos verificadores)          -> 400 se inválido
2. Busca o cliente no banco e confere se está ativo         -> 401 se não existe ou inativo
3. Emite um JWT com perfil CLIENTE, aceito pela API          -> 200 {access_token}

Cliente inexistente e inativo recebem a mesma resposta, para não revelar quais CPFs
estão cadastrados; o motivo real vai para o log e para a métrica.
"""

import os
from typing import Any

from auth_cpf import repositorio
from comum import cpf, tokens
from comum.configuracao import segredo_jwt
from comum.http import corpo_json, request_id, resposta
from comum.observabilidade import configurar_logger, registrar_metrica

logger = configurar_logger("oficina.auth_cpf")

METRICA_TENTATIVAS = "oficina.auth.tentativas"
MENSAGEM_NAO_AUTORIZADO = "CPF não autorizado"


def _registrar(resultado: str, req_id: str | None, status: int) -> None:
    registrar_metrica(METRICA_TENTATIVAS, tags=["tipo:cliente", f"resultado:{resultado}"])
    logger.info(
        "autenticacao_cpf",
        extra={"resultado": resultado, "request_id": req_id, "http.status_code": status},
    )


def handler(evento: dict[str, Any], _contexto: Any = None) -> dict[str, Any]:
    req_id = request_id(evento)

    try:
        documento = corpo_json(evento).get("cpf")
    except ValueError:
        _registrar("corpo_invalido", req_id, 400)
        return resposta(400, {"detail": 'Envie um JSON no formato {"cpf": "..."}'})

    if not isinstance(documento, str) or not cpf.eh_valido(documento):
        _registrar("cpf_invalido", req_id, 400)
        return resposta(400, {"detail": "CPF inválido"})

    try:
        cliente = repositorio.buscar_cliente_por_documento(cpf.normalizar(documento))
    except Exception:
        logger.exception("falha_consulta_cliente", extra={"request_id": req_id})
        _registrar("erro", req_id, 503)
        return resposta(503, {"detail": "Serviço de autenticação indisponível"})

    if cliente is None:
        _registrar("nao_encontrado", req_id, 401)
        return resposta(401, {"detail": MENSAGEM_NAO_AUTORIZADO})
    if not cliente.ativo:
        _registrar("inativo", req_id, 401)
        return resposta(401, {"detail": MENSAGEM_NAO_AUTORIZADO})

    expiracao = int(os.environ.get("JWT_EXPIRACAO_MINUTOS", "60"))
    token = tokens.emitir_token_cliente(cliente.id, segredo_jwt(), expiracao)
    _registrar("sucesso", req_id, 200)
    return resposta(
        200,
        {"access_token": token, "token_type": "bearer", "expires_in": expiracao * 60},
    )
