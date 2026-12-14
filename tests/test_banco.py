import pg8000
import pytest

from auth_cpf import repositorio
from auth_funcionario import repositorio as repositorio_funcionario
from comum import banco


class ConexaoFalsa:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.consultas = []

    def run(self, sql, **params):
        self.consultas.append((sql, params))
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


@pytest.fixture
def conexoes(monkeypatch):
    criadas = []
    fila = []

    def conectar():
        conexao = fila.pop(0)
        criadas.append(conexao)
        return conexao

    monkeypatch.setattr(banco, "_conexao", None)
    monkeypatch.setattr(banco, "_conectar", conectar)
    return fila, criadas


def test_encontra_cliente_e_reaproveita_conexao(conexoes):
    fila, criadas = conexoes
    fila.append(ConexaoFalsa([[[7, True]], [[8, False]]]))

    primeiro = repositorio.buscar_cliente_por_documento("52998224725")
    segundo = repositorio.buscar_cliente_por_documento("11144477735")

    assert primeiro == repositorio.ClienteEncontrado(id=7, ativo=True)
    assert segundo == repositorio.ClienteEncontrado(id=8, ativo=False)
    assert len(criadas) == 1
    sql, params = criadas[0].consultas[0]
    assert ":documento" in sql  # parâmetro, nunca concatenação
    assert params == {"documento": "52998224725"}


def test_cliente_inexistente(conexoes):
    fila, _ = conexoes
    fila.append(ConexaoFalsa([[]]))

    assert repositorio.buscar_cliente_por_documento("52998224725") is None


def test_reconecta_uma_vez_se_a_conexao_caiu(conexoes):
    fila, criadas = conexoes
    fila.append(ConexaoFalsa([pg8000.exceptions.InterfaceError("conexão fechada")]))
    fila.append(ConexaoFalsa([[[7, True]]]))

    assert repositorio.buscar_cliente_por_documento("52998224725").id == 7
    assert len(criadas) == 2


def test_desiste_apos_segunda_falha(conexoes):
    fila, _ = conexoes
    fila.append(ConexaoFalsa([OSError("rede")]))
    fila.append(ConexaoFalsa([OSError("rede")]))

    with pytest.raises(OSError):
        repositorio.buscar_cliente_por_documento("52998224725")
    assert banco._conexao is None


def test_conectar_usa_parametros_do_ssm_e_tls(monkeypatch, tmp_path):
    capturado = {}
    bundle = tmp_path / "ca.pem"
    bundle.write_text("")
    monkeypatch.setenv("DB_CA_BUNDLE", str(bundle))
    monkeypatch.setattr(
        banco,
        "parametros_por_caminho",
        lambda caminho: {
            "host": "db.local",
            "port": "5432",
            "name": "oficina",
            "username": "oficina",
            "password": "senha",
        },
    )
    monkeypatch.setattr(banco.ssl, "create_default_context", lambda cafile: f"ctx:{cafile}")
    monkeypatch.setattr(
        banco.pg8000.native, "Connection", lambda **kwargs: capturado.update(kwargs) or "conn"
    )

    assert banco._conectar() == "conn"
    assert capturado["host"] == "db.local"
    assert capturado["port"] == 5432
    assert capturado["ssl_context"] == f"ctx:{bundle}"


def test_encontra_funcionario(conexoes):
    fila, criadas = conexoes
    fila.append(ConexaoFalsa([[[3, "$2b$hash", "ADMIN", True]]]))

    usuario = repositorio_funcionario.buscar_usuario_por_email("admin@oficina.com")

    assert usuario == repositorio_funcionario.UsuarioEncontrado(
        id=3, senha_hash="$2b$hash", perfil="ADMIN", ativo=True
    )
    sql, params = criadas[0].consultas[0]
    assert ":email" in sql  # parâmetro, nunca concatenação
    assert params == {"email": "admin@oficina.com"}


def test_funcionario_inexistente(conexoes):
    fila, _ = conexoes
    fila.append(ConexaoFalsa([[]]))

    assert repositorio_funcionario.buscar_usuario_por_email("x@y.com") is None
