"""Logs JSON e métricas para o Datadog.

Na AWS, a layer do Datadog (datadog_lambda) e a extensão enviam logs, traces e métricas.
Nos testes e localmente a layer não existe: as métricas viram linhas de log.
"""

import json
import logging
import sys
from datetime import UTC, datetime

try:  # pragma: no cover - só existe na Lambda, via layer
    from datadog_lambda.metric import lambda_metric as _lambda_metric
except ImportError:  # pragma: no cover
    _lambda_metric = None

_CAMPOS_PADRAO = set(vars(logging.makeLogRecord({})))


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        dados = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        dados.update(
            {k: v for k, v in vars(record).items() if k not in _CAMPOS_PADRAO and k != "message"}
        )
        if record.exc_info:
            dados["error.kind"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            dados["error.message"] = str(record.exc_info[1])
            dados["error.stack"] = self.formatException(record.exc_info)
        return json.dumps(dados, ensure_ascii=False, default=str)


def configurar_logger(nome: str) -> logging.Logger:
    logger = logging.getLogger(nome)
    if not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


_logger_metricas = configurar_logger("oficina.metricas")


def registrar_metrica(nome: str, valor: float = 1, tags: list[str] | None = None) -> None:
    tags = tags or []
    if _lambda_metric is not None:  # pragma: no cover
        _lambda_metric(nome, valor, tags=tags)
    else:
        _logger_metricas.info("metrica", extra={"metrica": nome, "valor": valor, "tags": tags})
