from datetime import UTC, datetime, timedelta

import jwt

from authorizer import handler as authorizer
from conftest import SEGREDO, evento_http


def _token(perfil="CLIENTE", minutos=5, segredo=SEGREDO):
    payload = {"sub": "7", "perfil": perfil, "exp": datetime.now(UTC) + timedelta(minutes=minutos)}
    return jwt.encode(payload, segredo, algorithm="HS256")


def test_autoriza_token_valido_e_repassa_contexto():
    evento = evento_http(headers={"authorization": f"Bearer {_token('ATENDENTE')}"})

    resposta = authorizer.handler(evento)

    assert resposta == {"isAuthorized": True, "context": {"sub": "7", "perfil": "ATENDENTE"}}


def test_cabecalho_com_maiuscula():
    evento = evento_http(headers={"Authorization": f"Bearer {_token()}"})

    assert authorizer.handler(evento)["isAuthorized"] is True


def test_nega_sem_token():
    assert authorizer.handler(evento_http()) == {"isAuthorized": False}


def test_nega_token_expirado():
    evento = evento_http(headers={"authorization": f"Bearer {_token(minutos=-1)}"})

    assert authorizer.handler(evento) == {"isAuthorized": False}


def test_nega_token_assinado_com_outro_segredo():
    token = _token(segredo="segredo-de-outra-aplicacao-com-32-bytes")
    evento = evento_http(headers={"authorization": f"Bearer {token}"})

    assert authorizer.handler(evento) == {"isAuthorized": False}


def test_evento_sem_headers():
    assert authorizer.handler({"requestContext": {}}) == {"isAuthorized": False}
