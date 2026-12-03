"""Gera o DDL dos schemas `logistica` e `transportadoras` para o `migrations/` do BDSD.

Contexto (L20): em 01/12/2026 a Infraestrutura zerou o RDS e passou o controle do banco ao
grupo de Banco de Dados (repositório zzMaverick/BDSD). Mudanças entram como arquivos numerados
em `migrations/`, que o GitHub Actions deles valida num PostgreSQL 17 limpo, SEM as roles `svc_*`,
e depois aplica no RDS. As nossas migrações supõem o kit antigo (schemas criados antes, roles
existentes, execução como `portal_ddl`), então não passam nesse CI como estão.

Este gerador junta, na ordem, as migrações dos dois serviços e os seeds de demonstração 900 e 901
(o 902 não: as transportadoras reais vêm do `empresa_cadastrada`) num arquivo só:

- cria os dois schemas (`CREATE SCHEMA IF NOT EXISTS`);
- copia o DDL de cada migração sem os `GRANT` e `ALTER DEFAULT PRIVILEGES`, que citam roles;
- termina com um bloco `DO` que concede as permissões só às roles que existirem (no CI, só avisa).

As nossas migrações continuam sendo a fonte da verdade; o arquivo gerado é uma cópia para o BDSD.

Uso:
    .venv/Scripts/python -m comum.ferramentas.gerar_ddl_bdsd
"""

import argparse
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
DESTINO = RAIZ / "docs" / "contratos" / "bdsd" / "logistica-transportadoras.sql"
SERVICOS = (
    # (schema, role DML, pasta das migrações)
    ("logistica", "svc_logistica", RAIZ / "services" / "logistica-service" / "migracoes"),
    ("transportadoras", "svc_transportadoras", RAIZ / "services" / "transportadoras-service" / "migracoes"),
)
SEEDS = {"900_seed_desenvolvimento.sql", "901_seed_frota_desenvolvimento.sql"}

# Comandos que citam roles: saem do corpo e viram o bloco condicional do fim.
COMANDO_COM_ROLE = re.compile(r"^\s*(GRANT|ALTER\s+DEFAULT\s+PRIVILEGES)\b.*?;\s*$", re.IGNORECASE | re.DOTALL | re.MULTILINE)


def arquivos(pasta: Path) -> list[Path]:
    todos = sorted(pasta.glob("*.sql"))
    return [a for a in todos if not a.name.startswith("9") or a.name in SEEDS]


def sem_roles(sql: str) -> str:
    return COMANDO_COM_ROLE.sub("", sql).rstrip() + "\n"


def permissoes() -> str:
    linhas = ["-- " + "=" * 77,
              "-- Permissões: só para as roles que existirem. No CI do BDSD (PostgreSQL limpo, sem as",
              "-- roles svc_*) o bloco só avisa (NOTICE); no RDS, concede o DML aos serviços.",
              "-- " + "=" * 77,
              "DO $$",
              "BEGIN"]
    for schema, role, _ in SERVICOS:
        linhas += [
            f"    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN",
            f"        GRANT USAGE ON SCHEMA {schema} TO {role};",
            f"        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role};",
            f"        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {role};",
            "    ELSE",
            f"        RAISE NOTICE 'Role {role} não existe; permissões do schema {schema} não concedidas.';",
            "    END IF;",
        ]
    linhas += ["END", "$$;"]
    return "\n".join(linhas) + "\n"


def gerar() -> str:
    partes = [
        "-- " + "=" * 77,
        "-- Grupo 5 (Logística e Transporte): schemas logistica e transportadoras",
        "-- Para o migrations/ do zzMaverick/BDSD. Gerado por comum/comum/ferramentas/gerar_ddl_bdsd.py",
        "-- a partir de services/*/migracoes/ (repositório ArrozbR/portal-b2b-logistica-transporte).",
        "-- Não edite à mão: mude as migrações e gere de novo.",
        "--",
        "-- Convive com o baseline do DR-BD-002: só usa os schemas logistica e transportadoras,",
        "-- sem chaves estrangeiras para o public. Os serviços conectam como svc_logistica e",
        "-- svc_transportadoras e só fazem DML (SELECT, INSERT, UPDATE, DELETE).",
        "-- " + "=" * 77,
        "",
        "CREATE SCHEMA IF NOT EXISTS logistica;",
        "CREATE SCHEMA IF NOT EXISTS transportadoras;",
        "",
    ]
    for schema, _, pasta in SERVICOS:
        for arquivo in arquivos(pasta):
            partes += [f"-- >>> {pasta.parent.name}/migracoes/{arquivo.name}", "",
                       sem_roles(arquivo.read_text(encoding="utf-8")).rstrip(), ""]
    partes.append(permissoes())
    return "\n".join(partes)


def main() -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    conteudo = gerar()
    corpo = "\n".join(l for l in conteudo.split("DO $$")[0].splitlines() if not l.lstrip().startswith("--"))
    if re.search(r"\b(svc_\w+|portal_ddl)\b", corpo):
        sys.exit("Sobrou referência a role fora do bloco de permissões")
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(conteudo, encoding="utf-8", newline="\n")
    print(f"{DESTINO.relative_to(RAIZ)}: {len(conteudo.splitlines())} linhas", file=sys.stderr)


if __name__ == "__main__":
    main()
