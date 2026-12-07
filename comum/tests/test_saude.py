"""Rotas de saúde do kit: /health e /health/live (vivo), /health/ready (pronto)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from comum.web import rotas_de_saude


def cliente(verificacoes) -> TestClient:
    app = FastAPI()
    app.include_router(rotas_de_saude("teste-service", verificacoes))
    return TestClient(app)


async def ok():
    return None


async def fora_do_ar():
    raise ConnectionError("recusado")


def test_health_e_health_live_respondem_up():
    # O guia de deploy da Infra pede GET /health e GET /health/live com 200 e {"status": "UP"}.
    api = cliente({"banco": fora_do_ar})
    for rota in ("/health", "/health/live"):
        resposta = api.get(rota)
        assert resposta.status_code == 200, rota
        assert resposta.json()["status"] == "UP"


def test_ready_confere_as_dependencias():
    assert cliente({"banco": ok, "kafka": ok}).get("/health/ready").status_code == 200
    resposta = cliente({"banco": ok, "kafka": fora_do_ar}).get("/health/ready")
    assert resposta.status_code == 503
    assert resposta.json()["checks"]["kafka"].startswith("DOWN")
