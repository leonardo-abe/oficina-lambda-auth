import json

import pytest

from notificacao import handler as notificacao
from notificacao.mensagens import EventoInvalidoError, montar_email


def _evento_api(tipo="ORCAMENTO_GERADO", status="AGUARDANDO_APROVACAO"):
    return {
        "tipo": tipo,
        "request_id": "req-1",
        "ordem": {
            "id": 15,
            "status": status,
            "total": "350.00",
            "itens_servico": [{"nome": "Troca de óleo", "valor": "150.00"}],
            "itens_peca": [{"nome": "Filtro", "quantidade": 2, "valor_total": "200.00"}],
        },
        "cliente": {"nome": "Maria", "email": "maria@exemplo.com"},
    }


def _sns(*eventos):
    return {"Records": [{"Sns": {"Message": json.dumps(e)}} for e in eventos]}


@pytest.fixture
def ses(monkeypatch):
    enviados = []

    class SesFalso:
        def send_email(self, **kwargs):
            enviados.append(kwargs)

    monkeypatch.setattr(notificacao, "_cliente_ses", lambda: SesFalso())
    return enviados


def test_email_de_orcamento_lista_itens_e_total():
    email = montar_email(_evento_api())

    assert email.destinatario == "maria@exemplo.com"
    assert "nº 15" in email.assunto
    assert "Troca de óleo: R$ 150.00" in email.corpo
    assert "Filtro (x2): R$ 200.00" in email.corpo
    assert "Total: R$ 350.00" in email.corpo


@pytest.mark.parametrize(
    ("status", "trecho"),
    [
        ("EM_EXECUCAO", "em execução"),
        ("FINALIZADA", "pronta para retirada"),
        ("NOVO_STATUS", "novo_status"),
    ],
)
def test_email_de_mudanca_de_status(status, trecho):
    email = montar_email(_evento_api("STATUS_ALTERADO", status))

    assert trecho in email.corpo
    assert trecho in email.assunto


@pytest.mark.parametrize(
    "evento",
    [
        {"tipo": "ORCAMENTO_GERADO"},
        {**_evento_api(), "tipo": "OUTRO"},
        {**_evento_api(), "cliente": None},
    ],
)
def test_evento_fora_do_contrato(evento):
    with pytest.raises(EventoInvalidoError):
        montar_email(evento)


def test_envia_pelo_ses_quando_ha_remetente(monkeypatch, ses):
    monkeypatch.setenv("EMAIL_REMETENTE", "oficina@exemplo.com")

    resultado = notificacao.handler(
        _sns(_evento_api(), _evento_api("STATUS_ALTERADO", "EM_EXECUCAO"))
    )

    assert resultado == {"processadas": 2}
    assert len(ses) == 2
    assert ses[0]["Source"] == "oficina@exemplo.com"
    assert ses[0]["Destination"] == {"ToAddresses": ["maria@exemplo.com"]}


@pytest.fixture
def sns_emails(monkeypatch):
    publicados = []

    class SnsFalso:
        def publish(self, **kwargs):
            publicados.append(kwargs)

    monkeypatch.setattr(notificacao, "_cliente_sns", lambda: SnsFalso())
    return publicados


def test_sem_ses_envia_pelo_topico_de_emails(monkeypatch, ses, sns_emails):
    monkeypatch.setenv("EMAILS_TOPIC_ARN", "arn:aws:sns:us-east-1:1:oficina-emails-teste")

    resultado = notificacao.handler(_sns(_evento_api("STATUS_ALTERADO", "EM_EXECUCAO")))

    assert resultado == {"processadas": 1}
    assert ses == []
    assert len(sns_emails) == 1
    publicado = sns_emails[0]
    assert publicado["TopicArn"].endswith("oficina-emails-teste")
    assert publicado["Message"].startswith("Para: maria@exemplo.com")
    assert "em execução" in publicado["Message"]
    # assunto do SNS: só ASCII, até 100 caracteres
    assert publicado["Subject"].isascii()
    assert publicado["Subject"] == "OS no 15: em execucao"
    assert len(publicado["Subject"]) <= 100


def test_ses_tem_prioridade_sobre_o_topico(monkeypatch, ses, sns_emails):
    monkeypatch.setenv("EMAIL_REMETENTE", "oficina@exemplo.com")
    monkeypatch.setenv("EMAILS_TOPIC_ARN", "arn:aws:sns:us-east-1:1:oficina-emails-teste")

    notificacao.handler(_sns(_evento_api()))

    assert len(ses) == 1
    assert sns_emails == []


def test_falha_no_topico_de_emails_propaga(monkeypatch):
    monkeypatch.setenv("EMAILS_TOPIC_ARN", "arn:aws:sns:us-east-1:1:oficina-emails-teste")

    class SnsComFalha:
        def publish(self, **kwargs):
            raise RuntimeError("AuthorizationError")

    monkeypatch.setattr(notificacao, "_cliente_sns", lambda: SnsComFalha())

    with pytest.raises(RuntimeError):
        notificacao.handler(_sns(_evento_api()))


def test_sem_remetente_so_registra_no_log(ses, sns_emails):
    assert notificacao.handler(_sns(_evento_api())) == {"processadas": 1}
    assert ses == []
    assert sns_emails == []


def test_evento_invalido_e_descartado_sem_erro(monkeypatch, ses):
    monkeypatch.setenv("EMAIL_REMETENTE", "oficina@exemplo.com")

    assert notificacao.handler(_sns({"tipo": "OUTRO"})) == {"processadas": 1}
    assert ses == []


def test_falha_no_envio_propaga_para_o_sns_tentar_de_novo(monkeypatch):
    monkeypatch.setenv("EMAIL_REMETENTE", "oficina@exemplo.com")

    class SesComFalha:
        def send_email(self, **kwargs):
            raise RuntimeError("MessageRejected")

    monkeypatch.setattr(notificacao, "_cliente_ses", lambda: SesComFalha())

    evento = _sns(_evento_api())

    with pytest.raises(RuntimeError):
        notificacao.handler(evento)


def test_sem_registros():
    assert notificacao.handler({}) == {"processadas": 0}
