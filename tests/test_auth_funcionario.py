import json

import bcrypt
import jwt
import pytest

from auth_funcionario import handler as auth
from auth_funcionario.repositorio import UsuarioEncontrado
from conftest import SEGREDO, evento_http

SENHA = "senha-do-admin"
# custo baixo só para o teste ficar rápido; o hash real vem do banco com o custo da API
HASH = bcrypt.hashpw(SENHA.encode(), bcrypt.gensalt(rounds=4)).decode()


def _usuario(**alteracoes):
    dados = {"id": 3, "senha_hash": HASH, "perfil": "ADMIN", "ativo": True}
    dados.update(alteracoes)
    return UsuarioEncontrado(**dados)


@pytest.fixture
def banco(monkeypatch):
    estado = {"usuario": None, "consultado": None, "erro": None}

    def buscar(email):
        estado["consultado"] = email
        if estado["erro"]:
            raise estado["erro"]
        return estado["usuario"]

    monkeypatch.setattr(auth.repositorio, "buscar_usuario_por_email", buscar)
    return estado


@pytest.fixture
def metricas(monkeypatch):
    registradas = []
    monkeypatch.setattr(auth, "registrar_metrica", lambda nome, tags: registradas.append(tags))
    return registradas


def _login(email="admin@oficina.com", senha=SENHA):
    return auth.handler(evento_http({"email": email, "senha": senha}))


def _corpo(resposta):
    return json.loads(resposta["body"])


@pytest.mark.parametrize("perfil", ["ADMIN", "ATENDENTE", "MECANICO"])
def test_funcionario_ativo_recebe_token_com_o_proprio_perfil(banco, metricas, perfil):
    banco["usuario"] = _usuario(perfil=perfil)

    resposta = _login()

    assert resposta["statusCode"] == 200
    corpo = _corpo(resposta)
    claims = jwt.decode(corpo["access_token"], SEGREDO, algorithms=["HS256"])
    assert claims["sub"] == "3"
    assert claims["perfil"] == perfil
    assert corpo["token_type"] == "bearer"
    assert corpo["expires_in"] == 3600
    assert resposta["headers"]["Cache-Control"] == "no-store"
    assert metricas == [["tipo:funcionario", "resultado:sucesso"]]


def test_dominio_do_email_e_normalizado(banco):
    banco["usuario"] = _usuario()

    _login(email="  Admin@Oficina.COM ")

    assert banco["consultado"] == "Admin@oficina.com"


@pytest.mark.parametrize(
    ("usuario", "senha", "resultado"),
    [
        (None, SENHA, "nao_encontrado"),
        (_usuario(ativo=False), SENHA, "inativo"),
        (_usuario(), "senha-errada", "senha_invalida"),
        (_usuario(perfil="CLIENTE"), SENHA, "perfil_desconhecido"),
        (_usuario(senha_hash="não é um hash bcrypt"), SENHA, "senha_invalida"),
    ],
    ids=["inexistente", "inativo", "senha-errada", "perfil-cliente", "hash-corrompido"],
)
def test_falhas_de_credencial_tem_a_mesma_resposta(banco, metricas, usuario, senha, resultado):
    banco["usuario"] = usuario

    resposta = _login(senha=senha)

    assert resposta["statusCode"] == 401
    assert _corpo(resposta) == {"detail": "E-mail ou senha inválidos"}
    assert metricas == [["tipo:funcionario", f"resultado:{resultado}"]]


def test_email_inexistente_tambem_verifica_um_hash(banco, monkeypatch):
    verificados = []
    original = auth._senha_confere
    monkeypatch.setattr(
        auth, "_senha_confere", lambda senha, h: verificados.append(h) or original(senha, h)
    )

    _login()

    assert verificados == [auth._hash_sem_correspondencia()]


def test_senha_acima_do_limite_do_bcrypt_nao_gera_erro(banco):
    banco["usuario"] = _usuario()

    resposta = _login(senha="é" * 100)  # 200 bytes > 72

    assert resposta["statusCode"] == 401


@pytest.mark.parametrize(
    "corpo",
    [
        "não é json",
        "[1, 2]",
        {"email": "admin@oficina.com"},
        {"senha": SENHA},
        {"email": 123, "senha": SENHA},
        {"email": "sem-arroba", "senha": SENHA},
        {"email": "admin@oficina.com", "senha": ""},
        {"email": "a" * 250 + "@x.com", "senha": SENHA},
    ],
    ids=[
        "texto",
        "lista",
        "sem-senha",
        "sem-email",
        "email-numero",
        "email-invalido",
        "senha-vazia",
        "email-longo",
    ],
)
def test_corpo_invalido_retorna_400_sem_consultar_o_banco(banco, metricas, corpo):
    resposta = auth.handler(evento_http(corpo))

    assert resposta["statusCode"] == 400
    assert banco["consultado"] is None
    assert metricas == [["tipo:funcionario", "resultado:corpo_invalido"]]


def test_falha_no_banco_retorna_503(banco, metricas):
    banco["erro"] = OSError("rede")

    resposta = _login()

    assert resposta["statusCode"] == 503
    assert metricas == [["tipo:funcionario", "resultado:erro"]]
