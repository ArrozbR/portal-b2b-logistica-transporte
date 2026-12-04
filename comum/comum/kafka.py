"""Conexão com o Redpanda (API do Kafka).

Um único produtor por processo, criado na subida do serviço (o kit criava e
destruía um produtor a cada evento, K6). Configurado com acks=all e
idempotência, para a mensagem só contar como enviada quando as réplicas
confirmarem.
"""

import asyncio
import logging

from aiokafka import AIOKafkaProducer
from aiokafka.helpers import create_ssl_context

from . import config

log = logging.getLogger(__name__)


PROTOCOLOS = ("PLAINTEXT", "SSL", "SASL_PLAINTEXT", "SASL_SSL")


def servidores() -> str:
    return config.texto("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")


def conexao() -> dict:
    """Endereço e segurança da conexão, para todo cliente Kafka (produtor e consumidor).

    Sem `KAFKA_SECURITY_PROTOCOL`, a conexão é aberta (PLAINTEXT), como no nosso
    ambiente e no kit. Na AWS, a Infra pode ligar TLS e usuário/senha no Redpanda
    (SASL_SSL com SCRAM-SHA-256) e passa as mesmas variáveis a todos os serviços
    (`docker-compose.aws.yml`): `KAFKA_SASL_MECHANISM`, `KAFKA_SASL_USERNAME`,
    `KAFKA_SASL_PASSWORD` e `KAFKA_SSL_CAFILE` (o certificado da autoridade que
    assinou o do Redpanda).
    """
    protocolo = config.texto("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").strip().upper() or "PLAINTEXT"
    if protocolo not in PROTOCOLOS:
        raise RuntimeError(f"KAFKA_SECURITY_PROTOCOL deve ser {', '.join(PROTOCOLOS)}, não {protocolo}")
    opcoes: dict = {"bootstrap_servers": servidores(), "security_protocol": protocolo}
    if protocolo.startswith("SASL_"):
        opcoes["sasl_mechanism"] = config.texto("KAFKA_SASL_MECHANISM", "SCRAM-SHA-256").strip().upper()
        opcoes["sasl_plain_username"] = config.texto("KAFKA_SASL_USERNAME", "")
        opcoes["sasl_plain_password"] = config.texto("KAFKA_SASL_PASSWORD", "")
    if protocolo.endswith("SSL"):
        cafile = config.texto("KAFKA_SSL_CAFILE", "") or None
        opcoes["ssl_context"] = create_ssl_context(cafile=cafile)
    return opcoes


async def iniciar_produtor(cliente: str) -> AIOKafkaProducer:
    """Cria o produtor, tentando de novo enquanto o Redpanda não responde."""
    espera = 1.0
    while True:
        produtor = AIOKafkaProducer(
            **conexao(),
            client_id=cliente,
            acks="all",
            enable_idempotence=True,
        )
        try:
            await produtor.start()
            log.info("Produtor Kafka conectado", extra={"dados": {
                "bootstrap": servidores(),
                "protocolo": config.texto("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")}})
            return produtor
        except Exception as exc:
            await produtor.stop()
            log.warning("Redpanda indisponível, tentando de novo",
                        extra={"dados": {"erro": str(exc), "esperaSegundos": espera}})
            await asyncio.sleep(espera)
            espera = min(espera * 2, 15)


async def verificar(produtor: AIOKafkaProducer) -> None:
    """Usado pelo /health/ready: pede ao broker os metadados de um tópico."""
    await produtor.partitions_for("pedido_criado")
