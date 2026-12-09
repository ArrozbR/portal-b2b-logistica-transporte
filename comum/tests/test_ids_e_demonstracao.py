"""Ids UUID (L25): conferência dos ids, empresas de demonstração e o pedido gravado no public."""

import re
from pathlib import Path

import pytest

from comum import demonstracao
from comum.eventos import EventoInvalido
from comum.ferramentas.pedido_no_public import (comando_de_cancelamento, comandos, id_do_produto,
                                                quantidade_inteira)
from comum.ids import eh_uuid, exigir_uuid

RAIZ = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("valor", ["c0000000-0000-4000-8000-000000000001", "01900000-0000-7000-8000-000000000030"])
def test_uuid_valido(valor):
    assert eh_uuid(valor) and exigir_uuid(valor, "pedidoId") == valor


@pytest.mark.parametrize("valor", ["ped-123", "emp-comprador-1", "", None, 123,
                                   "c0000000000040008000000000000001",            # sem hífens
                                   "{c0000000-0000-4000-8000-000000000001}"])     # com chaves
def test_id_que_nao_e_uuid(valor):
    assert not eh_uuid(valor)
    with pytest.raises(EventoInvalido):
        exigir_uuid(valor, "pedidoId")


def _sql(*partes):
    return (RAIZ.joinpath(*partes)).read_text(encoding="utf-8")


def test_empresas_e_produtos_de_demonstracao_estao_no_banco_local():
    """Os ids de comum/demonstracao.py são os mesmos dos seeds: as ferramentas e os testes os usam."""
    outros = _sql("infra", "postgres", "public", "02_dados_outros_grupos.sql")
    for empresa in (demonstracao.EMPRESA_COMPRADOR, demonstracao.EMPRESA_FORNECEDOR, demonstracao.EMPRESA_PORTAL,
                    demonstracao.CATEGORIA_PADRAO):
        assert f"'{empresa}'" in outros
    for produto_id, nome in demonstracao.PRODUTOS.values():
        assert re.search(rf"'{produto_id}',\s*'[^']+',\s*'{nome}'", outros), nome
    seeds = (_sql("services", "transportadoras-service", "migracoes", "900_seed_desenvolvimento.sql")
             + _sql("services", "transportadoras-service", "migracoes", "902_seed_transportadora_real.sql"))
    for transportadora in demonstracao.TRANSPORTADORAS.values():
        assert f"'{transportadora}'" in seeds


def test_ids_de_demonstracao_sao_uuid():
    ids = [demonstracao.EMPRESA_COMPRADOR, demonstracao.EMPRESA_FORNECEDOR, demonstracao.EMPRESA_PORTAL,
           demonstracao.CATEGORIA_PADRAO, *demonstracao.TRANSPORTADORAS.values(),
           *(produto_id for produto_id, _ in demonstracao.PRODUTOS.values())]
    assert all(eh_uuid(i) for i in ids) and len(set(ids)) == len(ids)


def test_produto_de_demonstracao_e_id_fixo_para_os_outros():
    assert id_do_produto("Soja em grão", "GRANEL") == demonstracao.PRODUTOS["GRANEL"][0]
    outro = id_do_produto("Milho", "GRANEL")
    assert eh_uuid(outro) and outro == id_do_produto("Milho", "GRANEL") != id_do_produto("Milho", "CARGA_SECA")


@pytest.mark.parametrize("kg, esperado", [(24000, 24000), (0.4, 1), (1500.6, 1501)])
def test_quantidade_inteira_e_positiva(kg, esperado):
    assert quantidade_inteira(kg) == esperado


def test_comandos_gravam_produto_negociacao_endereco_e_pedido_nessa_ordem():
    pedido = {"pedidoId": "5e0b1c2d-0000-4000-8000-000000000001", "negociacaoId": "5e0b1c2d-0000-4000-8000-000000000002",
              "compradorId": demonstracao.EMPRESA_COMPRADOR, "fornecedorId": demonstracao.EMPRESA_FORNECEDOR,
              "produtoId": demonstracao.PRODUTOS["GRANEL"][0], "produtoNome": "Soja em grão",
              "tipoTransporte": "GRANEL", "pesoKg": 24000, "valorTotal": 192000,
              "destino": {"cidade": "Santos", "uf": "SP"}}
    sql = comandos(pedido)
    tabelas = [re.search(r"INSERT INTO (public\.\w+)", s).group(1) for s, _ in sql]
    assert tabelas == ["public.produto", "public.processo_negociacao", "public.endereco", "public.pedido"]
    _, parametros = sql[-1]
    # quantidade 24000, valor unitário = total / quantidade, status AGUARDANDO_FRETE no SQL
    assert parametros[5] == 24000 and parametros[6] == 8.0 and parametros[7] == 192000
    assert "AGUARDANDO_FRETE" in sql[-1][0]


def test_cancelamento_marca_o_pedido_cancelado():
    sql, parametros = comando_de_cancelamento("5e0b1c2d-0000-4000-8000-000000000001")
    assert "status = 'CANCELADO'" in sql and parametros == ("5e0b1c2d-0000-4000-8000-000000000001",)
