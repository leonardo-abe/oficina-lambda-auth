import json
import logging

from comum import configuracao, observabilidade
from comum.observabilidade import JsonFormatter, configurar_logger
from conftest import PARAMETRO_ORIGINAL


def test_log_json_com_extras_e_erro():
    formatter = JsonFormatter()
    try:
        raise ValueError("falhou")
    except ValueError:
        import sys

        registro = logging.makeLogRecord(
            {
                "msg": "evento",
                "levelname": "ERROR",
                "name": "teste",
                "request_id": "r1",
                "exc_info": sys.exc_info(),
            }
        )

    dados = json.loads(formatter.format(registro))

    assert dados["message"] == "evento"
    assert dados["request_id"] == "r1"
    assert dados["error.kind"] == "ValueError"
    assert "falhou" in dados["error.stack"]


def test_configurar_logger_nao_duplica_handler():
    logger = configurar_logger("teste.unico")
    configurar_logger("teste.unico")

    assert len(logger.handlers) == 1


def test_metrica_sem_layer_vai_para_o_log(monkeypatch):
    registros = []
    monkeypatch.setattr(
        observabilidade._logger_metricas, "info", lambda msg, extra: registros.append(extra)
    )

    observabilidade.registrar_metrica("oficina.teste", tags=["a:b"])

    assert registros == [{"metrica": "oficina.teste", "valor": 1, "tags": ["a:b"]}]


class SsmFalso:
    def __init__(self):
        self.chamadas = 0

    def get_paginator(self, _nome):
        ssm = self

        class Paginador:
            def paginate(self, **kwargs):
                ssm.chamadas += 1
                assert kwargs["WithDecryption"] is True
                return [
                    {"Parameters": [{"Name": f"{kwargs['Path']}/host", "Value": "db"}]},
                    {"Parameters": [{"Name": f"{kwargs['Path']}/password", "Value": "s"}]},
                ]

        return Paginador()

    def get_parameter(self, Name, WithDecryption):  # noqa: N803 - assinatura do boto3
        return {"Parameter": {"Value": f"valor:{Name}"}}


def test_parametros_por_caminho_le_uma_vez(monkeypatch):
    ssm = SsmFalso()
    monkeypatch.setattr(configuracao, "_cliente_ssm", lambda: ssm)
    configuracao.parametros_por_caminho.cache_clear()

    assert configuracao.parametros_por_caminho("/oficina/x/db") == {"host": "db", "password": "s"}
    configuracao.parametros_por_caminho("/oficina/x/db")
    assert ssm.chamadas == 1


def test_segredo_jwt_vem_do_parametro_configurado(monkeypatch):
    monkeypatch.setattr(configuracao, "_cliente_ssm", lambda: SsmFalso())
    monkeypatch.setattr(configuracao, "parametro", PARAMETRO_ORIGINAL)
    monkeypatch.setenv("JWT_SECRET_PARAM", "/oficina/x/auth/jwt_secret")
    PARAMETRO_ORIGINAL.cache_clear()

    assert configuracao.segredo_jwt() == "valor:/oficina/x/auth/jwt_secret"
