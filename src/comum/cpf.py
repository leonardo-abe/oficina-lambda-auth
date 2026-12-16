"""Validação de CPF (formato e dígitos verificadores)."""


def normalizar(valor: str) -> str:
    """Mantém só os dígitos: aceita '123.456.789-09' ou '12345678909'."""
    return "".join(c for c in valor if c.isdigit())


def _digito(numeros: str) -> int:
    peso_inicial = len(numeros) + 1
    soma = sum(int(d) * peso for d, peso in zip(numeros, range(peso_inicial, 1, -1), strict=True))
    resto = (soma * 10) % 11
    return 0 if resto == 10 else resto


def eh_valido(valor: str) -> bool:
    """CPF com 11 dígitos, não repetidos (ex.: 111.111.111-11) e dígitos verificadores corretos."""
    numeros = normalizar(valor)
    if len(numeros) != 11 or numeros == numeros[0] * 11:
        return False
    return _digito(numeros[:9]) == int(numeros[9]) and _digito(numeros[:10]) == int(numeros[10])
