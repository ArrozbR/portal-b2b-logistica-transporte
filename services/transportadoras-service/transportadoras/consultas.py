"""Consultas no modelo do grupo de Banco de Dados (BDSD, migração 010; L25).

No banco do grupo de Banco, a transportadora e a cotação ficam divididas entre o public
(o que é de todos) e o nosso schema (só o que o public não tem); a solicitação é a da
logística (public.solicitacao_frete + logistica.solicitacao_frete_detalhe, só leitura aqui,
como a 010 prevê). O que pode ser calculado não tem coluna: a situação da solicitação para
as transportadoras, quem venceu, a transportadora e o pedido da viagem, a pontualidade.

Cada constante abaixo é uma subconsulta que junta essas tabelas e devolve as MESMAS
colunas das tabelas antigas (transportadora, solicitacao_recebida, cotacao_emitida, viagem):

    SELECT ... FROM {TRANSPORTADORAS} t WHERE t.id = %s

De onde vem cada dado:

    transportadora  public.transportadora (ativa) + public.empresa (nome, telefone)
                    + transportadoras.transportadora_detalhe (simulada, tipos de carga, UFs, chance de atraso)
    solicitação     public.solicitacao_frete + logistica.solicitacao_frete_detalhe
                    + public.pedido (cancelado?) + public.produto (nome, tipo de carga) + public.endereco
    cotação         public.cotacao_frete + transportadoras.cotacao_frete_detalhe
    viagem          transportadoras.viagem + a solicitação (pedido) + o motorista (transportadora)
"""

from comum.consultas_bdsd import coleta_prevista, horas_de_atraso, no_prazo

TRANSPORTADORAS = """(
    SELECT t.id, t.empresa_id, COALESCE(em.nome_fantasia, em.razao_social) AS nome,
           em.telefone AS telefone_contato, t.ativa, td.simulada, td.tipos_carga, td.ufs_atendidas, td.prob_atraso
      FROM public.transportadora t
      JOIN transportadoras.transportadora_detalhe td ON td.transportadora_id = t.id
      JOIN public.empresa em ON em.id = t.empresa_id
)"""

# Situação para as transportadoras (antes, a coluna status de solicitacao_recebida):
#   ABERTA    a logística ainda aceita cotação (ABERTA, COTADA ou SEM_COTACAO) e o pedido não foi cancelado
#   ENCERRADA frete escolhido, indisponível ou cancelado
# Cancelada: o grupo de Pedidos marca o pedido CANCELADO em public.pedido antes de publicar o
# pedido_atualizado; a logística marca a solicitação CANCELADA. Vencedora: a transportadora da
# cotação escolhida pela logística.
SOLICITACOES = f"""(
    SELECT sf.id, sf.pedido_id, pr.nome AS produto_nome, upper(pr.tipo_transporte_necessario) AS tipo_carga,
           d.peso_kg, eo.cidade AS origem_cidade, eo.estado AS origem_uf, eo.latitude AS origem_lat,
           eo.longitude AS origem_lon, ed.cidade AS destino_cidade, ed.estado AS destino_uf,
           ed.latitude AS destino_lat, ed.longitude AS destino_lon, d.distancia_km,
           {coleta_prevista('sf.data_solicitacao')} AS data_coleta_prevista, sf.data_limite AS prazo_decisao_em,
           d.data_entrega_desejada, d.correlation_id, sf.data_solicitacao AS recebida_em,
           CASE WHEN sf.status IN ('ABERTA', 'COTADA', 'SEM_COTACAO') AND p.status IS DISTINCT FROM 'CANCELADO'
                THEN 'ABERTA' ELSE 'ENCERRADA' END AS status,
           (p.status IS NOT DISTINCT FROM 'CANCELADO' OR sf.status = 'CANCELADA') AS cancelada,
           ce.transportadora_id AS transportadora_vencedora_id
      FROM public.solicitacao_frete sf
      JOIN logistica.solicitacao_frete_detalhe d ON d.solicitacao_frete_id = sf.id
      JOIN public.pedido p ON p.id = sf.pedido_id
      JOIN public.produto pr ON pr.id = p.produto_id
      JOIN public.endereco eo ON eo.id = sf.origem_id
      JOIN public.endereco ed ON ed.id = sf.destino_id
      LEFT JOIN public.cotacao_frete ce ON ce.id = d.cotacao_escolhida_id
)"""

COTACOES = """(
    SELECT c.id, c.solicitacao_frete_id AS solicitacao_id, c.transportadora_id, c.valor_frete AS preco,
           c.prazo_entrega_dias AS prazo_dias, cd.data_entrega_prevista, cd.valida_ate, cd.origem_cotacao,
           c.observacoes, cd.usuario_id, c.status, c.data_cotacao AS emitida_em
      FROM public.cotacao_frete c
      LEFT JOIN transportadoras.cotacao_frete_detalhe cd ON cd.cotacao_frete_id = c.id
)"""

VIAGENS = f"""(
    SELECT v.*, sf.pedido_id, m.transportadora_id,
           {no_prazo("v.entregue_em", "v.data_prometida")} AS no_prazo,
           {horas_de_atraso("v.entregue_em", "v.data_prometida")} AS atraso_real_horas
      FROM transportadoras.viagem v
      JOIN public.solicitacao_frete sf ON sf.id = v.solicitacao_id
      JOIN transportadoras.motorista m ON m.id = v.motorista_id
)"""
