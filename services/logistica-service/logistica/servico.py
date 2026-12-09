"""Regras de negócio da logística.

Fluxo:
    pedido_criado ──► abrir_solicitacao ──► solicitacao_frete_criada
        (sem comprador ou destino, pedido de leilão: fica em pedido_aguardando, D26)
    pedido_atualizado com comprador e destino (fechamento do leilão) ──► abre a solicitação
    cotacao_recebida ──► registrar_cotacao (a primeira avisa o comprador)
    rodada de 10 s sem cotação ──► SEM_COTACAO (avisa comprador e fornecedor)
    comprador escolhe, clica em "automático" ou o prazo de 12 h vence
        ──► escolher ──► frete_selecionado
    prazo de 12 h vence sem cotação, ou ninguém tem frota ──► frete_indisponivel
        ──► nova rodada: outra solicitação para o mesmo pedido (D27; o pedido não é cancelado)
    pedido_atualizado CANCELADO ──► cancelar_pedido (atualizar_pedido decide entre os dois casos)
    administrador ajusta o relógio ──► relogio_ajustado

Todas as funções recebem a conexão `conn` já dentro de uma transação. Quem
chama (consumidor, rotina de prazos ou rota da API) faz o commit; se qualquer
coisa falhar, nada é gravado, nem o evento na outbox nem a notificação.

Banco no modelo do grupo de Banco (L25): a solicitação é gravada em
public.solicitacao_frete + logistica.solicitacao_frete_detalhe, e lida pelas
subconsultas de consultas.py, com as mesmas colunas de antes.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from comum.db import BancoDeDados, buscar_todos, buscar_um
from comum.erros import Problema
from comum.eventos import EventoInvalido, validar_payload
from comum.geo import Cidade, buscar_cidade, distancia_estrada_km, proximo_dia_util
from comum.ids import exigir_uuid
from comum.logs import correlacao
from comum.outbox import gravar_evento
from comum.relogio import EstadoRelogio, Relogio, gravar_estado, reajustar

from . import SCHEMA, SERVICO
from .consultas import COTACOES, PONTUALIDADE, SOLICITACOES, STATUS_DA_LOGISTICA
from .pedidos import dados_do_fechamento, faltando_para_o_frete, mesclar
from .notificacoes import (COMPRADOR, FORNECEDOR, notificar, texto_cotacoes_disponiveis, texto_frete_escolhido,
                           texto_frete_indisponivel, texto_sem_cotacao, texto_sem_transportadora,
                           texto_transportadora_trocada)
from .regras import CASAS_DO_PESO, CotacaoCandidata, escolher_automaticamente, peso_dentro_das_casas

log = logging.getLogger(__name__)

ESCOLHA_COMPRADOR = "ESCOLHA_COMPRADOR"
AUTOMATICO = "AUTOMATICO_MENOR_PRECO"

STATUS_ABERTOS = ("ABERTA", "COTADA", "SEM_COTACAO")
STATUS_ENTREGA_ATIVA = ("AGUARDANDO_ALOCACAO", "AGUARDANDO_COLETA", "EM_TRANSITO")
TIPOS_DE_CARGA = ("GRANEL", "REFRIGERADO", "CARGA_SECA", "PERIGOSO")


async def solicitacao_completa(conn: AsyncConnection, solicitacao_id: str, travar: bool = False) -> dict | None:
    """A solicitação com as colunas de antes (consultas.SOLICITACOES).

    `travar`: trava a linha de public.solicitacao_frete até o fim da transação (FOR UPDATE), para
    a cotação, a escolha e a troca de transportadora não se cruzarem.
    """
    if travar:
        await conn.execute("SELECT 1 FROM public.solicitacao_frete WHERE id = %s FOR UPDATE", (solicitacao_id,))
    return await buscar_um(conn, f"SELECT * FROM {SOLICITACOES} s WHERE s.id = %s", (solicitacao_id,))


@dataclass(frozen=True)
class Prazos:
    rodada_segundos: int = 10          # rodada automática (tempo do kit), em HORA REAL
    decisao_segundos: int = 12 * 3600  # prazo para o comprador decidir (D4), no relógio do módulo


async def travar_pedido(conn: AsyncConnection, pedido_id: str) -> None:
    """Trava o pedido até o fim da transação (RN-38 da ESP-LOG-001).

    O `pedido_criado`, o `pedido_atualizado` (fechamento ou cancelamento) e o `rastreio_atualizado`
    de um mesmo pedido chegam por tópicos diferentes e podem ser tratados ao mesmo tempo pelas duas
    cópias. Sem a trava, a abertura do frete e o cancelamento conferiam a situação antes de a outra
    transação gravar, e o pedido ficava cancelado com a solicitação ABERTA (achado do QA, 30/11/2026).

    É uma trava consultiva do Postgres (`pg_advisory_xact_lock`), presa à transação: sai sozinha no
    commit ou no rollback e vale para as duas cópias, porque fica no banco. Quem a usa trava o pedido
    ANTES de qualquer linha, sempre na mesma ordem, para não haver espera cruzada.
    """
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"pedido:{pedido_id}",))


async def tentar_travar_pedido(conn: AsyncConnection, pedido_id: str) -> bool:
    """Como `travar_pedido`, mas sem esperar: devolve False se outra transação está com o pedido.

    Para quem já travou uma linha antes de saber o pedido (a rotina de prazos): esperar ali poderia
    cruzar com um cancelamento que trava o pedido e espera a mesma linha.
    """
    linha = await buscar_um(conn, "SELECT pg_try_advisory_xact_lock(hashtext(%s)) AS travou", (f"pedido:{pedido_id}",))
    return bool(linha["travou"])


def iso(momento: datetime) -> str:
    return momento.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def agora_real() -> datetime:
    return datetime.now(timezone.utc)


class Logistica:
    def __init__(self, relogio: Relogio, prazos: Prazos):
        self.relogio = relogio
        self.prazos = prazos

    # ------------------------------------------------------------------ pedido_criado
    async def abrir_solicitacao(self, conn: AsyncConnection, envelope: dict) -> str | None:
        """pedido_criado. Com comprador e destino, abre a solicitação; sem eles (leilão), espera o fechamento."""
        pedido = validar_payload("pedido_criado", envelope["payload"])
        exigir_uuid(pedido["pedidoId"], "pedidoId")  # no banco do grupo de Banco, todo id é UUID (L25)
        self._conferir_cidades(pedido)
        await travar_pedido(conn, pedido["pedidoId"])  # antes de olhar o cancelamento (RN-38)
        if await self._cancelado(conn, pedido["pedidoId"]):
            return None
        aguardando = await buscar_um(conn, "SELECT 1 FROM logistica.pedido_aguardando WHERE pedido_id = %s",
                                     (pedido["pedidoId"],))
        if not aguardando and not faltando_para_o_frete(pedido):
            return await self._abrir(conn, pedido, envelope.get("correlationId"))
        return await self._juntar(conn, pedido["pedidoId"], pedido=pedido, correlation_id=envelope.get("correlationId"))

    @staticmethod
    def _conferir_cidades(dados: dict) -> None:
        """Cidade fora da lista ou peso com mais casas do que o contrato nunca vão dar certo: DLT direto."""
        for campo in ("origem", "destino"):
            local = dados.get(campo)
            if local and buscar_cidade(local["cidade"], local["uf"]) is None:
                raise EventoInvalido(f"Cidade de {campo} desconhecida: {local}")
        # O contrato de Pedidos manda o peso com até 3 casas (gramas), e o banco guarda 3. Mais que
        # isso falharia no banco e seria tentado três vezes à toa antes de ir para a DLT (RN-01).
        peso = dados.get("pesoKg")
        if peso is not None and not peso_dentro_das_casas(peso):
            raise EventoInvalido(f"pesoKg com mais de {CASAS_DO_PESO} casas decimais: {peso}")

    async def _cancelado(self, conn: AsyncConnection, pedido_id: str) -> bool:
        if await buscar_um(conn, "SELECT 1 FROM logistica.pedido_cancelado WHERE pedido_id = %s", (pedido_id,)):
            log.info("Pedido já tinha sido cancelado; solicitação não aberta", extra={"dados": {"pedidoId": pedido_id}})
            return True
        return False

    async def _juntar(self, conn: AsyncConnection, pedido_id: str, *, pedido: dict | None = None,
                      fechamento: dict | None = None, correlation_id: str | None = None) -> str | None:
        """Guarda o pedido ou o fechamento e abre a solicitação quando os dois se completam (D26).

        A linha é travada (FOR UPDATE): o pedido_criado e o pedido_atualizado vêm de tópicos
        diferentes e podem ser consumidos ao mesmo tempo pelas duas cópias.
        """
        await conn.execute("""
            INSERT INTO logistica.pedido_aguardando (pedido_id, correlation_id) VALUES (%s, %s)
            ON CONFLICT (pedido_id) DO NOTHING
        """, (pedido_id, correlation_id))
        linha = await buscar_um(conn, """
            SELECT pedido, fechamento, correlation_id FROM logistica.pedido_aguardando
             WHERE pedido_id = %s FOR UPDATE
        """, (pedido_id,))
        guardado = pedido if pedido is not None else linha["pedido"]
        juntado = mesclar(linha["fechamento"] or {}, fechamento or {})
        # O correlationId que vale é o do pedido_criado: todo evento do pedido leva o mesmo.
        cid = correlation_id if pedido is not None else (linha["correlation_id"] or correlation_id)
        await conn.execute("""
            UPDATE logistica.pedido_aguardando
               SET pedido = %s, fechamento = %s, correlation_id = %s, atualizado_em = now()
             WHERE pedido_id = %s
        """, (Jsonb(guardado) if guardado is not None else None, Jsonb(juntado) if juntado else None, cid, pedido_id))

        if guardado is None:
            log.info("Fechamento chegou antes do pedido; guardado", extra={"dados": {"pedidoId": pedido_id}})
            return "aguardando_pedido"
        dados = mesclar(guardado, juntado)
        faltando = faltando_para_o_frete(dados)
        if faltando:
            log.info("Pedido aguardando o fechamento do leilão", extra={"dados": {
                "pedidoId": pedido_id, "faltando": faltando}})
            return "aguardando_fechamento"
        await conn.execute("DELETE FROM logistica.pedido_aguardando WHERE pedido_id = %s", (pedido_id,))
        return await self._abrir(conn, dados, cid)

    async def _abrir(self, conn: AsyncConnection, pedido: dict, correlation_id: str | None,
                     rodada: int = 1) -> str | None:
        """Abre a solicitação de frete de um pedido que já tem comprador e destino.

        `rodada` 1 é a primeira solicitação do pedido; as seguintes vêm do frete indisponível (D27).
        """
        origem = buscar_cidade(pedido["origem"]["cidade"], pedido["origem"]["uf"])
        destino = buscar_cidade(pedido["destino"]["cidade"], pedido["destino"]["uf"])
        if origem is None:
            raise EventoInvalido(f"Cidade de origem desconhecida: {pedido['origem']}")
        if destino is None:
            raise EventoInvalido(f"Cidade de destino desconhecida: {pedido['destino']}")

        # Uma solicitação por rodada (antes, a restrição UNIQUE (pedido_id, rodada); a 010 não tem a
        # coluna rodada). Quem chama já travou o pedido (RN-38), então contar e gravar não se cruzam
        # com outro evento do mesmo pedido.
        existentes = (await buscar_um(conn, "SELECT count(*) AS n FROM public.solicitacao_frete WHERE pedido_id = %s",
                                      (pedido["pedidoId"],)))["n"]
        if existentes >= rodada:
            # Outro evento (com outro eventId) para o mesmo pedido, ou a mesma rodada aberta duas
            # vezes: não abre duas solicitações.
            log.info("Pedido já tem solicitação de frete nesta rodada", extra={"dados": {
                "pedidoId": pedido["pedidoId"], "rodada": rodada}})
            return None

        carga = await self._pedido_no_public(conn, pedido["pedidoId"])
        agora = await self.relogio.agora(conn)
        solicitacao_id = str(uuid.uuid4())
        distancia = distancia_estrada_km(origem, destino)
        coleta = proximo_dia_util(agora.date())
        rodada_ate = agora_real() + timedelta(seconds=self.prazos.rodada_segundos)
        prazo_decisao = agora + timedelta(seconds=self.prazos.decisao_segundos)

        origem_id = await self._endereco(conn, carga["fornecedor_id"], origem, "COLETA")
        destino_id = await self._endereco(conn, carga["comprador_id"], destino, "ENTREGA",
                                          preferido=carga["endereco_destino_id"])
        await conn.execute("""
            INSERT INTO public.solicitacao_frete (id, pedido_id, origem_id, destino_id, status, data_solicitacao,
                                                  data_limite)
            VALUES (%s, %s, %s, %s, 'ABERTA', %s, %s)
        """, (solicitacao_id, pedido["pedidoId"], origem_id, destino_id, agora, prazo_decisao))
        await conn.execute("""
            INSERT INTO logistica.solicitacao_frete_detalhe (solicitacao_frete_id, peso_kg, distancia_km,
                                                             data_entrega_desejada, rodada_ate, correlation_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (solicitacao_id, pedido["pesoKg"], distancia, pedido.get("dataEntregaDesejada"), rodada_ate,
              correlation_id))

        await gravar_evento(conn, SCHEMA, SERVICO, "solicitacao_frete_criada", solicitacao_id, {
            "solicitacaoFreteId": solicitacao_id,
            "pedidoId": pedido["pedidoId"],
            "produtoId": carga["produto_id"],
            "produtoNome": carga["produto_nome"],
            "compradorId": carga["comprador_id"],
            "fornecedorId": carga["fornecedor_id"],
            "tipoCarga": carga["tipo_carga"],
            "pesoKg": float(pedido["pesoKg"]),
            "origem": {"cidade": origem.nome, "uf": origem.uf, "lat": origem.lat, "lon": origem.lon},
            "destino": {"cidade": destino.nome, "uf": destino.uf, "lat": destino.lat, "lon": destino.lon},
            "distanciaKm": distancia,
            "dataColetaPrevista": coleta.isoformat(),
            "prazoDecisaoEm": iso(prazo_decisao),
            # Até quando o comprador quer a carga (opcional): a transportadora vê na tela de cotação.
            "dataEntregaDesejada": _data_iso(pedido.get("dataEntregaDesejada")),
            "rodada": rodada,
            "status": "ABERTA",
        }, correlation_id)
        log.info("Solicitação de frete aberta", extra={"dados": {
            "solicitacaoFreteId": solicitacao_id, "pedidoId": pedido["pedidoId"], "rodada": rodada,
            "origem": f"{origem.nome}/{origem.uf}", "destino": f"{destino.nome}/{destino.uf}",
            "distanciaKm": distancia}})
        return solicitacao_id

    @staticmethod
    async def _pedido_no_public(conn: AsyncConnection, pedido_id: str) -> dict:
        """O pedido em public.pedido, gravado pelo grupo de Pedidos antes de publicar o evento (L25).

        Comprador, fornecedor, produto e valor da carga vêm daqui; o tipo de carga, do produto.
        Sem o pedido (ou com o produto sem tipo de transporte), não há como abrir a solicitação,
        e tentar de novo não resolve: o evento vai para a DLT.
        """
        carga = await buscar_um(conn, """
            SELECT p.comprador_id, p.fornecedor_id, p.produto_id, p.endereco_destino_id, pr.nome AS produto_nome,
                   upper(pr.tipo_transporte_necessario) AS tipo_carga
              FROM public.pedido p JOIN public.produto pr ON pr.id = p.produto_id
             WHERE p.id = %s
        """, (pedido_id,))
        if carga is None:
            raise EventoInvalido(f"O pedido {pedido_id} não existe em public.pedido (o grupo de Pedidos grava "
                                 "o pedido antes de publicar o evento)")
        if carga["tipo_carga"] not in TIPOS_DE_CARGA:
            raise EventoInvalido(f"O produto {carga['produto_id']} não tem um tipo de transporte válido em "
                                 f"public.produto: {carga['tipo_carga']!r}")
        return carga

    @staticmethod
    async def _endereco(conn: AsyncConnection, empresa_id: str, cidade: Cidade, tipo: str,
                        preferido: str | None = None) -> str:
        """O endereço da empresa na cidade, com latitude e longitude; sem ele, grava um (L25).

        public.solicitacao_frete exige origem_id e destino_id (public.endereco). A origem é um
        endereço do fornecedor; o destino, um do comprador, de preferência o do pedido
        (`preferido`, public.pedido.endereco_destino_id). O endereço precisa das coordenadas para o
        mapa e a rota; o que o grupo de Pedidos grava vem sem elas, então, nesse caso, a logística
        grava outro endereço do comprador na mesma cidade, com as coordenadas da tabela de cidades.
        """
        linha = await buscar_um(conn, """
            SELECT id FROM public.endereco
             WHERE empresa_id = %s AND lower(cidade) = lower(%s) AND estado = %s
               AND latitude IS NOT NULL AND longitude IS NOT NULL
             ORDER BY (id = %s) IS TRUE DESC, principal DESC, id
             LIMIT 1
        """, (empresa_id, cidade.nome, cidade.uf, preferido))
        if linha is not None:
            return linha["id"]
        nova = await buscar_um(conn, """
            INSERT INTO public.endereco (empresa_id, tipo, cidade, estado, latitude, longitude)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
        """, (empresa_id, tipo, cidade.nome, cidade.uf, cidade.lat, cidade.lon))
        return nova["id"]

    async def _reabrir(self, conn: AsyncConnection, anterior: dict) -> str | None:
        """Frete indisponível: abre a próxima rodada para o mesmo pedido (D27).

        O grupo de Pedidos não cancela o pedido nesse caso (a venda já foi concluída e o
        estoque já teve baixa; ESP-PED-001, RN-22 e D-05): ele espera uma nova
        `solicitacao_frete_criada`. A carga é a mesma; prazos, coleta e rodada de 10 s
        recomeçam agora. Roda na mesma transação do `frete_indisponivel`.
        """
        pedido = pedido_da_solicitacao(anterior)
        return await self._abrir(conn, pedido, anterior["correlation_id"], rodada=anterior["rodada"] + 1)

    # ------------------------------------------------------------------ cotacao_recebida
    async def registrar_cotacao(self, conn: AsyncConnection, envelope: dict) -> str:
        cotacao = validar_payload("cotacao_recebida", envelope["payload"])
        exigir_uuid(cotacao["solicitacaoFreteId"], "solicitacaoFreteId")
        exigir_uuid(cotacao["cotacaoId"], "cotacaoId")

        # FOR UPDATE: trava a solicitação para a cotação e a escolha não se cruzarem.
        solicitacao = await solicitacao_completa(conn, cotacao["solicitacaoFreteId"], travar=True)
        if solicitacao is None:
            raise EventoInvalido(f"Solicitação desconhecida: {cotacao['solicitacaoFreteId']}")

        # Uma cotação por transportadora em cada solicitação (RN-07). O transportadoras-service já dá
        # o mesmo id às duas (o id é calculado da solicitação e da transportadora); isto cobre uma linha
        # gravada por outro caminho. A solicitação está travada, então duas cotações não se cruzam aqui.
        repetida = await buscar_um(conn, f"""
            SELECT ja.id FROM public.cotacao_frete nova
              JOIN public.cotacao_frete ja ON ja.solicitacao_frete_id = nova.solicitacao_frete_id
                                          AND ja.transportadora_id = nova.transportadora_id AND ja.id <> nova.id
             WHERE nova.id = %s AND nova.status = 'EMITIDA' AND ja.status IN {STATUS_DA_LOGISTICA}
             LIMIT 1
        """, (cotacao["cotacaoId"],))
        if repetida:
            log.info("Transportadora já cotou esta solicitação; segunda cotação ignorada", extra={"dados": {
                "cotacaoId": cotacao["cotacaoId"], "primeira": repetida["id"]}})
            return "REPETIDA"

        aberta = solicitacao["status"] in STATUS_ABERTOS
        status = "VALIDA" if aberta else "RECUSADA_TARDE"
        agora = await self.relogio.agora(conn)
        # A cotação já está em public.cotacao_frete: o transportadoras-service a grava (status EMITIDA)
        # na mesma transação em que publica o cotacao_recebida (L25). Aqui a logística a aceita ou recusa.
        recebida = await conn.execute("""
            UPDATE public.cotacao_frete SET status = %s
             WHERE id = %s AND solicitacao_frete_id = %s AND status = 'EMITIDA'
        """, (status, cotacao["cotacaoId"], cotacao["solicitacaoFreteId"]))
        if recebida.rowcount == 0:
            anterior = await buscar_um(conn, "SELECT status FROM public.cotacao_frete WHERE id = %s",
                                       (cotacao["cotacaoId"],))
            if anterior is None:
                raise EventoInvalido(f"Cotação desconhecida em public.cotacao_frete: {cotacao['cotacaoId']}")
            log.info("Cotação já recebida antes", extra={"dados": {
                "cotacaoId": cotacao["cotacaoId"], "situacao": anterior["status"]}})
            return anterior["status"]

        if aberta and solicitacao["status"] != "COTADA":
            mudou = await conn.execute(
                "UPDATE public.solicitacao_frete SET status = 'COTADA' "
                "WHERE id = %s AND status IN ('ABERTA', 'SEM_COTACAO')", (solicitacao["id"],))
            if mudou.rowcount == 1:  # primeira cotação: avisa o comprador
                await notificar(conn, empresa_id=solicitacao["comprador_id"], papel=COMPRADOR,
                                tipo="COTACOES_DISPONIVEIS",
                                texto=texto_cotacoes_disponiveis(solicitacao["pedido_id"],
                                                                 solicitacao["prazo_decisao_em"]),
                                pedido_id=solicitacao["pedido_id"], solicitacao_id=solicitacao["id"], agora=agora)

        log.info("Cotação recebida", extra={"dados": {
            "solicitacaoFreteId": cotacao["solicitacaoFreteId"], "transportadoraId": cotacao["transportadoraId"],
            "preco": cotacao["preco"], "prazoDias": cotacao["prazoDias"], "situacao": status}})
        return status

    # ------------------------------------------------------------------ escolha do frete
    async def escolher(self, conn: AsyncConnection, solicitacao_id: str, cotacao_id: str | None,
                       criterio: str, escolhida_por: str | None = None, pelo_comprador: bool = False) -> dict:
        """Escolhe o frete. Sem `cotacao_id`, aplica a regra automática.

        `escolhida_por` é o usuário que escolheu (None = rotina de prazos); `pelo_comprador`
        diz se foi o próprio comprador (aí ele não precisa ser avisado).

        Garantia de escolha única (arquitetura, seção 11.1): a gravação só muda
        o status se ele ainda for COTADA. Quem chegar depois recebe 409.
        """
        solicitacao = await solicitacao_completa(conn, solicitacao_id, travar=True)
        if solicitacao is None:
            raise Problema(404, "SOLICITACAO_NAO_ENCONTRADA", "Solicitação não encontrada",
                           f"Não existe solicitação de frete {solicitacao_id}.")
        self._conferir_status_para_escolha(solicitacao)

        agora = await self.relogio.agora(conn)
        if criterio == ESCOLHA_COMPRADOR and agora > solicitacao["prazo_decisao_em"]:
            raise Problema(409, "PRAZO_DE_ESCOLHA_ENCERRADO", "Prazo de escolha encerrado",
                           "O prazo para escolher uma cotação acabou; o frete será escolhido pela regra automática.")

        linhas = await self._cotacoes_validas(conn, solicitacao_id)
        cotacoes = {l["id"]: l for l in linhas}
        candidatas = [CotacaoCandidata(l["id"], l["transportadora_id"], l["preco"], l["prazo_dias"]) for l in linhas]
        if cotacao_id is not None:
            if cotacao_id not in cotacoes:
                raise Problema(404, "COTACAO_NAO_ENCONTRADA", "Cotação não encontrada",
                               f"A cotação {cotacao_id} não é uma cotação válida desta solicitação.")
            vencedora_id = cotacao_id
        else:
            vencedora_id = escolher_automaticamente(candidatas, await self._pontualidade(conn)).id
        vencedora = cotacoes[vencedora_id]

        alterada = await conn.execute(
            "UPDATE public.solicitacao_frete SET status = 'SELECIONADA' WHERE id = %s AND status = 'COTADA'",
            (solicitacao_id,))
        if alterada.rowcount != 1:
            raise Problema(409, "FRETE_JA_ESCOLHIDO", "Frete já escolhido",
                           f"A solicitação {solicitacao_id} já teve o frete escolhido.")
        await conn.execute("""
            UPDATE logistica.solicitacao_frete_detalhe
               SET cotacao_escolhida_id = %s, criterio = %s, escolhida_por = %s, escolhida_em = %s
             WHERE solicitacao_frete_id = %s
        """, (vencedora_id, criterio, escolhida_por, agora, solicitacao_id))

        payload = await self._criar_entrega_e_publicar(conn, solicitacao, vencedora, criterio, tentativa=1)

        texto = texto_frete_escolhido(solicitacao["pedido_id"], vencedora["transportadora_nome"]
                                      or vencedora["transportadora_id"], vencedora["preco"],
                                      vencedora["prazo_dias"], automatico=criterio == AUTOMATICO)
        destinatarios = [(solicitacao["fornecedor_id"], FORNECEDOR)]
        if not pelo_comprador:  # rotina de prazos ou administrador: o comprador precisa ser avisado
            destinatarios.append((solicitacao["comprador_id"], COMPRADOR))
        for empresa_id, papel in destinatarios:
            await notificar(conn, empresa_id=empresa_id, papel=papel, tipo="FRETE_ESCOLHIDO", texto=texto,
                            pedido_id=solicitacao["pedido_id"], solicitacao_id=solicitacao_id, agora=agora)

        log.info("Frete escolhido", extra={"dados": {
            "solicitacaoFreteId": solicitacao_id, "pedidoId": solicitacao["pedido_id"],
            "transportadoraId": vencedora["transportadora_id"], "preco": float(vencedora["preco"]),
            "criterio": criterio, "escolhidaPor": escolhida_por, "cotacoesConsideradas": len(candidatas)}})
        return {**payload, "transportadoraNome": vencedora["transportadora_nome"]}

    async def _criar_entrega_e_publicar(self, conn: AsyncConnection, solicitacao: dict, cotacao: dict,
                                        criterio: str, tentativa: int) -> dict:
        """Cria a entrega da cotação escolhida e grava o frete_selecionado na outbox."""
        entrega_id = str(uuid.uuid4())
        # Pedido, transportadora e prazo prometido não têm coluna na 010: saem da solicitação e da cotação.
        await conn.execute("""
            INSERT INTO logistica.entrega (id, solicitacao_id, tentativa, cotacao_id, status)
            VALUES (%s, %s, %s, %s, 'AGUARDANDO_ALOCACAO')
        """, (entrega_id, solicitacao["id"], tentativa, cotacao["id"]))

        data_prevista = cotacao["data_entrega_prevista"]
        payload = {
            "pedidoId": solicitacao["pedido_id"],
            "solicitacaoFreteId": solicitacao["id"],
            "entregaId": entrega_id,
            "tentativa": tentativa,
            "cotacaoId": cotacao["id"],
            "transportadoraId": cotacao["transportadora_id"],
            "preco": float(cotacao["preco"]),
            "prazoDias": cotacao["prazo_dias"],
            "dataEntregaPrevista": data_prevista.isoformat() if data_prevista else None,
            "criterio": criterio,
            "status": "FRETE_SELECIONADO",
        }
        validar_payload("frete_selecionado", payload)
        await gravar_evento(conn, SCHEMA, SERVICO, "frete_selecionado", solicitacao["pedido_id"], payload,
                            solicitacao["correlation_id"])
        return payload

    # ------------------------------------------------------------------ viagem recusada (D20)
    async def trocar_transportadora(self, conn: AsyncConnection, entrega: dict) -> str:
        """A transportadora escolhida recusou a viagem (sem motorista ou caminhão livre).

        Passa para a próxima cotação pela regra automática. Sem cotação
        restante, o frete fica indisponível. A troca é uma gravação condicional
        (`WHERE cotacao_escolhida_id = <cotação recusada>`): se a mesma recusa
        chegar duas vezes, a segunda não troca de novo.
        """
        await conn.execute("UPDATE logistica.entrega SET status = 'RECUSADA', atualizado_em = now() WHERE id = %s",
                           (entrega["id"],))
        await conn.execute("UPDATE public.cotacao_frete SET status = 'VIAGEM_RECUSADA' WHERE id = %s",
                           (entrega["cotacao_id"],))
        solicitacao = await solicitacao_completa(conn, entrega["solicitacao_id"], travar=True)
        agora = await self.relogio.agora(conn)
        linhas = await self._cotacoes_validas(conn, solicitacao["id"])
        destinatarios = ((solicitacao["comprador_id"], COMPRADOR), (solicitacao["fornecedor_id"], FORNECEDOR))

        if not linhas:
            alterada = await conn.execute("""
                UPDATE public.solicitacao_frete sf SET status = 'INDISPONIVEL'
                  FROM logistica.solicitacao_frete_detalhe d
                 WHERE sf.id = %s AND d.solicitacao_frete_id = sf.id
                   AND sf.status = 'SELECIONADA' AND d.cotacao_escolhida_id = %s
            """, (solicitacao["id"], entrega["cotacao_id"]))
            if alterada.rowcount == 1:
                await self._publicar_frete_indisponivel(conn, solicitacao, "SEM_TRANSPORTADORA_DISPONIVEL",
                                                        "Nenhuma transportadora que cotou tem frota livre", agora)
                for empresa_id, papel in destinatarios:
                    await notificar(conn, empresa_id=empresa_id, papel=papel, tipo="FRETE_INDISPONIVEL",
                                    texto=texto_sem_transportadora(solicitacao["pedido_id"]),
                                    pedido_id=solicitacao["pedido_id"], solicitacao_id=solicitacao["id"], agora=agora)
                await self._reabrir(conn, solicitacao)
            return "indisponivel"

        candidatas = [CotacaoCandidata(l["id"], l["transportadora_id"], l["preco"], l["prazo_dias"]) for l in linhas]
        nova_id = escolher_automaticamente(candidatas, await self._pontualidade(conn)).id
        nova = next(l for l in linhas if l["id"] == nova_id)
        alterada = await conn.execute("""
            UPDATE logistica.solicitacao_frete_detalhe d SET cotacao_escolhida_id = %s, criterio = %s
              FROM public.solicitacao_frete sf
             WHERE d.solicitacao_frete_id = %s AND sf.id = d.solicitacao_frete_id
               AND sf.status = 'SELECIONADA' AND d.cotacao_escolhida_id = %s
        """, (nova_id, AUTOMATICO, solicitacao["id"], entrega["cotacao_id"]))
        if alterada.rowcount != 1:
            log.info("Troca de transportadora já feita antes", extra={"dados": {"entregaId": entrega["id"]}})
            return "ja_trocada"

        await self._criar_entrega_e_publicar(conn, solicitacao, nova, AUTOMATICO, tentativa=entrega["tentativa"] + 1)
        texto = texto_transportadora_trocada(solicitacao["pedido_id"], entrega["transportadora_nome"]
                                             or entrega["transportadora_id"], nova["transportadora_nome"]
                                             or nova["transportadora_id"], nova["preco"], nova["prazo_dias"])
        for empresa_id, papel in destinatarios:
            await notificar(conn, empresa_id=empresa_id, papel=papel, tipo="TRANSPORTADORA_TROCADA", texto=texto,
                            pedido_id=solicitacao["pedido_id"], solicitacao_id=solicitacao["id"], agora=agora)
        log.warning("Transportadora trocada após recusa da viagem", extra={"dados": {
            "pedidoId": solicitacao["pedido_id"], "recusou": entrega["transportadora_id"],
            "nova": nova["transportadora_id"], "tentativa": entrega["tentativa"] + 1}})
        return "trocada"

    async def _publicar_frete_indisponivel(self, conn: AsyncConnection, solicitacao: dict, motivo: str,
                                           detalhe: str, agora: datetime) -> None:
        payload = {"pedidoId": solicitacao["pedido_id"], "solicitacaoFreteId": solicitacao["id"],
                   "motivo": motivo, "detalhe": detalhe, "ocorridoEm": iso(agora)}
        validar_payload("frete_indisponivel", payload)
        await gravar_evento(conn, SCHEMA, SERVICO, "frete_indisponivel", solicitacao["pedido_id"], payload,
                            solicitacao["correlation_id"])

    @staticmethod
    def _conferir_status_para_escolha(solicitacao: dict) -> None:
        status = solicitacao["status"]
        if status == "COTADA":
            return
        if status == "SELECIONADA":
            raise Problema(409, "FRETE_JA_ESCOLHIDO", "Frete já escolhido",
                           f"A solicitação {solicitacao['id']} já teve o frete escolhido.")
        if status in ("ABERTA", "SEM_COTACAO"):
            raise Problema(409, "SEM_COTACAO_PARA_ESCOLHER", "Ainda não há cotação",
                           "Nenhuma transportadora cotou esta solicitação ainda.")
        raise Problema(409, "SOLICITACAO_ENCERRADA", "Solicitação encerrada",
                       f"A solicitação está {status} e não aceita mais escolha de frete.")

    async def _pontualidade(self, conn: AsyncConnection) -> dict[str, float]:
        """Parte das entregas de cada transportadora feitas no prazo (consultas.PONTUALIDADE)."""
        linhas = await buscar_todos(conn, PONTUALIDADE)
        return {l["transportadora_id"]: l["entregas_no_prazo"] / l["entregas"] for l in linhas}

    @staticmethod
    async def _cotacoes_validas(conn: AsyncConnection, solicitacao_id: str) -> list[dict]:
        return await buscar_todos(conn, f"""
            SELECT id, transportadora_id, transportadora_nome, preco, prazo_dias, data_entrega_prevista
              FROM {COTACOES} c WHERE c.solicitacao_id = %s AND c.status = 'VALIDA'
        """, (solicitacao_id,))

    # ------------------------------------------------------------------ pedido_atualizado
    async def atualizar_pedido(self, conn: AsyncConnection, envelope: dict) -> str | None:
        """pedido_atualizado: cancelamento, ou fechamento do leilão com comprador e destino (D26)."""
        dados = validar_payload("pedido_atualizado", envelope["payload"])
        exigir_uuid(dados["pedidoId"], "pedidoId")  # no banco do grupo de Banco, todo id é UUID (L25)
        # Cancelamento e fechamento disputam o pedido com a abertura do frete (RN-38).
        await travar_pedido(conn, dados["pedidoId"])
        novo_status = (dados.get("novoStatus") or dados.get("status") or "").upper()
        if novo_status == "CANCELADO":
            return await self.cancelar_pedido(conn, dados["pedidoId"])

        # O grupo de Pedidos manda o comprador no VENDA_CONCLUIDA e a carga completa, com o destino,
        # no AGUARDANDO_FRETE (ESP-PED-001 v2.1, D-03). Vale qualquer status que traga o comprador
        # ou o destino: os campos se juntam até ter os dois (Q-13 da ESP-LOG-001).
        fechamento = dados_do_fechamento(dados)
        if not (fechamento.get("compradorId") or fechamento.get("destino")):
            return "ignorado"  # outras mudanças de status do pedido não afetam a logística
        pedido_id = dados["pedidoId"]
        self._conferir_cidades(fechamento)
        if await buscar_um(conn, "SELECT 1 FROM public.solicitacao_frete WHERE pedido_id = %s", (pedido_id,)):
            log.info("Fechamento de pedido que já tem solicitação; ignorado", extra={"dados": {"pedidoId": pedido_id}})
            return "ignorado"
        if await self._cancelado(conn, pedido_id):
            return "ignorado"
        return await self._juntar(conn, pedido_id, fechamento=fechamento, correlation_id=envelope.get("correlationId"))

    async def cancelar_pedido(self, conn: AsyncConnection, pedido_id: str) -> str:
        """Pedido cancelado pelo grupo de Pedidos: encerra a solicitação ou a entrega."""
        await travar_pedido(conn, pedido_id)  # a trava é reentrante: travar de novo na mesma transação não espera
        # Pedido de leilão que ainda esperava o fechamento: não espera mais.
        await conn.execute("DELETE FROM logistica.pedido_aguardando WHERE pedido_id = %s", (pedido_id,))

        # Com o frete indisponível, o pedido pode ter várias rodadas (D27): vale a mais recente.
        solicitacao = await buscar_um(conn, """
            SELECT id, status FROM public.solicitacao_frete WHERE pedido_id = %s
             ORDER BY data_solicitacao DESC LIMIT 1 FOR UPDATE
        """, (pedido_id,))
        if solicitacao is None:
            # O cancelamento chegou antes do pedido_criado (tópicos diferentes não têm ordem
            # garantida entre si). Guarda para não abrir a solicitação quando o pedido chegar.
            await conn.execute(
                "INSERT INTO logistica.pedido_cancelado (pedido_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (pedido_id,))
            log.info("Cancelamento recebido antes do pedido; registrado", extra={"dados": {"pedidoId": pedido_id}})
            return "registrado"

        if solicitacao["status"] in STATUS_ABERTOS:
            await conn.execute("UPDATE public.solicitacao_frete SET status = 'CANCELADA' WHERE id = %s",
                               (solicitacao["id"],))
        entregas = await conn.execute("""
            UPDATE logistica.entrega e SET status = 'CANCELADA', atualizado_em = now()
              FROM public.solicitacao_frete sf
             WHERE sf.id = e.solicitacao_id AND sf.pedido_id = %s AND e.status = ANY(%s)
        """, (pedido_id, list(STATUS_ENTREGA_ATIVA)))
        log.info("Pedido cancelado", extra={"dados": {
            "pedidoId": pedido_id, "statusSolicitacao": solicitacao["status"],
            "entregasCanceladas": entregas.rowcount}})
        return "cancelado"

    # ------------------------------------------------------------------ relógio do módulo
    async def ajustar_relogio(self, conn: AsyncConnection, fator: float, avancar: timedelta,
                              ajustado_por: str) -> EstadoRelogio:
        """Muda a velocidade do relógio (e, se pedido, avança) sem salto para trás (D18)."""
        # Trava: dois administradores ajustando ao mesmo tempo não geram a mesma versão.
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('relogio:logistica'))")
        self.relogio.invalidar()
        atual = await self.relogio.estado(conn)
        novo = reajustar(atual, agora_real(), fator, avancar)
        await gravar_estado(conn, SCHEMA, novo)
        await gravar_evento(conn, SCHEMA, SERVICO, "relogio_ajustado", "relogio",
                            {**novo.para_evento(), "ajustadoPor": ajustado_por})
        self.relogio.invalidar()
        log.warning("Relógio do módulo ajustado", extra={"dados": {
            "fator": fator, "avancarHoras": avancar.total_seconds() / 3600, "versao": novo.versao,
            "horaDoModulo": iso(novo.base_virtual), "ajustadoPor": ajustado_por}})
        return novo

    # ------------------------------------------------------------------ rotina de prazos
    async def verificar_prazos(self, db: BancoDeDados) -> None:
        """Roda a cada segundo, nas duas cópias do serviço.

        FOR UPDATE SKIP LOCKED: se a outra cópia já está tratando uma
        solicitação, esta pula para a próxima. Assim nenhuma é tratada duas
        vezes (decisão D14).
        """
        agora = await self.relogio.agora()

        async with db.transacao() as conn:
            sem_cotacao = await buscar_todos(conn, """
                UPDATE public.solicitacao_frete sf SET status = 'SEM_COTACAO'
                  FROM logistica.solicitacao_frete_detalhe d, public.pedido p
                 WHERE d.solicitacao_frete_id = sf.id AND p.id = sf.pedido_id
                   AND sf.status = 'ABERTA' AND d.rodada_ate <= %s
                RETURNING sf.id, sf.pedido_id, p.comprador_id, p.fornecedor_id, sf.data_limite AS prazo_decisao_em,
                          d.correlation_id
            """, (agora_real(),))
            for linha in sem_cotacao:
                with correlacao(linha["correlation_id"]):
                    texto = texto_sem_cotacao(linha["pedido_id"], linha["prazo_decisao_em"])
                    for empresa_id, papel in ((linha["comprador_id"], COMPRADOR), (linha["fornecedor_id"], FORNECEDOR)):
                        await notificar(conn, empresa_id=empresa_id, papel=papel, tipo="SEM_COTACAO", texto=texto,
                                        pedido_id=linha["pedido_id"], solicitacao_id=linha["id"], agora=agora)
                    log.warning("Rodada automática terminou sem cotação", extra={"dados": {
                        "solicitacaoFreteId": linha["id"], "pedidoId": linha["pedido_id"]}})

        while await self._escolher_proxima_vencida(db, agora):
            pass
        while await self._encerrar_proxima_sem_cotacao(db, agora):
            pass

    async def _escolher_proxima_vencida(self, db: BancoDeDados, agora: datetime) -> bool:
        async with db.transacao() as conn:
            linha = await buscar_um(conn, """
                SELECT sf.id, d.correlation_id
                  FROM public.solicitacao_frete sf
                  JOIN logistica.solicitacao_frete_detalhe d ON d.solicitacao_frete_id = sf.id
                 WHERE sf.status = 'COTADA' AND sf.data_limite <= %s
                 ORDER BY sf.data_limite LIMIT 1
                 FOR UPDATE OF sf SKIP LOCKED
            """, (agora,))
            if linha is None:
                return False
            with correlacao(linha["correlation_id"]):
                await self.escolher(conn, linha["id"], None, AUTOMATICO)
            return True

    async def _encerrar_proxima_sem_cotacao(self, db: BancoDeDados, agora: datetime) -> bool:
        async with db.transacao() as conn:
            vencida = await buscar_um(conn, """
                SELECT id FROM public.solicitacao_frete
                 WHERE status = 'SEM_COTACAO' AND data_limite <= %s
                 ORDER BY data_limite LIMIT 1
                 FOR UPDATE SKIP LOCKED
            """, (agora,))
            if vencida is None:
                return False
            linha = await solicitacao_completa(conn, vencida["id"])
            # O encerramento abre a próxima rodada (D27). Se um cancelamento está com o pedido, fica
            # para o próximo segundo: esperar aqui, com a linha já travada, cruzaria com ele (RN-38).
            if not await tentar_travar_pedido(conn, linha["pedido_id"]):
                return False
            with correlacao(linha["correlation_id"]):
                await self._encerrar_sem_cotacao(conn, linha, agora)
            return True

    async def _encerrar_sem_cotacao(self, conn: AsyncConnection, linha: dict, agora: datetime) -> None:
        await conn.execute(
            "UPDATE public.solicitacao_frete SET status = 'INDISPONIVEL' WHERE id = %s AND status = 'SEM_COTACAO'",
            (linha["id"],))
        await self._publicar_frete_indisponivel(conn, linha, "SEM_COTACAO",
                                                "Nenhuma transportadora cotou dentro do prazo de decisão", agora)
        texto = texto_frete_indisponivel(linha["pedido_id"])
        for empresa_id, papel in ((linha["comprador_id"], COMPRADOR), (linha["fornecedor_id"], FORNECEDOR)):
            await notificar(conn, empresa_id=empresa_id, papel=papel, tipo="FRETE_INDISPONIVEL", texto=texto,
                            pedido_id=linha["pedido_id"], solicitacao_id=linha["id"], agora=agora)
        log.warning("Frete indisponível: prazo venceu sem cotação", extra={"dados": {
            "solicitacaoFreteId": linha["id"], "pedidoId": linha["pedido_id"], "rodada": linha["rodada"]}})
        await self._reabrir(conn, linha)


def _data_iso(valor) -> str | None:
    """Data como texto AAAA-MM-DD; aceita a data do banco ou o texto do evento."""
    if valor is None or valor == "":
        return None
    return valor.isoformat() if hasattr(valor, "isoformat") else str(valor)[:10]


def pedido_da_solicitacao(s: dict) -> dict:
    """A carga de uma solicitação no formato do `pedido_criado`, para abrir a próxima rodada (D27)."""
    return {
        "pedidoId": s["pedido_id"], "produtoId": s["produto_id"], "produtoNome": s["produto_nome"],
        "valorTotal": s["valor_carga"], "compradorId": s["comprador_id"], "fornecedorId": s["fornecedor_id"],
        "tipoTransporte": s["tipo_carga"], "pesoKg": s["peso_kg"],
        "origem": {"cidade": s["origem_cidade"], "uf": s["origem_uf"]},
        "destino": {"cidade": s["destino_cidade"], "uf": s["destino_uf"]},
        "dataEntregaDesejada": s["data_entrega_desejada"],
    }


def para_json(valor):
    """Converte valores do banco (Decimal, datas) para JSON."""
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, datetime):
        return iso(valor)
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    return valor


def linha_para_json(linha: dict) -> dict:
    return {chave: para_json(valor) for chave, valor in linha.items()}
