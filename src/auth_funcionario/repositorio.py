"""Consulta do funcionário (tabela usuarios) no PostgreSQL (RDS) do ambiente.

A tabela pertence à API (oficina-app): ela cadastra os funcionários e grava o hash
bcrypt da senha. Esta Function só lê.
"""

from dataclasses import dataclass

from comum import banco

CONSULTA_USUARIO = "SELECT id, senha_hash, perfil, ativo FROM usuarios WHERE email = :email"


@dataclass(frozen=True)
class UsuarioEncontrado:
    id: int
    senha_hash: str
    perfil: str
    ativo: bool


def buscar_usuario_por_email(email: str) -> UsuarioEncontrado | None:
    linhas = banco.consultar(CONSULTA_USUARIO, email=email)
    if not linhas:
        return None
    usuario_id, senha_hash, perfil, ativo = linhas[0]
    return UsuarioEncontrado(
        id=int(usuario_id), senha_hash=str(senha_hash), perfil=str(perfil), ativo=bool(ativo)
    )
