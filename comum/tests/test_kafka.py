"""Conexão com o Redpanda: aberta no nosso ambiente, TLS + usuário e senha na AWS."""

import ssl

import pytest
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from comum import kafka

VARIAVEIS = ("KAFKA_SECURITY_PROTOCOL", "KAFKA_SASL_MECHANISM", "KAFKA_SASL_USERNAME",
             "KAFKA_SASL_PASSWORD", "KAFKA_SSL_CAFILE")


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "redpanda:9092")
    for nome in VARIAVEIS:
        monkeypatch.delenv(nome, raising=False)


def test_sem_configuracao_a_conexao_e_aberta():
    assert kafka.conexao() == {"bootstrap_servers": "redpanda:9092", "security_protocol": "PLAINTEXT"}


def test_vazio_vale_como_aberta(monkeypatch):
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", "")
    assert kafka.conexao()["security_protocol"] == "PLAINTEXT"


def test_sasl_ssl_como_a_aws(monkeypatch):
    # As variáveis que o docker-compose.aws.yml da Infra passa a todos os serviços.
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", "SASL_SSL")
    monkeypatch.setenv("KAFKA_SASL_MECHANISM", "SCRAM-SHA-256")
    monkeypatch.setenv("KAFKA_SASL_USERNAME", "admin")
    monkeypatch.setenv("KAFKA_SASL_PASSWORD", "senha-de-teste")
    opcoes = kafka.conexao()
    assert opcoes["security_protocol"] == "SASL_SSL"
    assert opcoes["sasl_mechanism"] == "SCRAM-SHA-256"
    assert (opcoes["sasl_plain_username"], opcoes["sasl_plain_password"]) == ("admin", "senha-de-teste")
    assert isinstance(opcoes["ssl_context"], ssl.SSLContext)
    assert opcoes["ssl_context"].verify_mode == ssl.CERT_REQUIRED


def test_certificado_da_autoridade_inexistente_falha_na_subida(monkeypatch, tmp_path):
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", "SSL")
    monkeypatch.setenv("KAFKA_SSL_CAFILE", str(tmp_path / "nao-existe.crt"))
    with pytest.raises(FileNotFoundError):
        kafka.conexao()


def test_ssl_sem_usuario(monkeypatch):
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", "ssl")
    opcoes = kafka.conexao()
    assert opcoes["security_protocol"] == "SSL"
    assert "sasl_mechanism" not in opcoes and "ssl_context" in opcoes


def test_protocolo_desconhecido_falha_na_subida(monkeypatch):
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", "TLS")
    with pytest.raises(RuntimeError, match="KAFKA_SECURITY_PROTOCOL"):
        kafka.conexao()


@pytest.mark.asyncio
@pytest.mark.parametrize("protocolo", ["PLAINTEXT", "SASL_SSL"])
async def test_produtor_e_consumidor_aceitam_as_opcoes(monkeypatch, protocolo):
    # Só monta os clientes (sem conectar): o aiokafka confere as opções no construtor.
    monkeypatch.setenv("KAFKA_SECURITY_PROTOCOL", protocolo)
    monkeypatch.setenv("KAFKA_SASL_USERNAME", "admin")
    monkeypatch.setenv("KAFKA_SASL_PASSWORD", "senha-de-teste")
    AIOKafkaProducer(**kafka.conexao(), acks="all", enable_idempotence=True)
    AIOKafkaConsumer("pedido_criado", **kafka.conexao(), group_id="teste")
