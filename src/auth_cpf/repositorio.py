"""Consulta do cliente no PostgreSQL (RDS) do ambiente.

A conexão é reaproveitada entre invocações do mesmo container e refeita uma vez se
tiver caído (ex.: container congelado por muito tempo).
"""

import os
import ssl
from dataclasses import dataclass
from pathlib import Path

import pg8000.native

from comum.configuracao import parametros_por_caminho

# Certificados das CAs do RDS, baixados no build (scripts/build.sh): a conexão usa TLS
# com verificação do certificado do servidor (o RDS exige TLS: rds.force_ssl=1).
CA_BUNDLE_PADRAO = Path(__file__).resolve().parent.parent / "rds-ca-bundle.pem"

CONSULTA_CLIENTE = "SELECT id, ativo FROM clientes WHERE documento = :documento"


@dataclass(frozen=True)
class ClienteEncontrado:
    id: int
    ativo: bool


_conexao: pg8000.native.Connection | None = None


def _conectar() -> pg8000.native.Connection:
    cfg = parametros_por_caminho(os.environ["DB_PARAM_PREFIX"])
    contexto_tls = ssl.create_default_context(
        cafile=os.environ.get("DB_CA_BUNDLE", str(CA_BUNDLE_PADRAO))
    )
    return pg8000.native.Connection(
        user=cfg["username"],
        password=cfg["password"],
        host=cfg["host"],
        port=int(cfg["port"]),
        database=cfg["name"],
        ssl_context=contexto_tls,
        timeout=5,
    )


def buscar_cliente_por_documento(documento: str) -> ClienteEncontrado | None:
    global _conexao
    for tentativa in range(2):
        try:
            if _conexao is None:
                _conexao = _conectar()
            linhas = _conexao.run(CONSULTA_CLIENTE, documento=documento)
            break
        except (pg8000.exceptions.InterfaceError, OSError):
            _conexao = None
            if tentativa == 1:
                raise
    if not linhas:
        return None
    cliente_id, ativo = linhas[0]
    return ClienteEncontrado(id=int(cliente_id), ativo=bool(ativo))
