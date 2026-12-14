"""Assinante do tópico SNS de eventos das Ordens de Serviço.

Para cada evento publicado pela API (orçamento gerado, mudança de status), monta o
e-mail do cliente e envia pelo Amazon SES. Sem remetente configurado (EMAIL_REMETENTE
vazio), registra a notificação no log em vez de enviar.

Evento fora do contrato é descartado com log de erro (reenviar não resolveria). Falha
no envio relança a exceção: o SNS tenta de novo e a falha aparece na métrica.
"""

import json
import os
from typing import Any

from comum.observabilidade import configurar_logger, registrar_metrica
from notificacao.mensagens import Email, EventoInvalidoError, montar_email

logger = configurar_logger("oficina.notificacao")

METRICA_NOTIFICACOES = "oficina.notificacao.enviadas"


def _cliente_ses():  # pragma: no cover - substituído nos testes
    import boto3

    return boto3.client("ses")


def _enviar(email: Email, remetente: str) -> None:
    _cliente_ses().send_email(
        Source=remetente,
        Destination={"ToAddresses": [email.destinatario]},
        Message={
            "Subject": {"Data": email.assunto, "Charset": "UTF-8"},
            "Body": {"Text": {"Data": email.corpo, "Charset": "UTF-8"}},
        },
    )


def _processar(registro: dict[str, Any], remetente: str) -> None:
    evento = json.loads(registro["Sns"]["Message"])
    tipo = evento.get("tipo", "desconhecido")
    contexto = {"tipo": tipo, "request_id": evento.get("request_id")}

    try:
        email = montar_email(evento)
    except EventoInvalidoError as erro:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:descartada"])
        logger.exception("evento_invalido", extra={**contexto, "motivo": str(erro)})
        return

    if not remetente:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:log"])
        logger.info("notificacao_registrada", extra={**contexto, "assunto": email.assunto})
        return

    try:
        _enviar(email, remetente)
    except Exception:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:falha"])
        logger.exception("falha_envio_email", extra=contexto)
        raise

    registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:enviada"])
    logger.info("notificacao_enviada", extra={**contexto, "assunto": email.assunto})


def handler(evento: dict[str, Any], _contexto: Any = None) -> dict[str, int]:
    remetente = os.environ.get("EMAIL_REMETENTE", "")
    registros = evento.get("Records", [])
    for registro in registros:
        _processar(registro, remetente)
    return {"processadas": len(registros)}
