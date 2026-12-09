"""Publica um pedido_criado falso no Kafka (decisão D23).

Substitui o grupo de Pedidos nos testes e, se preciso, na apresentação. O
payload é validado contra o mesmo JSON Schema que a logística usa, então um
pedido que este script aceita é um pedido que o serviço aceita.

Antes de publicar, grava o pedido em public.pedido, como o grupo de Pedidos faz
na AWS (L25; ver pedido_no_public.py). Usa o banco do contêiner (DB_*).

Exemplos (de dentro de um contêiner do projeto):

    python -m comum.ferramentas.publicar_pedido_falso
    python -m comum.ferramentas.publicar_pedido_falso --origem "Sorriso/MT" --destino "Santos/SP" \\
        --tipo GRANEL --peso 24000 --produto "Soja em grão" --valor 192000
    python -m comum.ferramentas.publicar_pedido_falso --repetir 5   # mesmo evento 5 vezes (teste de duplicidade)
"""

import argparse
import asyncio
import json
import sys
import uuid

from aiokafka import AIOKafkaProducer
from psycopg import AsyncConnection

from comum.db import conninfo_do_ambiente
from comum.demonstracao import EMPRESA_COMPRADOR, EMPRESA_FORNECEDOR
from comum.eventos import erros_do_payload, montar_envelope
from comum.ferramentas.pedido_no_public import comandos, id_do_produto
from comum.kafka import conexao


def _local(texto: str) -> dict:
    cidade, _, uf = texto.rpartition("/")
    if not cidade or len(uf) != 2:
        raise argparse.ArgumentTypeError('use o formato "Cidade/UF", ex.: "Sorriso/MT"')
    return {"cidade": cidade.strip(), "uf": uf.strip().upper()}


def montar_pedido(*, origem: dict, destino: dict, tipo: str, peso: float, produto: str, valor: float,
                  produto_id: str | None = None, comprador: str = EMPRESA_COMPRADOR,
                  fornecedor: str = EMPRESA_FORNECEDOR, pedido_id: str | None = None) -> dict:
    """Payload do pedido_criado. Também usado pela rota do pedidos-falso (botão do admin).

    Todos os ids são UUID, como no banco do grupo de Banco (L25).
    """
    return {
        "pedidoId": pedido_id or str(uuid.uuid4()),
        "negociacaoId": str(uuid.uuid4()),
        "compradorId": comprador,
        "fornecedorId": fornecedor,
        "produtoId": produto_id or id_do_produto(produto, tipo),
        "fornecimentoId": str(uuid.uuid4()),  # oferta do grupo de Fornecimento e Produtos
        "produtoNome": produto,
        "quantidade": peso,
        "unidade": "KG",
        "pesoKg": peso,
        "tipoTransporte": tipo,
        "valorTotal": valor,
        "origem": origem,
        "destino": destino,
        "status": "CRIADO",
    }


def montar_payload(args: argparse.Namespace) -> dict:
    return montar_pedido(origem=args.origem, destino=args.destino, tipo=args.tipo, peso=args.peso,
                         produto=args.produto, valor=args.valor, produto_id=args.produto_id,
                         comprador=args.comprador, fornecedor=args.fornecedor, pedido_id=args.pedido_id)


async def gravar_no_public(pedido: dict) -> None:
    """Grava o pedido em public.pedido, como o grupo de Pedidos (L25)."""
    async with await AsyncConnection.connect(conninfo_do_ambiente()) as conn:
        for sql, parametros in comandos(pedido):
            await conn.execute(sql, parametros)


async def publicar(envelope: dict, repetir: int) -> None:
    await gravar_no_public(envelope["payload"])
    produtor = AIOKafkaProducer(**conexao(), acks="all", enable_idempotence=True)
    await produtor.start()
    try:
        corpo = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
        for _ in range(repetir):
            await produtor.send_and_wait("pedido_criado", value=corpo, key=envelope["aggregateId"].encode("utf-8"))
    finally:
        await produtor.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Publica um pedido_criado falso no Kafka.")
    parser.add_argument("--pedido-id", help="padrão: gerado")
    parser.add_argument("--origem", type=_local, default=_local("Sorriso/MT"))
    parser.add_argument("--destino", type=_local, default=_local("Santos/SP"))
    parser.add_argument("--tipo", default="GRANEL", choices=["GRANEL", "REFRIGERADO", "CARGA_SECA", "PERIGOSO"])
    parser.add_argument("--peso", type=float, default=24000, help="peso em kg")
    parser.add_argument("--produto", default="Soja em grão")
    parser.add_argument("--produto-id", help="padrão: o produto de demonstração do tipo (UUID)")
    parser.add_argument("--valor", type=float, default=192000.0, help="valor da carga em R$")
    parser.add_argument("--comprador", default=EMPRESA_COMPRADOR, help="id da empresa (UUID)")
    parser.add_argument("--fornecedor", default=EMPRESA_FORNECEDOR, help="id da empresa (UUID)")
    parser.add_argument("--repetir", type=int, default=1, help="publica o MESMO evento N vezes")
    args = parser.parse_args()

    payload = montar_payload(args)
    erros = erros_do_payload("pedido_criado", payload)
    if erros:
        print("Pedido fora do contrato:", *erros, sep="\n  ", file=sys.stderr)
        sys.exit(1)

    envelope = montar_envelope("pedido_criado", "pedidos-falso", payload["pedidoId"], payload)
    asyncio.run(publicar(envelope, args.repetir))
    print(json.dumps({"publicado": args.repetir, "pedidoId": payload["pedidoId"],
                      "eventId": envelope["eventId"], "correlationId": envelope["correlationId"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
