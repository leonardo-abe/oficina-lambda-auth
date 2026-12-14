from datetime import UTC, datetime, timedelta

import jwt
import pytest

from comum import tokens
from conftest import SEGREDO


def test_token_de_cliente_tem_o_contrato_da_api():
    agora = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    token = tokens.emitir_token_cliente(42, SEGREDO, 60, agora=agora)

    claims = jwt.decode(token, SEGREDO, algorithms=["HS256"], options={"verify_exp": False})
    assert claims["sub"] == "42"
    assert claims["perfil"] == "CLIENTE"
    assert claims["exp"] - claims["iat"] == 3600


def test_validar_token_aceita_token_valido_de_qualquer_perfil():
    for perfil in ("CLIENTE", "ADMIN", "ATENDENTE", "MECANICO"):
        token = jwt.encode(
            {"sub": "1", "perfil": perfil, "exp": datetime.now(UTC) + timedelta(minutes=5)},
            SEGREDO,
            algorithm="HS256",
        )
        assert tokens.validar_token(token, SEGREDO)["perfil"] == perfil


@pytest.mark.parametrize(
    ("payload", "segredo"),
    [
        (
            {"sub": "1", "perfil": "CLIENTE", "exp": datetime.now(UTC) - timedelta(minutes=1)},
            SEGREDO,
        ),
        (
            {"sub": "1", "perfil": "CLIENTE", "exp": datetime.now(UTC) + timedelta(minutes=5)},
            "outro-segredo-de-32-bytes-ou-mais!!",
        ),
        ({"sub": "1", "exp": datetime.now(UTC) + timedelta(minutes=5)}, SEGREDO),
        ({"perfil": "CLIENTE", "exp": datetime.now(UTC) + timedelta(minutes=5)}, SEGREDO),
        ({"sub": "1", "perfil": "CLIENTE"}, SEGREDO),
        ({"sub": "1", "perfil": 7, "exp": datetime.now(UTC) + timedelta(minutes=5)}, SEGREDO),
    ],
    ids=["expirado", "assinatura", "sem-perfil", "sem-sub", "sem-exp", "perfil-nao-texto"],
)
def test_validar_token_recusa(payload, segredo):
    token = jwt.encode(payload, segredo, algorithm="HS256")
    with pytest.raises(tokens.TokenInvalidoError):
        tokens.validar_token(token, SEGREDO)


def test_validar_token_recusa_lixo():
    with pytest.raises(tokens.TokenInvalidoError):
        tokens.validar_token("nao.e.um.jwt", SEGREDO)


def test_validar_token_recusa_algoritmo_none():
    token = jwt.encode({"sub": "1", "perfil": "ADMIN", "exp": 9999999999}, None, algorithm="none")
    with pytest.raises(tokens.TokenInvalidoError):
        tokens.validar_token(token, SEGREDO)


@pytest.mark.parametrize(
    "cabecalho", [None, "", "Basic abc", "Bearer", "Bearer   ", "tokenSemTipo"]
)
def test_extrair_bearer_recusa(cabecalho):
    with pytest.raises(tokens.TokenInvalidoError):
        tokens.extrair_bearer(cabecalho)


def test_extrair_bearer_aceita_maiusculas_e_minusculas():
    assert tokens.extrair_bearer("bearer abc.def.ghi") == "abc.def.ghi"
    assert tokens.extrair_bearer("Bearer abc.def.ghi") == "abc.def.ghi"


def test_token_de_funcionario_leva_o_perfil_do_usuario():
    token = tokens.emitir_token_funcionario(5, "MECANICO", SEGREDO, 30)

    claims = tokens.validar_token(token, SEGREDO)
    assert claims["sub"] == "5"
    assert claims["perfil"] == "MECANICO"


def test_token_de_funcionario_recusa_perfil_desconhecido():
    with pytest.raises(ValueError):
        tokens.emitir_token_funcionario(5, "CLIENTE", SEGREDO, 30)
