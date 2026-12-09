"""Cotação no banco do grupo de Banco (L25): a linha vem antes do evento.

O transportadoras-service grava a cotação em public.cotacao_frete (status EMITIDA) na mesma
transação em que publica o cotacao_recebida. A logística só aceita (VALIDA) ou recusa
(RECUSADA_TARDE) uma cotação que já está lá:

- cotação de uma transportadora que já cotou a solicitação é ignorada (RN-07): fica EMITIDA
  e não aparece na API;
- cotação que não está em public.cotacao_frete vai direto para a DLT (RN-08).
"""

import time
import uuid

from apoio import COTACOES, consultar, esperar, executar, mensagens_do_topico, publicar, publicar_pedido
from comum.demonstracao import TRANSPORTADORAS


def _cotada(pedido_id: str) -> dict:
    return esperar(lambda: consultar(
        "SELECT id FROM public.solicitacao_frete WHERE pedido_id = %s AND status = 'COTADA'", (pedido_id,)),
        mensagem="a solicitação não ficou COTADA")[0]


def _payload_parecido(solicitacao_id: str, cotacao_id: str, preco: float) -> dict:
    """Um cotacao_recebida igual ao que a Econômica publicou, com outro id e outro preço."""
    publicadas = esperar(lambda: [m for m in mensagens_do_topico("cotacao_recebida", solicitacao_id)
                                  if m["payload"]["transportadoraId"] == TRANSPORTADORAS["economica"]],
                         segundos=15, mensagem="a Econômica não cotou")
    return {**publicadas[0]["payload"], "cotacaoId": cotacao_id, "preco": preco}


def test_segunda_cotacao_da_mesma_transportadora_e_ignorada():
    pedido_id = publicar_pedido()["aggregateId"]
    solicitacao_id = _cotada(pedido_id)["id"]
    economica = esperar(lambda: consultar(
        f"SELECT id, preco FROM {COTACOES} c WHERE c.solicitacao_id = %s AND c.transportadora_id = %s",
        (solicitacao_id, TRANSPORTADORAS["economica"])), segundos=15, mensagem="a cotação da Econômica não chegou")

    # Outra linha da Econômica para a mesma solicitação, gravada por fora, com preço 1,00.
    outra_id = str(uuid.uuid4())
    executar("""
        INSERT INTO public.cotacao_frete (id, solicitacao_frete_id, transportadora_id, valor_frete,
                                          prazo_entrega_dias, status)
        VALUES (%s, %s, %s, 1.00, 8, 'EMITIDA')
    """, (outra_id, solicitacao_id, TRANSPORTADORAS["economica"]))
    envelope = publicar("cotacao_recebida", _payload_parecido(solicitacao_id, outra_id, 1.00), solicitacao_id)

    esperar(lambda: consultar("SELECT 1 FROM logistica.processed_events WHERE event_id = %s",
                              (envelope["eventId"],)), mensagem="a logística não consumiu a segunda cotação")
    assert consultar("SELECT status FROM public.cotacao_frete WHERE id = %s", (outra_id,)) == [{"status": "EMITIDA"}]
    # Continua uma só cotação da Econômica, com o preço da primeira.
    assert consultar(f"SELECT id, preco FROM {COTACOES} c WHERE c.solicitacao_id = %s AND c.transportadora_id = %s",
                     (solicitacao_id, TRANSPORTADORAS["economica"])) == economica
    assert [m for m in mensagens_do_topico("logistica.dlt", solicitacao_id)
            if m["payload"]["originalEvent"]["eventId"] == envelope["eventId"]] == []


def test_cotacao_que_nao_esta_no_public_vai_para_a_dlt():
    pedido_id = publicar_pedido()["aggregateId"]
    solicitacao_id = _cotada(pedido_id)["id"]
    fantasma = str(uuid.uuid4())
    envelope = publicar("cotacao_recebida", _payload_parecido(solicitacao_id, fantasma, 1.00), solicitacao_id)

    na_dlt = esperar(lambda: [m for m in mensagens_do_topico("logistica.dlt", solicitacao_id)
                              if m["payload"]["originalEvent"]["eventId"] == envelope["eventId"]],
                     segundos=20, mensagem="a cotação desconhecida não foi para a DLT")
    erro = na_dlt[0]["payload"]
    assert erro["error"] == f"Cotação desconhecida em public.cotacao_frete: {fantasma}"
    assert erro["failedAtAttempt"] == 1
    time.sleep(1)
    assert consultar(f"SELECT 1 FROM {COTACOES} c WHERE c.id = %s", (fantasma,)) == []
