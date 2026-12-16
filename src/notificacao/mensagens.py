"""Texto dos e-mails enviados ao cliente para cada evento publicado pela API."""

from dataclasses import dataclass
from typing import Any

ORCAMENTO_GERADO = "ORCAMENTO_GERADO"
STATUS_ALTERADO = "STATUS_ALTERADO"

DESCRICAO_STATUS = {
    "RECEBIDA": "recebida pela oficina",
    "EM_DIAGNOSTICO": "em diagnóstico",
    "AGUARDANDO_APROVACAO": "aguardando a sua aprovação do orçamento",
    "EM_EXECUCAO": "em execução",
    "FINALIZADA": "finalizada e pronta para retirada",
    "ENTREGUE": "entregue",
    "REPROVADA": "com orçamento reprovado",
    "CANCELADA": "cancelada",
}


@dataclass(frozen=True)
class Email:
    destinatario: str
    assunto: str
    corpo: str


class EventoInvalidoError(ValueError):
    """Mensagem do SNS fora do contrato publicado pela API."""


def _linhas_orcamento(ordem: dict[str, Any]) -> list[str]:
    linhas = [f"- {item['nome']}: R$ {item['valor']}" for item in ordem.get("itens_servico", [])]
    linhas += [
        f"- {item['nome']} (x{item['quantidade']}): R$ {item['valor_total']}"
        for item in ordem.get("itens_peca", [])
    ]
    return linhas


def montar_email(evento: dict[str, Any]) -> Email:
    try:
        tipo = evento["tipo"]
        ordem = evento["ordem"]
        cliente = evento["cliente"]
        numero = ordem["id"]
        nome = cliente["nome"]
        destinatario = cliente["email"]
    except (KeyError, TypeError) as erro:
        raise EventoInvalidoError(f"campo ausente: {erro}") from erro

    if tipo == ORCAMENTO_GERADO:
        corpo = "\n".join(
            [
                f"Olá, {nome}!",
                "",
                f"O orçamento da sua Ordem de Serviço nº {numero} está pronto:",
                "",
                *_linhas_orcamento(ordem),
                "",
                f"Total: R$ {ordem.get('total')}",
                "",
                "Acesse a área do cliente para aprovar ou reprovar o orçamento.",
            ]
        )
        return Email(destinatario, f"Orçamento da OS nº {numero} disponível", corpo)

    if tipo == STATUS_ALTERADO:
        status = ordem.get("status", "")
        descricao = DESCRICAO_STATUS.get(status, status.lower())
        corpo = "\n".join(
            [
                f"Olá, {nome}!",
                "",
                f"Sua Ordem de Serviço nº {numero} está {descricao}.",
                "",
                "Acompanhe o andamento pela área do cliente.",
            ]
        )
        return Email(destinatario, f"OS nº {numero}: {descricao}", corpo)

    raise EventoInvalidoError(f"tipo de evento desconhecido: {tipo}")
