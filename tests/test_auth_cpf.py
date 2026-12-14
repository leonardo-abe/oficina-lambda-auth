import base64
import json

import jwt
import pytest

from auth_cpf import handler as auth
from auth_cpf.repositorio import ClienteEncontrado
from conftest import SEGREDO, evento_http

CPF_VALIDO = "529.982.247-25"


@pytest.fixture
def banco(monkeypatch):
    """Substitui a consulta ao RDS e guarda o documento consultado."""
    estado = {"cliente": None, "consultado": None, "erro": None}

    def buscar(documento):
        estado["consultado"] = documento
        if estado["erro"]:
            raise estado["erro"]
        return estado["cliente"]

    monkeypatch.setattr(auth.repositorio, "buscar_cliente_por_documento", buscar)
    return estado


def _corpo(resposta):
    return json.loads(resposta["body"])


def test_cliente_ativo_recebe_token_de_cliente(banco):
    banco["cliente"] = ClienteEncontrado(id=7, ativo=True)

    resposta = auth.handler(evento_http({"cpf": CPF_VALIDO}))

    assert resposta["statusCode"] == 200
    corpo = _corpo(resposta)
    claims = jwt.decode(corpo["access_token"], SEGREDO, algorithms=["HS256"])
    assert claims["sub"] == "7"
    assert claims["perfil"] == "CLIENTE"
    assert corpo["token_type"] == "bearer"
    assert corpo["expires_in"] == 3600
    assert banco["consultado"] == "52998224725"  # banco guarda só dígitos
    assert resposta["headers"]["Cache-Control"] == "no-store"


def test_aceita_corpo_em_base64(banco):
    banco["cliente"] = ClienteEncontrado(id=7, ativo=True)
    corpo = base64.b64encode(json.dumps({"cpf": CPF_VALIDO}).encode()).decode()

    resposta = auth.handler(evento_http(corpo, base64=True))

    assert resposta["statusCode"] == 200


@pytest.mark.parametrize(
    "cliente", [None, ClienteEncontrado(id=7, ativo=False)], ids=["inexistente", "inativo"]
)
def test_inexistente_e_inativo_recebem_a_mesma_resposta(banco, cliente):
    banco["cliente"] = cliente

    resposta = auth.handler(evento_http({"cpf": CPF_VALIDO}))

    assert resposta["statusCode"] == 401
    assert _corpo(resposta) == {"detail": "CPF não autorizado"}


@pytest.mark.parametrize(
    "corpo", [{"cpf": "123.456.789-00"}, {"cpf": 52998224725}, {}, {"documento": CPF_VALIDO}]
)
def test_cpf_invalido_retorna_400_sem_consultar_o_banco(banco, corpo):
    resposta = auth.handler(evento_http(corpo))

    assert resposta["statusCode"] == 400
    assert banco["consultado"] is None


@pytest.mark.parametrize("corpo", ["nao-e-json", "[1, 2]"])
def test_corpo_invalido_retorna_400(banco, corpo):
    resposta = auth.handler(evento_http(corpo))

    assert resposta["statusCode"] == 400
    assert banco["consultado"] is None


def test_sem_corpo_retorna_400(banco):
    assert auth.handler(evento_http())["statusCode"] == 400


def test_falha_no_banco_retorna_503(banco):
    banco["erro"] = OSError("timeout")

    resposta = auth.handler(evento_http({"cpf": CPF_VALIDO}))

    assert resposta["statusCode"] == 503
