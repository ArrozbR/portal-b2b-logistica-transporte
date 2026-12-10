"""Transportadora real criada a partir dos eventos de empresa do grupo de Autenticação (D28).

Quando o Identity-Service cadastra uma empresa com o escopo `CARRIER`, ela vira
uma transportadora deste módulo. Assim, o usuário dessa empresa entra com o login
real e encontra a "sua" transportadora (o `tenant_id` do token é o `empresa_id`).

A transportadora nasce **real** (`simulada = FALSE`): ela cota digitando, como a
Rodovia Sul do seed, e cadastra motoristas e veículos na tela "Minha frota". O
evento não diz que cargas ela leva, então ela começa aceitando os quatro tipos; só
cota de fato o que a frota dela comporta.

Dois eventos do Identity-Service trazem a empresa, com o mesmo envelope do kit e o `payload`
em camelCase com cópia em snake_case (`tenantId`/`tenant_id`, `legalName`/`legal_name`,
`scopes`, `status`):

- `empresa_cadastrada` (EV-01, `EventOutbox.cs`): `scopes` é uma lista de textos (`"CARRIER"`);
- `empresa_atualizada` (EV-06, `Alinhamento-Ecossistema-B2B.md` §3.17): o estado completo da
  empresa, num tópico compactado com uma carga inicial das empresas que já existiam; `scopes`
  é uma lista de objetos `{scope, is_active, isActive}`, inclusive os inativos.

Funções puras (sem banco), testadas sozinhas.
"""

from comum.eventos import EventoInvalido
from comum.ids import eh_uuid

TIPOS_DE_CARGA = ("GRANEL", "REFRIGERADO", "CARGA_SECA", "PERIGOSO")
ESCOPO_TRANSPORTADORA = "CARRIER"

# Regra de cotação padrão: a transportadora real cota digitando, então a regra só
# define a duração mínima da viagem simulada (km por dia), como na Rodovia Sul.
REGRA_PADRAO = {"preco_minimo": 1000.00, "tarifa_km": 3.20, "tarifa_ton": 40.00, "km_por_dia": 600,
                "prazo_base_dias": 1}


def _campo(payload: dict, *nomes: str):
    for nome in nomes:
        valor = payload.get(nome)
        if valor not in (None, ""):
            return valor
    return None


def _escopo_ativo(item: object) -> str | None:
    """O nome do escopo, se ativo: texto (EV-01) ou `{scope, is_active}` (EV-06)."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        ativo = item.get("is_active", item.get("isActive", True))
        return item.get("scope") if ativo is True else None
    return None


def transportadora_da_empresa(payload: dict) -> dict | None:
    """Os dados da transportadora, ou None se a empresa não tem o escopo CARRIER ativo (ou está suspensa)."""
    escopos = payload.get("scopes")
    if not isinstance(escopos, list):
        raise EventoInvalido("Evento de empresa sem a lista scopes")
    if ESCOPO_TRANSPORTADORA not in {_escopo_ativo(item) for item in escopos}:
        return None
    if (payload.get("status") or "ACTIVE") != "ACTIVE":
        return None
    empresa_id = _campo(payload, "tenantId", "tenant_id")
    nome = _campo(payload, "legalName", "legal_name")
    if not isinstance(empresa_id, str) or not isinstance(nome, str):
        raise EventoInvalido("Evento de empresa sem tenantId ou legalName")
    if not eh_uuid(empresa_id):  # no banco do grupo de Banco, a empresa é public.empresa, com id UUID (L25)
        raise EventoInvalido(f"tenantId não é um UUID: {empresa_id[:70]}")
    return {"id": empresa_id, "empresa_id": empresa_id, "nome": nome.strip()[:200],
            "tipos_carga": list(TIPOS_DE_CARGA)}
