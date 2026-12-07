"""Versões fixas das dependências (BUG-LOG-001 do QA).

Sem versões exatas, cada build baixava a mais nova de tudo, e em 04/12/2026 a
combinação fastapi 0.165.1 + opentelemetry-api 1.46.0 deu erro 500 em toda rota.
Estes testes garantem que o arquivo de versões continua completo e em uso.
"""

import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

RAIZ = Path(__file__).resolve().parents[2]
COMUM = RAIZ / "comum"
DOCKERFILES = [RAIZ / "services" / "logistica-service" / "Dockerfile",
               RAIZ / "services" / "transportadoras-service" / "Dockerfile"]


def versoes_fixas() -> dict[str, Version]:
    versoes = {}
    for linha in (COMUM / "versoes-fixas.txt").read_text(encoding="utf-8").splitlines():
        linha = linha.split("#")[0].strip()
        if not linha:
            continue
        nome, _, versao = linha.partition("==")
        assert versao, f"Linha sem versão exata (==): {linha}"
        versoes[canonicalize_name(nome)] = Version(versao)
    return versoes


def dependencias_do_pyproject() -> list[Requirement]:
    projeto = tomllib.loads((COMUM / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    textos = projeto["dependencies"] + [d for grupo in projeto["optional-dependencies"].values() for d in grupo]
    return [Requirement(t) for t in textos]


def test_toda_dependencia_tem_versao_fixa_dentro_da_faixa_do_pyproject():
    fixas = versoes_fixas()
    for dep in dependencias_do_pyproject():
        nome = canonicalize_name(dep.name)
        assert nome in fixas, f"{dep.name} não está em versoes-fixas.txt"
        assert fixas[nome] in dep.specifier, f"{dep.name}=={fixas[nome]} fora da faixa {dep.specifier} do pyproject"


def test_toda_dependencia_tem_limite_superior():
    for dep in dependencias_do_pyproject():
        assert any(s.operator in ("<", "<=", "==", "~=") for s in dep.specifier), \
            f"{dep.name} sem limite superior no pyproject.toml"


def test_combinacao_do_defeito_fica_de_fora():
    fixas = versoes_fixas()
    assert fixas["opentelemetry-api"] < Version("1.46")
    assert fixas["fastapi"] != Version("0.165.1")


def test_dockerfiles_instalam_com_as_versoes_fixas():
    for arquivo in DOCKERFILES:
        assert "pip install -c /opt/comum/versoes-fixas.txt /opt/comum" in arquivo.read_text(encoding="utf-8"), arquivo
