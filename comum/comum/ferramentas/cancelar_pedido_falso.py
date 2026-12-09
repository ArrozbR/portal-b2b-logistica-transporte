"""Publica um pedido_atualizado com status CANCELADO, como o grupo de Pedidos faria.

Antes, marca o pedido como CANCELADO em public.pedido, como o pedidos-service real (L25).

    python -m comum.ferramentas.cancelar_pedido_falso --pedido-id <UUID do pedido>
"""

import argparse
import asyncio
import json

from aiokafka import AIOKafkaProducer
from psycopg import AsyncConnection

from comum.db import conninfo_do_ambiente
from comum.eventos import montar_envelope
from comum.ferramentas.pedido_no_public import comando_de_cancelamento
from comum.kafka import conexao


async def publicar(envelope: dict) -> None:
    async with await AsyncConnection.connect(conninfo_do_ambiente()) as conn:
        await conn.execute(*comando_de_cancelamento(envelope["aggregateId"]))
    produtor = AIOKafkaProducer(**conexao(), acks="all", enable_idempotence=True)
    await produtor.start()
    try:
        await produtor.send_and_wait("pedido_atualizado", json.dumps(envelope).encode("utf-8"),
                                     key=envelope["aggregateId"].encode("utf-8"))
    finally:
        await produtor.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Cancela um pedido (pedido_atualizado CANCELADO).")
    parser.add_argument("--pedido-id", required=True, help="UUID do pedido")
    args = parser.parse_args()

    envelope = montar_envelope("pedido_atualizado", "pedidos-falso", args.pedido_id, {
        "pedidoId": args.pedido_id, "statusAnterior": None, "novoStatus": "CANCELADO"})
    asyncio.run(publicar(envelope))
    print(json.dumps({"publicado": "pedido_atualizado", "pedidoId": args.pedido_id, "novoStatus": "CANCELADO",
                      "eventId": envelope["eventId"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
