"""Consulta do cliente no PostgreSQL (RDS) do ambiente."""

from dataclasses import dataclass

from comum import banco

CONSULTA_CLIENTE = "SELECT id, ativo FROM clientes WHERE documento = :documento"


@dataclass(frozen=True)
class ClienteEncontrado:
    id: int
    ativo: bool


def buscar_cliente_por_documento(documento: str) -> ClienteEncontrado | None:
    linhas = banco.consultar(CONSULTA_CLIENTE, documento=documento)
    if not linhas:
        return None
    cliente_id, ativo = linhas[0]
    return ClienteEncontrado(id=int(cliente_id), ativo=bool(ativo))
