"""O DDL para o BDSD (docs/contratos/bdsd/) acompanha as migrações (L20)."""

import re

from comum.ferramentas import gerar_ddl_bdsd as gerador


def test_arquivo_do_bdsd_esta_em_dia_com_as_migracoes():
    # Mudou uma migração? Rode: python -m comum.ferramentas.gerar_ddl_bdsd
    assert gerador.DESTINO.read_text(encoding="utf-8") == gerador.gerar()


def test_inclui_todas_as_migracoes_e_so_os_seeds_900_e_901():
    incluidos = re.findall(r"^-- >>> (\S+)", gerador.gerar(), flags=re.MULTILINE)
    assert "logistica-service/migracoes/009_peso_tres_casas.sql" in incluidos
    assert "transportadoras-service/migracoes/006_peso_tres_casas.sql" in incluidos
    assert "transportadoras-service/migracoes/901_seed_frota_desenvolvimento.sql" in incluidos
    assert not any("902_" in nome for nome in incluidos)  # transportadoras reais vêm do empresa_cadastrada


def test_roles_so_aparecem_no_bloco_condicional():
    # O CI do BDSD roda sem as roles svc_*: fora do bloco DO, nenhum comando pode citá-las.
    corpo, bloco = gerador.gerar().split("DO $$")
    comandos = "\n".join(l for l in corpo.splitlines() if not l.lstrip().startswith("--"))
    assert not re.search(r"\b(svc_\w+|portal_ddl)\b", comandos)
    assert not re.search(r"^\s*(GRANT|ALTER\s+DEFAULT)", comandos, flags=re.MULTILINE | re.IGNORECASE)
    assert "IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'svc_logistica')" in bloco
