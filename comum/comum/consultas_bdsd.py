"""Pedaços de SQL usados pelos dois serviços no modelo do grupo de Banco de Dados (L25).

No banco do grupo de Banco, o que pode ser calculado não tem coluna. Os dois serviços
calculam do mesmo jeito, por isso as expressões ficam aqui.
"""


def limite_do_prazo(data_prometida: str) -> str:
    """Fim do prazo prometido: 00:00 do dia seguinte à data, no horário de Brasília (UTC-3).

    A mesma regra de transportadoras.simulacao.resultado_no_prazo. 00:00 em Brasília é 03:00 em UTC.
    `data_prometida` é a coluna (DATE) com a data prometida.
    """
    return f"((({data_prometida} + 1) + time '03:00') AT TIME ZONE 'UTC')"


def no_prazo(entregue_em: str, data_prometida: str) -> str:
    """TRUE se entregou até o fim do prazo; sem data prometida, conta como no prazo; NULL se não entregou."""
    return (f"CASE WHEN {entregue_em} IS NULL THEN NULL WHEN {data_prometida} IS NULL THEN TRUE "
            f"ELSE {entregue_em} <= {limite_do_prazo(data_prometida)} END")


def horas_de_atraso(entregue_em: str, data_prometida: str) -> str:
    """Horas depois do fim do prazo, com uma casa (0 se no prazo); NULL se não entregou."""
    limite = limite_do_prazo(data_prometida)
    return (f"CASE WHEN {entregue_em} IS NULL THEN NULL "
            f"WHEN {data_prometida} IS NULL OR {entregue_em} <= {limite} THEN 0 "
            f"ELSE round(extract(epoch FROM {entregue_em} - {limite}) / 3600, 1) END")


def coleta_prevista(aberta_em: str) -> str:
    """Coleta prevista: o próximo dia útil (segunda a sexta) depois da abertura, como comum.geo.proximo_dia_util.

    isodow: 1 = segunda ... 5 = sexta, 6 = sábado, 7 = domingo. O dia é o do UTC, como o
    `agora.date()` do serviço (a hora do módulo é guardada em UTC).
    """
    dia = f"({aberta_em} AT TIME ZONE 'UTC')::date"
    return f"({dia} + CASE extract(isodow FROM {dia}) WHEN 5 THEN 3 WHEN 6 THEN 2 ELSE 1 END)"
