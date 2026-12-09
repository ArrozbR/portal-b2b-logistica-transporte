"""As nossas migrações precisam ter as mesmas tabelas que a migração 010 do grupo de Banco (L25).

Na AWS vale a 010 do BDSD; no ambiente local, as nossas migrações. Se as duas ficarem
diferentes, o que passa nos testes locais pode quebrar na AWS. Este teste compara cada
CREATE TABLE e CREATE INDEX (sem comentários e sem diferença de espaços) com a cópia da 010
em docs/contratos/bdsd/.
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
COPIA_DA_010 = RAIZ / "docs" / "contratos" / "bdsd" / "010_logistica_transportadoras.sql"
MIGRACOES = {
    "logistica": RAIZ / "services" / "logistica-service" / "migracoes" / "001_estrutura.sql",
    "transportadoras": RAIZ / "services" / "transportadoras-service" / "migracoes" / "001_estrutura.sql",
}


def _sem_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _normalizar(texto: str) -> str:
    texto = " ".join(texto.split())
    return re.sub(r"\s*([(),])\s*", r"\1", texto)


def tabelas(sql: str) -> dict[str, str]:
    """{nome da tabela: definição normalizada} de cada CREATE TABLE."""
    sql = _sem_comentarios(sql)
    resultado = {}
    for inicio in re.finditer(r"CREATE TABLE\s+([\w.]+)\s*\(", sql):
        nivel, posicao = 1, inicio.end()
        while nivel:
            nivel += {"(": 1, ")": -1}.get(sql[posicao], 0)
            posicao += 1
        resultado[inicio.group(1)] = _normalizar(sql[inicio.end():posicao - 1])
    return resultado


def indices(sql: str) -> set[str]:
    return {_normalizar(i) for i in re.findall(r"CREATE INDEX[^;]+;", _sem_comentarios(sql))}


def _do_schema(itens, schema: str):
    return {k: v for k, v in itens.items() if k.startswith(schema + ".")} if isinstance(itens, dict) \
        else {i for i in itens if f" ON {schema}." in i}


def test_cada_tabela_e_igual_a_da_010():
    da_010 = tabelas(COPIA_DA_010.read_text(encoding="utf-8"))
    for schema, migracao in MIGRACOES.items():
        nossas = tabelas(migracao.read_text(encoding="utf-8"))
        assert nossas == _do_schema(da_010, schema), f"As tabelas de {migracao.name} ({schema}) diferem da 010"


def test_cada_indice_e_igual_ao_da_010():
    da_010 = indices(COPIA_DA_010.read_text(encoding="utf-8"))
    for schema, migracao in MIGRACOES.items():
        assert indices(migracao.read_text(encoding="utf-8")) == _do_schema(da_010, schema), migracao.name


def test_a_comparacao_enxerga_uma_coluna_diferente():
    original = "CREATE TABLE logistica.x (\n  id UUID PRIMARY KEY, -- comentário\n  peso NUMERIC(13,3)\n);"
    assert tabelas(original) == {"logistica.x": "id UUID PRIMARY KEY,peso NUMERIC(13,3)"}
    assert tabelas(original) != tabelas(original.replace("13,3", "12,2"))
