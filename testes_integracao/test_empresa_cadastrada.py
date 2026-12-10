"""Empresa com escopo CARRIER no Identity-Service vira transportadora real (D28).

O evento é publicado no formato do Identity-Service (EventOutbox.cs): envelope do kit,
payload em camelCase com cópia em snake_case, e os campos repetidos na raiz.

A empresa precisa estar em public.empresa (L25). Quem a grava é o fornecimentos-service, ao
consumir o mesmo evento (BDSD#27); o teste faz esse papel. Se o nosso consumidor chega antes,
o evento é tentado de novo (1 s, 2 s e 4 s) e só então vai para a DLT.
"""

import asyncio
import random
import time
import uuid

from apoio import TRANSPORTADORAS, _publicar, consultar, esperar, executar, mensagens_do_topico


def gravar_empresa(tenant_id: str, nome: str) -> None:
    """O que o fornecimentos-service grava em public.empresa ao consumir o empresa_cadastrada."""
    cnpj = "".join(random.choice("0123456789") for _ in range(14))
    executar("INSERT INTO public.empresa (id, razao_social, cnpj, email, senha_hash) VALUES (%s, %s, %s, %s, %s)",
             (tenant_id, nome, cnpj, f"it-{tenant_id}@demo.grupo5", "sem-login-local"))


def evento_da_autenticacao(tenant_id: str, nome: str, escopos: list[str]) -> dict:
    payload = {"tenantId": tenant_id, "groupId": str(uuid.uuid4()), "cnpj": "77888999000103", "legalName": nome,
               "branchType": "HEADQUARTERS", "geoLat": -16.68, "geoLng": -49.25, "status": "ACTIVE",
               "scopes": escopos, "createdAt": "2026-11-23T12:00:00.0000000+00:00",
               "event_id": str(uuid.uuid4()), "tenant_id": tenant_id, "legal_name": nome}
    envelope = {"eventId": payload["event_id"], "eventType": "empresa_cadastrada", "eventVersion": "1.0",
                "timestamp": "2026-11-23T12:00:00.0000000+00:00", "source": "identity-service",
                "correlationId": str(uuid.uuid4()), "aggregateId": tenant_id, "payload": payload}
    return envelope | {k: v for k, v in payload.items() if k not in envelope}   # cópia na raiz


def evento_empresa_atualizada(tenant_id: str, nome: str, escopos: list[tuple[str, bool]]) -> dict:
    """EV-06 no formato do Identity-Service (Alinhamento-Ecossistema-B2B.md §3.17): estado completo da empresa."""
    payload = {"schemaVersion": 1, "tenantId": tenant_id, "groupId": str(uuid.uuid4()), "cnpj": "77888999000103",
               "legalName": nome, "branchType": "HQ", "geoLat": -16.68, "geoLng": -49.25, "status": "ACTIVE",
               "scopes": [{"scope": s, "is_active": ativo, "isActive": ativo} for s, ativo in escopos],
               "updatedAt": "2026-12-10T12:00:00.123456+00:00", "occurredAt": "2026-12-10T12:00:00.2000000+00:00"}
    envelope = {"eventId": str(uuid.uuid4()), "eventType": "empresa_atualizada", "eventVersion": "1.0",
                "timestamp": "2026-12-10T12:00:00.0000000+00:00", "source": "identity-service",
                "correlationId": str(uuid.uuid4()), "aggregateId": tenant_id, "payload": payload}
    return envelope | {"schema_version": 1, "event_id": envelope["eventId"], "tenant_id": tenant_id,
                       "group_id": payload["groupId"], "legal_name": nome, "branch_type": "HQ",
                       "updated_at": payload["updatedAt"], "occurred_at": payload["occurredAt"]}


def transportadora(tenant_id: str) -> dict | None:
    linhas = consultar(f"SELECT t.nome, t.simulada, r.km_por_dia FROM {TRANSPORTADORAS} t "
                       "JOIN transportadoras.regra_cotacao r ON r.transportadora_id = t.id WHERE t.empresa_id = %s",
                       (tenant_id,))
    return linhas[0] if linhas else None


def test_empresa_transportadora_do_identity_service_vira_transportadora_real(api):
    tenant_id = str(uuid.uuid4())
    gravar_empresa(tenant_id, "Transportes IT Ltda")
    asyncio.run(_publicar("empresa_cadastrada", evento_da_autenticacao(tenant_id, "Transportes IT Ltda", ["CARRIER"])))
    criada = esperar(lambda: transportadora(tenant_id), mensagem="transportadora não foi criada")
    assert criada["nome"] == "Transportes IT Ltda" and criada["simulada"] is False and criada["km_por_dia"] == 600

    # O usuário dessa empresa entra (token CARRIER com o tenant_id dela) e acha a sua transportadora.
    token = api.post("/api/v1/usuarios/demonstracao/token",
                     json={"perfil": "transportadora", "empresaId": tenant_id}).json()["accessToken"]
    minha = api.get("/api/v1/transportadoras/minha", headers={"Authorization": f"Bearer {token}"})
    assert minha.status_code == 200 and minha.json()["nome"] == "Transportes IT Ltda"


def test_empresa_sem_escopo_carrier_nao_vira_transportadora():
    tenant_id = str(uuid.uuid4())
    gravar_empresa(tenant_id, "Compradora IT")
    evento = evento_da_autenticacao(tenant_id, "Compradora IT", ["BUYER", "TENANT_ADMIN"])
    asyncio.run(_publicar("empresa_cadastrada", evento))
    esperar(lambda: consultar("SELECT 1 FROM transportadoras.processed_events WHERE event_id = %s",
                              (evento["eventId"],)), mensagem="evento não foi processado")
    assert transportadora(tenant_id) is None


def test_empresa_gravada_logo_depois_do_evento_ainda_vira_transportadora():
    """O fornecimentos-service grava a empresa depois que o nosso consumidor já leu o evento."""
    tenant_id = str(uuid.uuid4())
    evento = evento_da_autenticacao(tenant_id, "Transportes Atrasada Ltda", ["CARRIER"])
    asyncio.run(_publicar("empresa_cadastrada", evento))
    time.sleep(0.5)
    gravar_empresa(tenant_id, "Transportes Atrasada Ltda")
    criada = esperar(lambda: transportadora(tenant_id), segundos=20, mensagem="transportadora não foi criada")
    assert criada["nome"] == "Transportes Atrasada Ltda" and criada["simulada"] is False
    assert [m for m in mensagens_do_topico("transportadoras.dlt", tenant_id)
            if m["payload"]["originalEvent"]["eventId"] == evento["eventId"]] == []


def test_empresa_que_nunca_chega_ao_public_vai_para_a_dlt_depois_das_tentativas():
    tenant_id = str(uuid.uuid4())
    evento = evento_da_autenticacao(tenant_id, "Transportes Fantasma Ltda", ["CARRIER"])
    asyncio.run(_publicar("empresa_cadastrada", evento))
    na_dlt = esperar(lambda: [m for m in mensagens_do_topico("transportadoras.dlt", tenant_id)
                              if m["payload"]["originalEvent"]["eventId"] == evento["eventId"]],
                     segundos=30, mensagem="o evento não foi para a DLT")
    erro = na_dlt[0]["payload"]
    assert f"A empresa {tenant_id} ainda não está em public.empresa" in erro["error"]
    assert erro["failedAtAttempt"] == 4
    assert transportadora(tenant_id) is None


def test_empresa_atualizada_com_carrier_ativo_vira_transportadora_real():
    """EV-06 (inclusive a carga inicial das empresas que já existiam): a empresa CARRIER vira transportadora."""
    tenant_id = str(uuid.uuid4())
    gravar_empresa(tenant_id, "Transportes EV06 Ltda")
    asyncio.run(_publicar("empresa_atualizada", evento_empresa_atualizada(
        tenant_id, "Transportes EV06 Ltda", [("CARRIER", True), ("TENANT_ADMIN", True)])))
    criada = esperar(lambda: transportadora(tenant_id), mensagem="transportadora não foi criada pelo EV-06")
    assert criada["nome"] == "Transportes EV06 Ltda" and criada["simulada"] is False and criada["km_por_dia"] == 600

    # O EV-01 da mesma empresa (o Identity publica os dois juntos) não cria outra.
    evento = evento_da_autenticacao(tenant_id, "Transportes EV06 Ltda", ["CARRIER"])
    asyncio.run(_publicar("empresa_cadastrada", evento))
    esperar(lambda: consultar("SELECT 1 FROM transportadoras.processed_events WHERE event_id = %s",
                              (evento["eventId"],)), mensagem="EV-01 não foi processado")
    assert len(consultar(f"SELECT 1 FROM {TRANSPORTADORAS} t WHERE t.empresa_id = %s", (tenant_id,))) == 1


def test_empresa_atualizada_com_carrier_inativo_nao_vira_transportadora():
    tenant_id = str(uuid.uuid4())
    gravar_empresa(tenant_id, "Ex-Transportadora EV06")
    evento = evento_empresa_atualizada(tenant_id, "Ex-Transportadora EV06", [("CARRIER", False), ("BUYER", True)])
    asyncio.run(_publicar("empresa_atualizada", evento))
    esperar(lambda: consultar("SELECT 1 FROM transportadoras.processed_events WHERE event_id = %s",
                              (evento["eventId"],)), mensagem="evento não foi processado")
    assert transportadora(tenant_id) is None
