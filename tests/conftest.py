import json

import pytest

from comum import configuracao

SEGREDO = "segredo-de-teste-com-tamanho-suficiente-32b"

# a fixture abaixo substitui configuracao.parametro; o original fica aqui para o teste dele
PARAMETRO_ORIGINAL = configuracao.parametro


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_PARAM", "/oficina/teste/auth/jwt_secret")
    monkeypatch.setenv("DB_PARAM_PREFIX", "/oficina/teste/db")
    monkeypatch.setenv("JWT_EXPIRACAO_MINUTOS", "60")
    monkeypatch.delenv("EMAIL_REMETENTE", raising=False)
    monkeypatch.delenv("EMAILS_TOPIC_ARN", raising=False)
    monkeypatch.setattr(configuracao, "parametro", lambda nome: SEGREDO)


def evento_http(corpo=None, headers=None, base64=False):
    evento = {
        "version": "2.0",
        "headers": headers or {},
        "requestContext": {"requestId": "req-123"},
        "isBase64Encoded": base64,
    }
    if corpo is not None:
        evento["body"] = corpo if isinstance(corpo, str) else json.dumps(corpo)
    return evento
