"""Helpers para eventos do API Gateway HTTP API (payload 2.0)."""

import base64
import json
from typing import Any


def resposta(status: int, corpo: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(corpo, ensure_ascii=False),
    }


def corpo_json(evento: dict[str, Any]) -> dict[str, Any]:
    """Corpo da requisição como dict; {} se ausente. ValueError se não for um objeto JSON."""
    bruto = evento.get("body") or ""
    if evento.get("isBase64Encoded"):
        bruto = base64.b64decode(bruto).decode("utf-8")
    if not bruto:
        return {}
    dados = json.loads(bruto)
    if not isinstance(dados, dict):
        raise ValueError("o corpo deve ser um objeto JSON")
    return dados


def request_id(evento: dict[str, Any]) -> str | None:
    return (evento.get("requestContext") or {}).get("requestId")
