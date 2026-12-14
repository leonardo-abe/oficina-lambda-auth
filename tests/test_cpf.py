import pytest

from comum import cpf


@pytest.mark.parametrize(
    "valor",
    ["529.982.247-25", "52998224725", " 529 982 247 25 ", "111.444.777-35"],
)
def test_cpf_valido(valor):
    assert cpf.eh_valido(valor)


@pytest.mark.parametrize(
    "valor",
    [
        "",
        "123",
        "529.982.247-26",  # segundo dígito errado
        "529.982.247-15",  # primeiro dígito errado
        "111.111.111-11",  # dígitos repetidos
        "000.000.000-00",
        "5299822472",  # 10 dígitos
        "529982247251",  # 12 dígitos
        "11.222.333/0001-81",  # CNPJ não autentica
    ],
)
def test_cpf_invalido(valor):
    assert not cpf.eh_valido(valor)


def test_normalizar_mantem_so_digitos():
    assert cpf.normalizar("529.982.247-25") == "52998224725"
