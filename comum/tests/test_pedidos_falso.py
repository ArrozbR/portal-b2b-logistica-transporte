"""Pedido de teste criado pelo admin no pedidos-falso (papel do grupo de Pedidos, D23)."""

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from comum import auth
from comum.demonstracao import EMPRESA_COMPRADOR, EMPRESA_PORTAL
from comum.eventos import erros_do_payload
from comum.ferramentas import pedidos_falso

PEDIDO_1 = "5e0b1c2d-0000-4000-8000-000000000001"
PEDIDO_2 = "5e0b1c2d-0000-4000-8000-000000000002"
LEILAO_1 = "5e0b1c2d-0000-4000-8000-0000000000a1"
LEILAO_2 = "5e0b1c2d-0000-4000-8000-0000000000a2"

CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = "chave-de-teste"


class JwksFalso:
    def get_signing_key(self, kid):
        return type("Chave", (), {"key": CHAVE.public_key()})()


class ProdutorFalso:
    """Guarda o que seria publicado no Kafka."""

    def __init__(self, falhar=False):
        self.enviados, self.falhar = [], falhar

    async def send_and_wait(self, topico, value, key):
        if self.falhar:
            raise ConnectionError("Redpanda fora do ar")
        self.enviados.append((topico, key.decode(), json.loads(value)))


def token(**claims):
    agora = int(time.time())
    base = {"sub": "usr-admin", "iss": "identity-service", "aud": "b2b-platform", "platform_role": "PLATFORM_ADMIN",
            "view_mode": "SINGLE", "tenant_id": EMPRESA_PORTAL, "active_scope": "TENANT_ADMIN", "permissions": [],
            "iat": agora, "exp": agora + 600} | claims
    return jwt.encode(base, CHAVE, algorithm="RS256", headers={"kid": KID})


ADMIN = {"Authorization": f"Bearer {token()}"}
COMPRADOR = {"Authorization": f"Bearer {token(sub='usr-c', platform_role='NONE', tenant_id=EMPRESA_COMPRADOR, active_scope='BUYER')}"}


@pytest.fixture
def produtor(monkeypatch):
    monkeypatch.setenv("JWT_ALGORITHM", "RS256")
    monkeypatch.setattr(auth, "_cliente_jwks", lambda url: JwksFalso())
    falso = ProdutorFalso()
    monkeypatch.setitem(pedidos_falso.kafka, "produtor", falso)
    monkeypatch.setattr(pedidos_falso, "status", {})
    monkeypatch.setattr(pedidos_falso, "leiloes", {})
    # O que seria gravado em public.pedido (L25), sem banco de verdade.
    falso.no_public, falso.cancelados_no_public = [], []

    async def gravar_no_public(pedido):
        falso.no_public.append(pedido)

    async def cancelar_no_public(pedido_id):
        falso.cancelados_no_public.append(pedido_id)

    monkeypatch.setattr(pedidos_falso, "gravar_no_public", gravar_no_public)
    monkeypatch.setattr(pedidos_falso, "cancelar_no_public", cancelar_no_public)
    return falso


@pytest.fixture
def cliente():
    return TestClient(pedidos_falso.app)  # sem "with": não sobe o Kafka de verdade


def test_admin_cria_pedido_e_publica_pedido_criado_no_contrato(produtor, cliente):
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json={
        "origem": {"cidade": "sorriso", "uf": "mt"}, "destino": {"cidade": "SANTOS", "uf": "SP"},
        "tipoTransporte": "GRANEL", "pesoKg": 24000, "produtoNome": "Soja em grão", "valorTotal": 192000})
    assert r.status_code == 202
    topico, chave, envelope = produtor.enviados[0]
    assert topico == "pedido_criado" and chave == r.json()["pedidoId"] == envelope["aggregateId"]
    assert envelope["source"] == "pedidos-falso" and envelope["eventType"] == "pedido_criado"
    payload = envelope["payload"]
    assert erros_do_payload("pedido_criado", payload) == []
    # A cidade sai com o nome da lista (acentos e maiúsculas certos), como a logística procura.
    assert payload["origem"] == {"cidade": "Sorriso", "uf": "MT"}
    assert payload["destino"] == {"cidade": "Santos", "uf": "SP"}
    assert payload["compradorId"] == EMPRESA_COMPRADOR
    # O pedido vai para public.pedido antes do evento, como no pedidos-service (L25).
    assert [p["pedidoId"] for p in produtor.no_public] == [payload["pedidoId"]]


def test_correlation_id_da_requisicao_vai_para_o_evento(produtor, cliente):
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN | {"X-Correlation-Id": "cid-tela-1"},
                     json={"origem": {"cidade": "Rio Verde", "uf": "GO"}, "destino": {"cidade": "Paranaguá", "uf": "PR"}})
    assert r.status_code == 202
    assert produtor.enviados[0][2]["correlationId"] == "cid-tela-1"


def test_so_o_admin_cria_pedido(produtor, cliente):
    corpo = {"origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}}
    assert cliente.post("/api/v1/pedidos-falso/pedidos", json=corpo).status_code == 401
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=COMPRADOR, json=corpo)
    assert r.status_code == 403 and r.json()["codigo"] == "PERFIL_NAO_PERMITIDO"
    assert produtor.enviados == []


@pytest.mark.parametrize("corpo, codigo", [
    ({"origem": {"cidade": "Atlântida", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}}, "CIDADE_DESCONHECIDA"),
    ({"origem": {"cidade": "Santos", "uf": "SP"}, "destino": {"cidade": "santos", "uf": "sp"}}, "ORIGEM_IGUAL_AO_DESTINO"),
    ({"origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}, "pesoKg": 0}, "DADOS_INVALIDOS"),
    ({"origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}, "tipoTransporte": "VIVO"},
     "DADOS_INVALIDOS"),
])
def test_pedido_invalido_nao_e_publicado(produtor, cliente, corpo, codigo):
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json=corpo)
    assert r.status_code == 422 and r.json()["codigo"] == codigo
    assert produtor.enviados == []


def test_pedido_id_repetido_e_recusado(produtor, cliente):
    corpo = {"origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}, "pedidoId": PEDIDO_1}
    assert cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json=corpo).status_code == 202
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json=corpo)
    assert r.status_code == 409 and r.json()["codigo"] == "PEDIDO_JA_EXISTE"
    assert len(produtor.enviados) == 1


def test_kafka_fora_do_ar_responde_503(produtor, cliente, monkeypatch):
    monkeypatch.setitem(pedidos_falso.kafka, "produtor", ProdutorFalso(falhar=True))
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN,
                     json={"origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"}})
    assert r.status_code == 503 and r.json()["codigo"] == "KAFKA_INDISPONIVEL"
    assert pedidos_falso.status == {}  # não fica registrado um pedido que não saiu


def test_cancelamento_publica_pedido_atualizado(produtor, cliente):
    r = cliente.post(f"/api/v1/pedidos-falso/pedidos/{PEDIDO_2}/cancelamento", headers=ADMIN)
    assert r.status_code == 202
    topico, chave, envelope = produtor.enviados[0]
    assert (topico, chave) == ("pedido_atualizado", PEDIDO_2)
    assert produtor.cancelados_no_public == [PEDIDO_2]
    assert envelope["payload"]["novoStatus"] == "CANCELADO"
    assert erros_do_payload("pedido_atualizado", envelope["payload"]) == []


def test_pedido_de_leilao_nasce_sem_comprador_e_agenda_o_fechamento(produtor, cliente, monkeypatch):
    agendados = []

    async def fechar_depois(pedido_id, fechamento, segundos, correlation_id):
        agendados.append((pedido_id, fechamento, segundos, correlation_id))

    monkeypatch.setattr(pedidos_falso, "_fechar_depois", fechar_depois)
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json={
        "origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"},
        "pedidoId": LEILAO_1, "leilao": True, "fechamentoEmSegundos": 3})
    assert r.status_code == 202 and r.json()["fechamentoEmSegundos"] == 3
    payload = produtor.enviados[0][2]["payload"]
    assert payload["compradorId"] is None and payload["destino"] is None
    assert erros_do_payload("pedido_criado", payload) == []
    assert agendados == [(LEILAO_1, {"compradorId": EMPRESA_COMPRADOR, "destino": {"cidade": "Santos", "uf": "SP"}},
                          3, r.json()["correlationId"])]
    # Sem comprador, o pedido de leilão ainda não vai para public.pedido: só no fechamento.
    assert produtor.no_public == [] and LEILAO_1 in pedidos_falso.leiloes


def test_fechamento_do_leilao_publica_comprador_e_destino(produtor, cliente, monkeypatch):
    async def sem_fechamento_automatico(*args):
        pass

    monkeypatch.setattr(pedidos_falso, "_fechar_depois", sem_fechamento_automatico)
    r = cliente.post("/api/v1/pedidos-falso/pedidos", headers=ADMIN, json={
        "origem": {"cidade": "Sorriso", "uf": "MT"}, "destino": {"cidade": "Santos", "uf": "SP"},
        "pedidoId": LEILAO_2, "leilao": True, "fechamentoEmSegundos": 3})
    assert r.status_code == 202
    produtor.enviados.clear()
    r = cliente.post(f"/api/v1/pedidos-falso/pedidos/{LEILAO_2}/fechamento", headers=ADMIN,
                     json={"compradorId": EMPRESA_COMPRADOR, "destino": {"cidade": "santos", "uf": "sp"},
                           "valorTotal": 195000})
    assert r.status_code == 202
    # No fechamento, o pedido vai para public.pedido já com o comprador e o destino.
    assert [(p["pedidoId"], p["compradorId"], p["destino"]) for p in produtor.no_public] == [
        (LEILAO_2, EMPRESA_COMPRADOR, {"cidade": "Santos", "uf": "SP"})]
    topico, chave, envelope = produtor.enviados[0]
    assert (topico, chave) == ("pedido_atualizado", LEILAO_2)
    assert envelope["payload"]["destino"] == {"cidade": "Santos", "uf": "SP"}
    assert envelope["payload"]["valorTotal"] == 195000
    assert erros_do_payload("pedido_atualizado", envelope["payload"]) == []
    r = cliente.post(f"/api/v1/pedidos-falso/pedidos/{LEILAO_2}/fechamento", headers=COMPRADOR,
                     json={"destino": {"cidade": "Santos", "uf": "SP"}})
    assert r.status_code == 403


def test_lista_de_cidades_e_a_da_simulacao(produtor, cliente):
    r = cliente.get("/api/v1/pedidos-falso/cidades", headers=ADMIN)
    assert r.status_code == 200
    assert {"cidade": "Jataí", "uf": "GO"} in r.json() and {"cidade": "Anápolis", "uf": "GO"} in r.json() and len(r.json()) == 132
