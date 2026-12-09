"""SOMENTE DESENVOLVIMENTO: grava o pedido no public, como o grupo de Pedidos faz na AWS (L25).

No banco do grupo de Banco, a solicitação de frete aponta para o pedido
(`public.solicitacao_frete.pedido_id` → `public.pedido`). Então, antes de publicar um
`pedido_criado` com comprador, quem faz o papel do grupo de Pedidos (o pedidos-falso, o
script `publicar_pedido_falso` e os testes de integração) grava o pedido no public,
como o pedidos-service real:

    public.produto              o produto da carga (reaproveita o de mesmo id)
    public.processo_negociacao  a negociação que gerou o pedido
    public.endereco             o destino: o endereço do comprador naquela cidade, ou um novo
                                (sem latitude e longitude, como o pedidos-service grava)
    public.pedido               o pedido, ligado ao endereço de destino

O pedido de leilão (D26) nasce sem comprador: o pedidos-service só grava em public.pedido no
fechamento. Aqui também: `comandos` recebe o pedido já com comprador e destino.

As empresas (comprador e fornecedor) precisam existir em public.empresa: no ambiente local,
são as de demonstração (infra/postgres/public/02_dados_outros_grupos.sql).

Funções puras: devolvem os comandos SQL; quem chama executa numa transação.
"""

import uuid

from comum.demonstracao import CATEGORIA_PADRAO, PRODUTOS

# Mesmo nome e tipo → mesmo produto.
NAMESPACE_PRODUTO = uuid.UUID("4b1f0a52-7c3e-4d6a-9f21-5e8d0c7b3a19")


def id_do_produto(nome: str, tipo: str) -> str:
    """O produto de demonstração do tipo, se o nome for o dele; senão, um id fixo para (nome, tipo)."""
    padrao_id, padrao_nome = PRODUTOS.get(tipo, (None, None))
    if padrao_nome == nome:
        return padrao_id
    return str(uuid.uuid5(NAMESPACE_PRODUTO, f"{tipo}:{nome}"))


def quantidade_inteira(valor) -> int:
    """public.pedido.quantidade é INT e maior que 0; o evento manda a quantidade em kg."""
    return max(1, round(float(valor)))


def comandos(pedido: dict) -> list[tuple[str, tuple]]:
    """Comandos SQL, em ordem, que gravam o pedido (payload do pedido_criado, com comprador e destino)."""
    quantidade = quantidade_inteira(pedido.get("quantidade") or pedido["pesoKg"])
    valor_total = float(pedido["valorTotal"])
    destino = pedido["destino"]
    return [
        ("""INSERT INTO public.produto (id, categoria_id, nome, unidade_medida, tipo_transporte_necessario)
            VALUES (%s, %s, %s, 'KG', %s) ON CONFLICT (id) DO NOTHING""",
         (pedido["produtoId"], CATEGORIA_PADRAO, pedido["produtoNome"], pedido["tipoTransporte"])),
        ("""INSERT INTO public.processo_negociacao (id, produto_id, modo, status)
            VALUES (%s, %s, 'DIRETA', 'FECHADO') ON CONFLICT (id) DO NOTHING""",
         (pedido["negociacaoId"], pedido["produtoId"])),
        # Mesma regra do pedidos-service: reaproveita o endereço do comprador com a mesma cidade e UF.
        ("""INSERT INTO public.endereco (empresa_id, tipo, cidade, estado)
            SELECT %s, 'ENTREGA', %s, %s
             WHERE NOT EXISTS (SELECT 1 FROM public.endereco
                                WHERE empresa_id = %s AND lower(cidade) = lower(%s) AND estado = %s)""",
         (pedido["compradorId"], destino["cidade"], destino["uf"],
          pedido["compradorId"], destino["cidade"], destino["uf"])),
        ("""INSERT INTO public.pedido (id, negociacao_id, comprador_id, fornecedor_id, produto_id, quantidade,
                                       valor_unitario, valor_total, endereco_destino_id, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s,
                    (SELECT id FROM public.endereco
                      WHERE empresa_id = %s AND lower(cidade) = lower(%s) AND estado = %s
                      ORDER BY principal DESC, id LIMIT 1),
                    'AGUARDANDO_FRETE')
            ON CONFLICT (id) DO NOTHING""",
         (pedido["pedidoId"], pedido["negociacaoId"], pedido["compradorId"], pedido["fornecedorId"],
          pedido["produtoId"], quantidade, round(valor_total / quantidade, 4), valor_total,
          pedido["compradorId"], destino["cidade"], destino["uf"])),
    ]


def comando_de_cancelamento(pedido_id: str) -> tuple[str, tuple]:
    return "UPDATE public.pedido SET status = 'CANCELADO' WHERE id = %s", (pedido_id,)
