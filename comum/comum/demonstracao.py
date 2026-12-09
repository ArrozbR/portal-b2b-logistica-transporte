"""Ids fixos dos dados de demonstração (SOMENTE DESENVOLVIMENTO).

No banco do grupo de Banco (BDSD), todo id é UUID (L25). Os dados de demonstração
usam UUIDs fixos e fáceis de reconhecer pelo começo:

    c0... comprador     f0... fornecedor     a0... administrador (Portal B2B)
    e0... transportadora (a transportadora usa o mesmo id da empresa dela)
    d1... motorista     d2... veículo        b0... produto     ca... categoria

Os mesmos valores aparecem nos seeds SQL (infra/postgres/public/02_dados_outros_grupos.sql
e services/transportadoras-service/migracoes/90*.sql); um teste confere que eles batem.
"""

EMPRESA_COMPRADOR = "c0000000-0000-4000-8000-000000000001"   # AgroBrasil Compras
EMPRESA_FORNECEDOR = "f0000000-0000-4000-8000-000000000001"  # Fazenda Boa Safra
EMPRESA_PORTAL = "a0000000-0000-4000-8000-000000000001"      # Portal B2B (administrador)

# Transportadoras: id da transportadora = id da empresa.
TRANSPORTADORAS = {
    "expressa": "e0000000-0000-4000-8000-000000000001",    # Expressa Cargas Rápidas
    "economica": "e0000000-0000-4000-8000-000000000002",   # Econômica Transportes
    "graneleira": "e0000000-0000-4000-8000-000000000003",  # Graneleira Centro-Oeste
    "frio": "e0000000-0000-4000-8000-000000000004",        # Frio Sul Refrigerados
    "perigosos": "e0000000-0000-4000-8000-000000000005",   # Segura Cargas Especiais
    "rodovia": "e0000000-0000-4000-8000-000000000006",     # Rodovia Sul Transportes (real: cota digitando)
}

# Produto padrão de cada tipo de transporte (public.produto).
CATEGORIA_PADRAO = "ca000000-0000-4000-8000-000000000001"
PRODUTOS = {
    "GRANEL": ("b0000000-0000-4000-8000-000000000001", "Soja em grão"),
    "REFRIGERADO": ("b0000000-0000-4000-8000-000000000002", "Carne bovina congelada"),
    "CARGA_SECA": ("b0000000-0000-4000-8000-000000000003", "Fertilizante ensacado"),
    "PERIGOSO": ("b0000000-0000-4000-8000-000000000004", "Defensivo agrícola"),
}
