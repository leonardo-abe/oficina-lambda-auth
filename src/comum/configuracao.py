"""Leitura de configuração sensível do SSM Parameter Store, uma vez por container.

Os segredos (senha do banco, segredo do JWT) não ficam em variável de ambiente da
Function: ela lê os parâmetros SecureString no primeiro uso e guarda em memória.
"""

import os
from functools import lru_cache


def _cliente_ssm():  # pragma: no cover - substituído nos testes
    import boto3

    return boto3.client("ssm")


@lru_cache(maxsize=8)
def parametros_por_caminho(caminho: str) -> dict[str, str]:
    """{'host': ..., 'password': ...} para os parâmetros diretamente sob o caminho."""
    ssm = _cliente_ssm()
    valores: dict[str, str] = {}
    paginador = ssm.get_paginator("get_parameters_by_path")
    for pagina in paginador.paginate(Path=caminho, WithDecryption=True):
        for parametro in pagina["Parameters"]:
            valores[parametro["Name"].rsplit("/", 1)[-1]] = parametro["Value"]
    return valores


@lru_cache(maxsize=8)
def parametro(nome: str) -> str:
    resposta = _cliente_ssm().get_parameter(Name=nome, WithDecryption=True)
    return resposta["Parameter"]["Value"]


def segredo_jwt() -> str:
    return parametro(os.environ["JWT_SECRET_PARAM"])
