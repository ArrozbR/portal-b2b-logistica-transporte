"""Consultas no modelo do grupo de Banco de Dados (BDSD, migração 010; L25).

No banco do grupo de Banco, a solicitação, a cotação e a entrega ficam divididas entre o
public (o que é de todos) e o nosso schema (só o que o public não tem). O que pode ser
calculado não tem coluna: a rodada, a posição do caminhão, a pontualidade.

Cada constante abaixo é uma subconsulta que junta essas tabelas e devolve as MESMAS
colunas que as tabelas antigas tinham. Assim as rotas, as telas e as regras continuam
falando de `solicitacao`, `cotacao` e `entrega` como antes:

    SELECT ... FROM {SOLICITACOES} s WHERE s.id = %s

O Postgres desmonta a subconsulta e usa os índices das tabelas de verdade.

De onde vem cada dado:

    solicitação  public.solicitacao_frete (status, prazo, abertura)
                 + logistica.solicitacao_frete_detalhe (peso, distância, escolha)
                 + public.pedido (comprador, fornecedor, valor) + public.produto (nome, tipo de carga)
                 + public.endereco (origem e destino, com latitude e longitude)
    cotação      public.cotacao_frete (preço, prazo, status)
                 + transportadoras.cotacao_frete_detalhe (data prevista, validade, origem; gravada
                   pelo transportadoras-service, só leitura aqui, como a 010 prevê)
                 + public.empresa (nome e telefone da transportadora)
    entrega      logistica.entrega + a solicitação e a cotação acima
                 + logistica.evento_rastreio (posição, progresso, última sequência)
"""

from comum.consultas_bdsd import coleta_prevista, horas_de_atraso, limite_do_prazo, no_prazo

_LIMITE_DO_PRAZO = limite_do_prazo("cd.data_entrega_prevista")

SOLICITACOES = f"""(
    SELECT sf.id, sf.pedido_id, p.produto_id, pr.nome AS produto_nome, p.valor_total AS valor_carga,
           p.comprador_id, p.fornecedor_id, upper(pr.tipo_transporte_necessario) AS tipo_carga, d.peso_kg,
           eo.cidade AS origem_cidade, eo.estado AS origem_uf, eo.latitude AS origem_lat, eo.longitude AS origem_lon,
           ed.cidade AS destino_cidade, ed.estado AS destino_uf, ed.latitude AS destino_lat,
           ed.longitude AS destino_lon, d.distancia_km, {coleta_prevista('sf.data_solicitacao')} AS data_coleta_prevista,
           d.data_entrega_desejada, sf.data_solicitacao AS aberta_em, d.rodada_ate,
           sf.data_limite AS prazo_decisao_em, d.cotacao_escolhida_id, d.criterio, d.escolhida_por,
           d.escolhida_em, sf.status, d.correlation_id, sf.origem_id, sf.destino_id,
           -- Rodada: a ordem desta solicitação entre as do mesmo pedido (D27). O relógio do módulo
           -- nunca volta, então a rodada seguinte sempre abre depois.
           (SELECT count(*) FROM public.solicitacao_frete x
             WHERE x.pedido_id = sf.pedido_id AND x.data_solicitacao <= sf.data_solicitacao)::int AS rodada
      FROM public.solicitacao_frete sf
      JOIN logistica.solicitacao_frete_detalhe d ON d.solicitacao_frete_id = sf.id
      JOIN public.pedido p ON p.id = sf.pedido_id
      JOIN public.produto pr ON pr.id = p.produto_id
      JOIN public.endereco eo ON eo.id = sf.origem_id
      JOIN public.endereco ed ON ed.id = sf.destino_id
)"""

# Só as cotações que a logística já recebeu (o evento cotacao_recebida): a linha nasce no
# transportadoras-service com status EMITIDA, e a logística a marca VALIDA ou RECUSADA_TARDE.
STATUS_DA_LOGISTICA = ("VALIDA", "RECUSADA_TARDE", "VIAGEM_RECUSADA")

COTACOES = f"""(
    SELECT c.id, c.solicitacao_frete_id AS solicitacao_id, c.transportadora_id,
           COALESCE(em.nome_fantasia, em.razao_social) AS transportadora_nome,
           c.valor_frete AS preco, c.prazo_entrega_dias AS prazo_dias, cd.data_entrega_prevista,
           cd.valida_ate, cd.origem_cotacao, c.observacoes, c.status, c.data_cotacao AS recebida_em
      FROM public.cotacao_frete c
      JOIN public.transportadora t ON t.id = c.transportadora_id
      JOIN public.empresa em ON em.id = t.empresa_id
      LEFT JOIN transportadoras.cotacao_frete_detalhe cd ON cd.cotacao_frete_id = c.id
     WHERE c.status IN {STATUS_DA_LOGISTICA}
)"""

ENTREGAS = f"""(
    SELECT e.id, sf.pedido_id, e.tentativa, e.status, e.solicitacao_id, e.cotacao_id, c.transportadora_id,
           COALESCE(em.nome_fantasia, em.razao_social) AS transportadora_nome,
           em.telefone AS transportadora_telefone, e.motorista_nome, e.motorista_telefone,
           e.motorista_cnh_mascarada, e.veiculo_placa, e.veiculo_tipo, e.rota, e.coleta_prevista,
           e.coletada_em, e.previsao_chegada, cd.data_entrega_prevista AS prazo_prometido,
           CASE WHEN e.status = 'ENTREGUE' THEN 1 ELSE COALESCE(prog.progresso, 0) END AS progresso,
           pos.lat AS posicao_lat, pos.lon AS posicao_lon,
           pos.ocorrido_em AS posicao_em, COALESCE(ult.sequencia, 0) AS ultima_sequencia,
           (EXISTS (SELECT 1 FROM logistica.ocorrencia o WHERE o.entrega_id = e.id)
            OR EXISTS (SELECT 1 FROM logistica.evento_rastreio r
                        WHERE r.entrega_id = e.id AND r.tipo = 'OCORRENCIA')) AS com_ocorrencia,
           e.entregue_em,
           {no_prazo("e.entregue_em", "cd.data_entrega_prevista")} AS no_prazo,
           {horas_de_atraso("e.entregue_em", "cd.data_entrega_prevista")} AS atraso_horas,
           e.criado_em, e.atualizado_em
      FROM logistica.entrega e
      JOIN public.solicitacao_frete sf ON sf.id = e.solicitacao_id
      JOIN public.cotacao_frete c ON c.id = e.cotacao_id
      JOIN public.transportadora t ON t.id = c.transportadora_id
      JOIN public.empresa em ON em.id = t.empresa_id
      LEFT JOIN transportadoras.cotacao_frete_detalhe cd ON cd.cotacao_frete_id = c.id
      -- Posição: a do último rastreio com posição. Progresso: o do último rastreio com progresso
      -- (a coleta e a ocorrência vêm sem ele); entregue é 1.
      LEFT JOIN LATERAL (
            SELECT r.lat, r.lon, r.ocorrido_em FROM logistica.evento_rastreio r
             WHERE r.entrega_id = e.id AND r.lat IS NOT NULL ORDER BY r.sequencia DESC LIMIT 1) pos ON TRUE
      LEFT JOIN LATERAL (
            SELECT r.progresso FROM logistica.evento_rastreio r
             WHERE r.entrega_id = e.id AND r.progresso IS NOT NULL ORDER BY r.sequencia DESC LIMIT 1) prog ON TRUE
      LEFT JOIN LATERAL (
            SELECT max(r.sequencia) AS sequencia FROM logistica.evento_rastreio r WHERE r.entrega_id = e.id) ult ON TRUE
)"""

# Pontualidade de cada transportadora (comparação e desempate da regra automática): entregas
# concluídas, quantas no prazo e a soma das horas de atraso (cada uma arredondada como no evento).
PONTUALIDADE = f"""
    SELECT c.transportadora_id, count(*) AS entregas,
           count(*) FILTER (WHERE cd.data_entrega_prevista IS NULL
                               OR e.entregue_em <= {_LIMITE_DO_PRAZO}) AS entregas_no_prazo,
           COALESCE(sum({horas_de_atraso("e.entregue_em", "cd.data_entrega_prevista")}), 0) AS atraso_total_horas
      FROM logistica.entrega e
      JOIN public.cotacao_frete c ON c.id = e.cotacao_id
      LEFT JOIN transportadoras.cotacao_frete_detalhe cd ON cd.cotacao_frete_id = c.id
     WHERE e.status = 'ENTREGUE' AND e.entregue_em IS NOT NULL
     GROUP BY c.transportadora_id
"""
