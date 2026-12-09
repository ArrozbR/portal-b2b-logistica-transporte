"""Ids no formato do banco do grupo de Banco (BDSD): todos são UUID (L25).

Um id que não é UUID nunca existe no banco. Conferir antes de consultar evita o erro
do Postgres ("invalid input syntax for type uuid"), que virava 500:

- numa rota, o id inválido responde como um id que não existe (404);
- num evento, o id inválido vai direto para a DLT (não adianta tentar de novo).

Funções puras (sem banco), testadas sozinhas.
"""

import uuid

from .eventos import EventoInvalido


def eh_uuid(valor) -> bool:
    """True se `valor` é um texto no formato de UUID (com hífens, como o Postgres devolve)."""
    if not isinstance(valor, str) or len(valor) != 36:
        return False
    try:
        uuid.UUID(valor)
    except ValueError:
        return False
    return True


def exigir_uuid(valor, campo: str) -> str:
    """Para eventos: devolve o valor ou manda o evento para a DLT."""
    if not eh_uuid(valor):
        raise EventoInvalido(f"{campo} não é um UUID: {str(valor)[:80]!r}")
    return valor
