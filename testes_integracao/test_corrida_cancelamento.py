"""Cancelamento ao mesmo tempo que a abertura do frete (defeito achado pelo QA em 30/11/2026).

O `pedido_criado` e o `pedido_atualizado` CANCELADO vêm de tópicos diferentes, e as duas
cópias do serviço podem tratá-los ao mesmo tempo. Antes da correção, cada transação conferia
a situação antes de a outra gravar: o cancelamento não achava a solicitação (e só registrava
o pedido como cancelado) e a abertura não achava o cancelamento (e abria a solicitação). O
pedido ficava cancelado com o frete ABERTO. Agora as duas travam o pedido (ESP-LOG-001, RN-38).

O teste publica muitos pares de uma vez, sem esperar entre eles, para provocar a corrida.
"""

import uuid

from apoio import consultar, esperar, publicar_juntos

from comum.eventos import montar_envelope

PARES = 40
STATUS_ABERTOS = ("ABERTA", "COTADA", "SEM_COTACAO")


def _pedido(pedido_id: str) -> dict:
    return {
        "pedidoId": pedido_id, "compradorId": "emp-comprador-1", "fornecedorId": "emp-fornecedor-1",
        "produtoId": "prod-soja", "fornecimentoId": "forn-soja-1", "produtoNome": "Soja em grão",
        "quantidade": 24000, "unidade": "KG", "pesoKg": 24000, "tipoTransporte": "GRANEL", "valorTotal": 192000.0,
        "origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"},
    }


def test_cancelamento_simultaneo_a_abertura_nunca_deixa_o_frete_aberto():
    pedidos = [f"ped-it-{uuid.uuid4().hex[:8]}" for _ in range(PARES)]
    eventos = []
    for p in pedidos:
        eventos.append(("pedido_criado", montar_envelope("pedido_criado", "testes-integracao", p, _pedido(p))))
        eventos.append(("pedido_atualizado", montar_envelope(
            "pedido_atualizado", "testes-integracao", p, {"pedidoId": p, "status": "CANCELADO"})))
    ids = [env["eventId"] for _, env in eventos]
    publicar_juntos(eventos)

    esperar(lambda: consultar("SELECT count(*) AS n FROM logistica.processed_events WHERE event_id = ANY(%s)",
                              (ids,))[0]["n"] == len(ids),
            segundos=60, mensagem="os eventos dos pedidos não foram todos processados")

    # Os dois eventos de cada pedido já foram tratados: nenhum pedido pode ter frete em aberto.
    abertos = consultar("""
        SELECT pedido_id, status FROM logistica.solicitacao_frete
         WHERE pedido_id = ANY(%s) AND status = ANY(%s)
    """, (pedidos, list(STATUS_ABERTOS)))
    assert abertos == [], f"pedidos cancelados com frete em aberto: {abertos}"

    # E cada pedido terminou de um dos dois jeitos certos: solicitação cancelada (a abertura veio
    # primeiro) ou cancelamento registrado sem solicitação (o cancelamento veio primeiro).
    resultado = consultar("""
        SELECT p.pedido_id,
               (SELECT count(*) FROM logistica.solicitacao_frete s WHERE s.pedido_id = p.pedido_id) AS solicitacoes,
               EXISTS (SELECT 1 FROM logistica.pedido_cancelado c WHERE c.pedido_id = p.pedido_id) AS registrado
          FROM unnest(%s::text[]) AS p(pedido_id)
    """, (pedidos,))
    sem_rastro = [r["pedido_id"] for r in resultado if r["solicitacoes"] == 0 and not r["registrado"]]
    assert sem_rastro == [], f"pedidos sem solicitação nem cancelamento registrado: {sem_rastro}"
