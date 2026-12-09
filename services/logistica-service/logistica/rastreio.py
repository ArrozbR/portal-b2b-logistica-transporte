"""Acompanhamento da entrega a partir dos eventos de rastreio (etapa 3).

    rastreio_atualizado ──► registrar_rastreio
        VIAGEM_ALOCADA      motorista, veículo, rota e coleta prevista; avisa comprador e fornecedor
        VIAGEM_RECUSADA     troca de transportadora (Logistica.trocar_transportadora)
        COLETA_REALIZADA    entrega vai a EM_TRANSITO; avisa os dois
        POSICAO, PARADA     posição, progresso e previsão
        PREVISAO_ATUALIZADA nova previsão; avisa o comprador do atraso
        OCORRENCIA          marca a entrega com ocorrência
        ENTREGA_REALIZADA   entrega vai a ENTREGUE; publica entrega_concluida, conta a pontualidade, avisa os dois

Ordem: o Kafka entrega em ordem os eventos de um mesmo pedido (chave
pedidoId). Mesmo assim, cada evento traz um número de `sequencia`, e um
evento com número menor ou igual ao último aplicado é ignorado. Assim, uma
mensagem repetida ou atrasada nunca faz o caminhão voltar no mapa.

Banco no modelo do grupo de Banco (L25): posição, progresso, última sequência,
ocorrência e pontualidade não têm coluna. Saem de logistica.evento_rastreio (cada
evento aplicado vira uma linha) e da data prevista da cotação (consultas.ENTREGAS).
Aqui só se grava o evento e o que não dá para calcular: status, motorista,
veículo, rota, coleta, previsão e a hora da entrega.
"""

import logging
from datetime import datetime

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from comum.db import buscar_um
from comum.eventos import EventoInvalido, validar_payload
from comum.ids import exigir_uuid
from comum.outbox import gravar_evento

from . import SCHEMA, SERVICO
from .consultas import ENTREGAS
from .notificacoes import (COMPRADOR, FORNECEDOR, notificar, texto_coleta_realizada, texto_entrega_realizada,
                           texto_motorista_escalado, texto_previsao_atualizada)
from .servico import Logistica, travar_pedido

log = logging.getLogger(__name__)

STATUS_FINAIS = ("ENTREGUE", "CANCELADA", "RECUSADA")


def _momento(texto: str | None) -> datetime | None:
    return datetime.fromisoformat(texto) if texto else None


class Rastreio:
    def __init__(self, logistica: Logistica):
        self.logistica = logistica

    async def registrar_rastreio(self, conn: AsyncConnection, envelope: dict) -> str:
        ev = validar_payload("rastreio_atualizado", envelope["payload"])
        exigir_uuid(ev["pedidoId"], "pedidoId")
        exigir_uuid(ev["entregaId"], "entregaId")
        # Pedido antes da linha da entrega, na mesma ordem do cancelamento: a viagem recusada pode
        # abrir uma nova rodada, e o cancelamento precisa ver essa rodada (RN-38).
        await travar_pedido(conn, ev["pedidoId"])
        await conn.execute("SELECT 1 FROM logistica.entrega WHERE id = %s FOR UPDATE", (ev["entregaId"],))
        entrega = await buscar_um(conn, f"""
            SELECT e.*, p.comprador_id, p.fornecedor_id, d.correlation_id
              FROM {ENTREGAS} e
              JOIN public.pedido p ON p.id = e.pedido_id
              JOIN logistica.solicitacao_frete_detalhe d ON d.solicitacao_frete_id = e.solicitacao_id
             WHERE e.id = %s
        """, (ev["entregaId"],))
        if entrega is None:
            raise EventoInvalido(f"Entrega desconhecida: {ev['entregaId']}")

        if ev["sequencia"] <= entrega["ultima_sequencia"]:
            log.info("Evento de rastreio antigo ou repetido, ignorado", extra={"dados": {
                "entregaId": ev["entregaId"], "sequencia": ev["sequencia"],
                "ultimaAplicada": entrega["ultima_sequencia"]}})
            return "ignorado"
        if entrega["status"] in STATUS_FINAIS:
            log.info("Evento de rastreio de entrega encerrada, ignorado", extra={"dados": {
                "entregaId": ev["entregaId"], "status": entrega["status"], "tipo": ev["tipo"]}})
            return "ignorado"

        posicao = ev.get("posicao") or {}
        await conn.execute("""
            INSERT INTO logistica.evento_rastreio (entrega_id, sequencia, tipo, descricao, lat, lon, progresso,
                                                   ocorrido_em, event_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (entrega["id"], ev["sequencia"], ev["tipo"], ev["descricao"], posicao.get("lat"), posicao.get("lon"),
              ev.get("progresso"), ev["ocorridoEm"], envelope["eventId"]))
        await conn.execute("UPDATE logistica.entrega SET atualizado_em = now() WHERE id = %s", (entrega["id"],))

        tratar = {
            "VIAGEM_ALOCADA": self._alocada,
            "VIAGEM_RECUSADA": self._recusada,
            "COLETA_REALIZADA": self._coletada,
            "POSICAO": self._posicao,
            "PARADA": self._posicao,
            "PREVISAO_ATUALIZADA": self._previsao,
            "OCORRENCIA": self._ocorrencia,
            "ENTREGA_REALIZADA": self._entregue,
        }[ev["tipo"]]
        await tratar(conn, entrega, ev)
        log.info("Rastreio aplicado", extra={"dados": {
            "entregaId": entrega["id"], "pedidoId": entrega["pedido_id"], "tipo": ev["tipo"],
            "sequencia": ev["sequencia"], "progresso": ev.get("progresso")}})
        return ev["tipo"]

    # ------------------------------------------------------------------ cada tipo de evento
    async def _alocada(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        # Nome e telefone da transportadora vêm de public.empresa (consultas.ENTREGAS).
        await conn.execute("""
            UPDATE logistica.entrega
               SET status = 'AGUARDANDO_COLETA', motorista_nome = %s, motorista_telefone = %s,
                   motorista_cnh_mascarada = %s, veiculo_placa = %s, veiculo_tipo = %s, rota = %s,
                   coleta_prevista = %s, previsao_chegada = %s
             WHERE id = %s
        """, (ev["motorista"]["nome"], ev["motorista"].get("telefone"), ev["motorista"].get("cnhMascarada"),
              ev["veiculo"]["placa"], ev["veiculo"]["tipo"], Jsonb(ev["rota"]), ev["coletaPrevista"],
              ev["previsaoChegada"], entrega["id"]))
        await self._avisar(conn, entrega, (COMPRADOR, FORNECEDOR), "MOTORISTA_ESCALADO",
                           texto_motorista_escalado(entrega["pedido_id"], ev["motorista"]["nome"],
                                                    ev["veiculo"]["placa"], _momento(ev["coletaPrevista"])))

    async def _recusada(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        await self.logistica.trocar_transportadora(conn, entrega)

    async def _coletada(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        await conn.execute("UPDATE logistica.entrega SET status = 'EM_TRANSITO', coletada_em = %s WHERE id = %s",
                           (ev["ocorridoEm"], entrega["id"]))
        previsao = _momento(ev.get("previsaoChegada")) or entrega["previsao_chegada"]
        await self._avisar(conn, entrega, (COMPRADOR, FORNECEDOR), "COLETA_REALIZADA",
                           texto_coleta_realizada(entrega["pedido_id"], previsao))

    async def _posicao(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        # Posição e progresso já estão no evento_rastreio gravado acima.
        await conn.execute("UPDATE logistica.entrega SET previsao_chegada = %s WHERE id = %s",
                           (ev["previsaoChegada"], entrega["id"]))

    async def _previsao(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        await self._posicao(conn, entrega, ev)
        anterior = _momento(ev.get("previsaoAnterior")) or entrega["previsao_chegada"]
        await self._avisar(conn, entrega, (COMPRADOR,), "PREVISAO_ATUALIZADA",
                           texto_previsao_atualizada(entrega["pedido_id"], anterior, _momento(ev["previsaoChegada"])))

    async def _ocorrencia(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        """Nada a gravar: o evento_rastreio do tipo OCORRENCIA já marca a entrega (consultas.ENTREGAS)."""

    async def _entregue(self, conn: AsyncConnection, entrega: dict, ev: dict) -> None:
        # No prazo e atraso não têm coluna: saem de entregue_em e da data prevista da cotação, com a
        # mesma regra do transportadoras-service (consultas.ENTREGAS). Por isso, a pontualidade da
        # transportadora (comparação e desempate) também não precisa de tabela (consultas.PONTUALIDADE).
        await conn.execute("UPDATE logistica.entrega SET status = 'ENTREGUE', entregue_em = %s WHERE id = %s",
                           (ev["ocorridoEm"], entrega["id"]))

        payload = {
            "pedidoId": entrega["pedido_id"],
            "entregaId": entrega["id"],
            "transportadoraId": entrega["transportadora_id"],
            "entregueEm": ev["ocorridoEm"],
            "prazoPrometido": entrega["prazo_prometido"].isoformat() if entrega["prazo_prometido"] else None,
            "noPrazo": ev["noPrazo"],
            "atrasoHoras": ev["atrasoHoras"],
        }
        validar_payload("entrega_concluida", payload)
        await gravar_evento(conn, SCHEMA, SERVICO, "entrega_concluida", entrega["pedido_id"], payload,
                            entrega["correlation_id"])
        await self._avisar(conn, entrega, (COMPRADOR, FORNECEDOR), "ENTREGA_REALIZADA",
                           texto_entrega_realizada(entrega["pedido_id"], _momento(ev["ocorridoEm"]),
                                                   ev["noPrazo"], ev["atrasoHoras"]))

    async def _avisar(self, conn: AsyncConnection, entrega: dict, papeis: tuple[str, ...], tipo: str,
                      texto: tuple[str, str]) -> None:
        agora = await self.logistica.relogio.agora(conn)
        empresas = {COMPRADOR: entrega["comprador_id"], FORNECEDOR: entrega["fornecedor_id"]}
        for papel in papeis:
            await notificar(conn, empresa_id=empresas[papel], papel=papel, tipo=tipo, texto=texto,
                            pedido_id=entrega["pedido_id"], solicitacao_id=entrega["solicitacao_id"], agora=agora)
