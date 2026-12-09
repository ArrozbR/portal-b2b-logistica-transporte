"""Peso da carga com até 3 casas decimais (defeito achado pelo QA em 30/11/2026).

O contrato do grupo de Pedidos manda o `pesoKg` com até 3 casas (gramas). O banco guardava 2:
um pedido de 0,001 kg virava 0,00 e era recusado. Agora as duas colunas de peso têm 3 casas
(migrações 009 da logística e 006 das transportadoras), e um peso com mais casas do que o
contrato vai direto para a DLT (ESP-LOG-001, RN-01).
"""

from decimal import Decimal

from apoio import COTACOES, SOLICITACOES_TRP, consultar, esperar, mensagens_do_topico, publicar_pedido


def test_pedido_de_um_grama_abre_o_frete_com_o_peso_exato():
    pedido_id = publicar_pedido(pesoKg=0.001)["aggregateId"]
    solicitacao = esperar(lambda: consultar(
        "SELECT sf.id, d.peso_kg FROM public.solicitacao_frete sf JOIN logistica.solicitacao_frete_detalhe d "
        "ON d.solicitacao_frete_id = sf.id WHERE sf.pedido_id = %s", (pedido_id,)),
        mensagem="a solicitação de 0,001 kg não foi aberta")[0]
    assert solicitacao["peso_kg"] == Decimal("0.001")

    # A transportadora recebe o mesmo peso e cota (o preço tem um mínimo, então nunca sai zero).
    recebida = esperar(lambda: consultar(
        f"SELECT peso_kg FROM {SOLICITACOES_TRP} s WHERE s.id = %s", (solicitacao["id"],)),
        mensagem="a transportadora não recebeu a solicitação")[0]
    assert recebida["peso_kg"] == Decimal("0.001")
    esperar(lambda: consultar(f"SELECT 1 FROM {COTACOES} c WHERE c.solicitacao_id = %s", (solicitacao["id"],)),
            mensagem="ninguém cotou a carga de 0,001 kg")


def test_peso_com_mais_de_tres_casas_vai_direto_para_a_dlt():
    envelope = publicar_pedido(pesoKg=0.0001)
    pedido_id = envelope["aggregateId"]
    na_dlt = esperar(lambda: [m for m in mensagens_do_topico("logistica.dlt", pedido_id)
                              if m["payload"]["originalEvent"]["eventId"] == envelope["eventId"]],
                     segundos=20, mensagem="o pedido com 0,0001 kg não foi para a DLT")
    erro = na_dlt[0]["payload"]
    assert "pesoKg" in erro["error"]
    assert erro["failedAtAttempt"] == 1  # direto, sem as 3 tentativas
    assert consultar("SELECT 1 FROM public.solicitacao_frete WHERE pedido_id = %s", (pedido_id,)) == []
