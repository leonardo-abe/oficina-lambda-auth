"""Acesso ao PostgreSQL (RDS) do ambiente, compartilhado pelas Functions de login.

A conexão é reaproveitada entre invocações do mesmo container e refeita uma vez se
tiver caído (ex.: container congelado por muito tempo). As Functions só leem: as
tabelas pertencem à API (oficina-app), que cria e migra o esquema.
"""

import os
import ssl
from pathlib import Path
from typing import Any

import pg8000.native

from comum.configuracao import parametros_por_caminho

# Certificados das CAs do RDS, baixados no build (scripts/build.sh) para a raiz do pacote
# de cada Function: a conexão usa TLS verificando o certificado do servidor (o RDS exige
# TLS: rds.force_ssl=1).
CA_BUNDLE_PADRAO = Path(__file__).resolve().parent.parent / "rds-ca-bundle.pem"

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


def consultar(sql: str, **parametros: Any) -> list[list[Any]]:
    """Executa a consulta com parâmetros nomeados (:nome), nunca por concatenação."""
    global _conexao
    for tentativa in range(2):
        try:
            if _conexao is None:
                _conexao = _conectar()
            return _conexao.run(sql, **parametros)
        except (pg8000.exceptions.InterfaceError, OSError):
            _conexao = None
            if tentativa == 1:
                raise
    raise AssertionError("inalcançável")  # pragma: no cover
