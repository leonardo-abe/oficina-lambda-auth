"""Assinante do tópico SNS de eventos das Ordens de Serviço.

Para cada evento publicado pela API (orçamento gerado, mudança de status), monta o
e-mail do cliente e o entrega pelo primeiro canal configurado:

1. Amazon SES (EMAIL_REMETENTE): e-mail direto para o endereço do cliente.
2. Tópico SNS de e-mail (EMAILS_TOPIC_ARN): o texto já formatado vai para as caixas
   assinantes do tópico. É o canal usado no AWS Academy, que bloqueia o SES.
3. Nenhum: registra a notificação no log.

Evento fora do contrato é descartado com log de erro (reenviar não resolveria). Falha
no envio relança a exceção: o SNS tenta de novo e a falha aparece na métrica.
"""

import json
import os
import unicodedata
from typing import Any

from comum.observabilidade import configurar_logger, registrar_metrica
from notificacao.mensagens import Email, EventoInvalidoError, montar_email

logger = configurar_logger("oficina.notificacao")

METRICA_NOTIFICACOES = "oficina.notificacao.enviadas"

# o assunto de uma mensagem SNS aceita só ASCII e no máximo 100 caracteres
_LIMITE_ASSUNTO_SNS = 100


def _cliente_ses():  # pragma: no cover - substituído nos testes
    import boto3

    return boto3.client("ses")


def _cliente_sns():  # pragma: no cover - substituído nos testes
    import boto3

    return boto3.client("sns")


def _assunto_ascii(assunto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", assunto).encode("ascii", "ignore").decode()
    return sem_acento[:_LIMITE_ASSUNTO_SNS]


def _enviar_ses(email: Email, remetente: str) -> None:
    _cliente_ses().send_email(
        Source=remetente,
        Destination={"ToAddresses": [email.destinatario]},
        Message={
            "Subject": {"Data": email.assunto, "Charset": "UTF-8"},
            "Body": {"Text": {"Data": email.corpo, "Charset": "UTF-8"}},
        },
    )


def _enviar_sns(email: Email, topico_arn: str) -> None:
    _cliente_sns().publish(
        TopicArn=topico_arn,
        Subject=_assunto_ascii(email.assunto),
        Message=f"Para: {email.destinatario}\n\n{email.corpo}",
    )


def _processar(registro: dict[str, Any], remetente: str, topico_emails: str) -> None:
    evento = json.loads(registro["Sns"]["Message"])
    tipo = evento.get("tipo", "desconhecido")
    contexto = {"tipo": tipo, "request_id": evento.get("request_id")}

    try:
        email = montar_email(evento)
    except EventoInvalidoError as erro:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:descartada"])
        logger.exception("evento_invalido", extra={**contexto, "motivo": str(erro)})
        return

    if remetente:
        canal = "ses"
    elif topico_emails:
        canal = "sns"
    else:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[f"tipo:{tipo}", "resultado:log"])
        logger.info("notificacao_registrada", extra={**contexto, "assunto": email.assunto})
        return

    tags = [f"tipo:{tipo}", f"canal:{canal}"]
    try:
        if canal == "ses":
            _enviar_ses(email, remetente)
        else:
            _enviar_sns(email, topico_emails)
    except Exception:
        registrar_metrica(METRICA_NOTIFICACOES, tags=[*tags, "resultado:falha"])
        logger.exception("falha_envio_email", extra={**contexto, "canal": canal})
        raise

    registrar_metrica(METRICA_NOTIFICACOES, tags=[*tags, "resultado:enviada"])
    logger.info("notificacao_enviada", extra={**contexto, "canal": canal, "assunto": email.assunto})


def handler(evento: dict[str, Any], _contexto: Any = None) -> dict[str, int]:
    remetente = os.environ.get("EMAIL_REMETENTE", "")
    topico_emails = os.environ.get("EMAILS_TOPIC_ARN", "")
    registros = evento.get("Records", [])
    for registro in registros:
        _processar(registro, remetente, topico_emails)
    return {"processadas": len(registros)}
