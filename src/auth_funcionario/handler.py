"""POST /auth/funcionario — autenticação do funcionário (admin, atendente, mecânico).

1. Valida o corpo {"email", "senha"}                         -> 400 se malformado
2. Busca o funcionário no banco e confere a senha (bcrypt)   -> 401 se não confere
3. Emite um JWT com o perfil do funcionário, aceito pela API -> 200 {access_token}

E-mail inexistente, funcionário inativo e senha errada recebem a mesma resposta, e o
custo de tempo é o mesmo nos três casos (o bcrypt roda sempre): não dá para descobrir,
nem pela resposta nem pelo tempo, quais e-mails estão cadastrados.
"""

import os
import secrets
from functools import lru_cache
from typing import Any

import bcrypt

from auth_funcionario import repositorio
from comum import tokens
from comum.configuracao import segredo_jwt
from comum.http import corpo_json, request_id, resposta
from comum.observabilidade import configurar_logger, registrar_metrica

logger = configurar_logger("oficina.auth_funcionario")

METRICA_TENTATIVAS = "oficina.auth.tentativas"
MENSAGEM_NAO_AUTORIZADO = "E-mail ou senha inválidos"
MENSAGEM_CORPO_INVALIDO = 'Envie um JSON no formato {"email": "...", "senha": "..."}'
TAMANHO_MAXIMO = 255


@lru_cache(maxsize=1)
def _hash_sem_correspondencia() -> bytes:
    # hash de um valor aleatório que ninguém conhece, gerado uma vez por container: é
    # verificado quando o e-mail não existe, para igualar o tempo de resposta.
    return bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt())


def _senha_confere(senha: str, senha_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(senha.encode("utf-8"), senha_hash)
    except ValueError:
        # senha acima de 72 bytes (limite do bcrypt) ou hash corrompido no banco
        return False


def _normalizar_email(email: str) -> str:
    # mesmo critério da API ao cadastrar (pydantic EmailStr): domínio em minúsculas
    local, _, dominio = email.strip().rpartition("@")
    return f"{local}@{dominio.lower()}"


def _registrar(resultado: str, req_id: str | None, status: int) -> None:
    registrar_metrica(METRICA_TENTATIVAS, tags=["tipo:funcionario", f"resultado:{resultado}"])
    logger.info(
        "autenticacao_funcionario",
        extra={"resultado": resultado, "request_id": req_id, "http.status_code": status},
    )


def _credenciais(evento: dict[str, Any]) -> tuple[str, str] | None:
    try:
        corpo = corpo_json(evento)
    except ValueError:
        return None
    email, senha = corpo.get("email"), corpo.get("senha")
    if not isinstance(email, str) or not isinstance(senha, str):
        return None
    if "@" not in email or not senha or len(email) > TAMANHO_MAXIMO or len(senha) > TAMANHO_MAXIMO:
        return None
    return _normalizar_email(email), senha


def handler(evento: dict[str, Any], _contexto: Any = None) -> dict[str, Any]:
    req_id = request_id(evento)

    credenciais = _credenciais(evento)
    if credenciais is None:
        _registrar("corpo_invalido", req_id, 400)
        return resposta(400, {"detail": MENSAGEM_CORPO_INVALIDO})
    email, senha = credenciais

    try:
        usuario = repositorio.buscar_usuario_por_email(email)
    except Exception:
        logger.exception("falha_consulta_usuario", extra={"request_id": req_id})
        _registrar("erro", req_id, 503)
        return resposta(503, {"detail": "Serviço de autenticação indisponível"})

    hash_para_verificar = (
        usuario.senha_hash.encode("utf-8") if usuario else _hash_sem_correspondencia()
    )
    senha_valida = _senha_confere(senha, hash_para_verificar)

    if usuario is None:
        resultado = "nao_encontrado"
    elif not usuario.ativo:
        resultado = "inativo"
    elif not senha_valida:
        resultado = "senha_invalida"
    elif usuario.perfil not in tokens.PERFIS_FUNCIONARIO:
        resultado = "perfil_desconhecido"
    else:
        resultado = "sucesso"

    if resultado != "sucesso":
        _registrar(resultado, req_id, 401)
        return resposta(401, {"detail": MENSAGEM_NAO_AUTORIZADO})

    expiracao = int(os.environ.get("JWT_EXPIRACAO_MINUTOS", "60"))
    token = tokens.emitir_token_funcionario(usuario.id, usuario.perfil, segredo_jwt(), expiracao)
    _registrar("sucesso", req_id, 200)
    return resposta(
        200,
        {"access_token": token, "token_type": "bearer", "expires_in": expiracao * 60},
    )
