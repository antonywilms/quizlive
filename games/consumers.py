import asyncio
import json

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer

from .models import GameSession, Participant, Response


def avisar_partida_encerrada(pin):
    """Avisa a sala de que a partida acabou.

    Chamado da view HTTP, que e SINCRONA — dai o async_to_sync. E o caminho
    inverso do resto do arquivo: aqui codigo comum empurra para o mural, em vez
    de um consumer async fazer isso.

    Sem este aviso, quem estava esperando ficaria com a tela parada em
    "aguardando o inicio" para sempre, sem nunca saber que o host desistiu.
    """
    layer = get_channel_layer()
    if layer is None:
        return
    async_to_sync(layer.group_send)(
        f'game_{pin}',
        {'type': 'partida.encerrada', 'payload': {'tipo': 'encerrada'}},
    )


class GameConsumer(AsyncWebsocketConsumer):
    """A sala ao vivo. Host e jogadores de um mesmo PIN ficam no mesmo grupo.

    Substitui o EchoConsumer do Passo 5, que so devolvia para quem enviou e por
    isso nunca precisou de channel layer. Aqui uma conexao precisa avisar as
    OUTRAS — e e para isso que grupo existe.

    O consumer e assincrono porque uma sala pode ter dezenas de conexoes abertas
    ao mesmo tempo. A consequencia e que nao da para tocar no banco diretamente:
    o ORM e sincrono e travaria o loop de eventos, congelando as outras conexoes.
    Por isso cada consulta vai embrulhada em database_sync_to_async, que a roda
    numa thread separada.
    """

    async def connect(self):
        self.pin = self.scope['url_route']['kwargs']['pin']
        # O grupo e por PIN, entao cada sala tem seu mural isolado: mensagem de
        # uma partida nunca alcanca outra.
        self.grupo = f'game_{self.pin}'

        partida = await self._partida_aberta()
        if partida is None:
            # Fecha SEM aceitar: nao existe sala aberta com esse PIN. Assim o
            # navegador recebe a recusa na hora, em vez de ficar com um socket
            # aberto e inutil.
            await self.close()
            return

        self.partida_pk = partida.pk

        # Quem manda na partida. O AuthMiddlewareStack do asgi.py preenche
        # scope['user'] a partir do cookie de sessao, entao o host chega
        # autenticado e os jogadores chegam anonimos. Guardar isso aqui, no
        # momento da conexao, evita reconsultar a cada mensagem — e impede que
        # um jogador se declare host mandando qualquer coisa pelo socket.
        usuario = self.scope.get('user')
        self.eh_host = bool(
            usuario and usuario.is_authenticated and usuario.pk == partida.host_id
        )

        # E o jogador? Ele nao tem conta: a identidade dele esta na sessao do
        # navegador, gravada quando entrou com PIN e apelido. Isso e resolvido
        # UMA vez, aqui, e nao a cada mensagem — nao da para o jogador se
        # declarar outro mandando um id pelo socket.
        self.participante_pk = await self._identificar_jogador()

        # Marca presenca ANTES de qualquer transmissao, senao o proprio
        # recem-chegado sairia da lista de jogadores que ele acabou de acionar.
        if self.participante_pk is not None:
            await self._marcar_conexao(True)

        # channel_name e o endereco unico desta conexao, gerado pelo Channels.
        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()

        if partida.status == GameSession.Status.ACTIVE:
            # Partida ja rolando: quem chega (ou recarrega a pagina) recebe a
            # pergunta atual so para si, sem incomodar os outros.
            payload = await self._payload_pergunta()
            if payload:
                # Quem ja respondeu precisa reencontrar a tela travada, senao
                # recarregar a pagina viraria uma segunda chance de responder na
                # interface (o servidor recusaria, mas a tela mentiria).
                payload['ja_respondeu'] = await self._ja_respondeu()
                await self.send(text_data=json.dumps(payload))
                # So para quem chegou, nao para o grupo: conectar nao muda a
                # contagem, so responder muda. Transmitir aqui seria ruido que
                # ainda desalinharia quem esta ouvindo.
                await self.send(text_data=json.dumps(await self._payload_contagem()))

                # A rodada ja foi revelada: quem chega tem que ver o resultado,
                # e nao uma pergunta que parece aberta.
                resultado = await self._resultado_ja_revelado()
                if resultado is not None:
                    if self.participante_pk is not None:
                        resultado['seu'] = await self._resultado_pessoal()
                    await self.send(text_data=json.dumps(resultado))
                else:
                    # Rodada ainda aberta: rearma o temporizador. Cobre o host
                    # que recarregou a pagina no meio da pergunta.
                    self._agendar_fim_do_tempo(payload.get('restante'))
            return

        # Transmite para o GRUPO, nao so para quem acabou de chegar: e assim que
        # a tela do host descobre que entrou gente. O recem-chegado tambem
        # recebe, porque a essa altura ja esta no grupo.
        await self._transmitir_lobby()

    async def disconnect(self, code):
        # Solta o temporizador junto com a conexao, senao ele ficaria pendurado
        # esperando para revelar uma rodada que talvez nem exista mais.
        self._cancelar_timer()
        # getattr porque connect() pode ter fechado antes de definir o grupo.
        grupo = getattr(self, 'grupo', None)
        if grupo:
            # Sai do grupo ANTES de avisar os outros: nao faz sentido mandar
            # mensagem para um socket que esta fechando.
            await self.channel_layer.group_discard(grupo, self.channel_name)

        if getattr(self, 'participante_pk', None) is None:
            # Host ou visitante: nao ocupa vaga na sala, nada a anunciar.
            return

        await self._marcar_conexao(False)

        status = await self._status_partida()
        if status == GameSession.Status.WAITING:
            # Some da sala de espera. Sem isto o host veria um nome que nao
            # esta mais la e comecaria a partida contando com ele.
            await self._transmitir_lobby()
        elif status == GameSession.Status.ACTIVE:
            # O denominador de "X de Y responderam" acabou de diminuir.
            await self._transmitir_contagem()
            # E o ponto do passo: se quem faltava responder foi justamente quem
            # saiu, a rodada nao tem mais o que esperar. Antes disto a sala
            # ficava parada ate o cronometro estourar — que funcionava, mas
            # fazia todo mundo esperar por alguem que ja tinha ido embora.
            if await self._todos_responderam():
                await self._revelar()

    async def receive(self, text_data=None, bytes_data=None):
        try:
            mensagem = json.loads(text_data or '{}')
        except ValueError:
            return

        acao = mensagem.get('acao')

        if acao == 'iniciar':
            # So o host inicia. Sem esta checagem, qualquer jogador comecaria a
            # partida mandando uma linha pelo socket — o navegador dele nao
            # mostra o botao, mas o socket esta aberto do mesmo jeito.
            if not self.eh_host:
                return
            payload = await self._iniciar_partida()
            if payload:
                await self.channel_layer.group_send(
                    self.grupo, {'type': 'pergunta.nova', 'payload': payload}
                )
                await self._transmitir_contagem()

        elif acao == 'responder':
            if self.participante_pk is None:
                # Host ou visitante sem apelido: nao joga.
                return
            resposta, motivo = await self._registrar_resposta(mensagem.get('indice'))
            await self.send(text_data=json.dumps({
                'tipo': 'resposta_registrada',
                'aceita': resposta is not None,
                'motivo': motivo,
                # O acerto NAO volta aqui: revelar na hora entregaria a resposta
                # certa para quem ainda esta pensando, bastando um jogador
                # responder e contar. O resultado sai para todos juntos no 11c.
                'indice': mensagem.get('indice'),
            }))
            if resposta is not None:
                await self._transmitir_contagem()
                # Todo mundo respondeu: nao ha o que esperar, revela sozinho.
                if await self._todos_responderam():
                    await self._revelar()

        elif acao == 'revelar':
            # Escape para quando alguem nao responde e a sala fica travada.
            if not self.eh_host:
                return
            await self._revelar()

        elif acao == 'proxima':
            if not self.eh_host:
                return
            payload = await self._avancar()
            if payload:
                await self.channel_layer.group_send(
                    self.grupo, {'type': 'pergunta.nova', 'payload': payload}
                )
                await self._transmitir_contagem()

        elif acao == 'finalizar':
            if not self.eh_host:
                return
            payload = await self._finalizar()
            if payload:
                await self.channel_layer.group_send(
                    self.grupo, {'type': 'fim.partida', 'payload': payload}
                )

    async def pergunta_nova(self, event):
        await self.send(text_data=json.dumps(event['payload']))
        # Toda conexao que ve uma pergunta nova arma o proprio temporizador. Se
        # o host cair no meio, alguem ainda fecha a rodada.
        self._agendar_fim_do_tempo(event['payload'].get('restante'))

    async def respostas_contagem(self, event):
        await self.send(text_data=json.dumps(event['payload']))

    async def resultado_rodada(self, event):
        """Entrega o resultado, acrescentando a parte pessoal de cada conexao.

        Cancela o temporizador local: a rodada fechou, seja por tempo, por todos
        terem respondido ou por clique do host.

        O grupo carrega so o que e igual para todos (qual era a certa, quantos
        escolheram cada uma, ranking). Quanto VOCE fez e diferente em cada tela,
        entao e calculado aqui, ja sabendo de quem e esta conexao. Mandar o
        resultado de todos para todos seria vazar dado alheio a toa.
        """
        self._cancelar_timer()
        payload = dict(event['payload'])
        if self.participante_pk is not None:
            payload['seu'] = await self._resultado_pessoal()
        await self.send(text_data=json.dumps(payload))

    async def fim_partida(self, event):
        self._cancelar_timer()
        """Ranking final. Nao fecha o socket: a tela fica de pe para a sala ver.

        Quem fecha e o encerramento pelo host (partida_encerrada), que e outra
        coisa — la a partida foi abandonada, aqui ela terminou.
        """
        await self.send(text_data=json.dumps(event['payload']))

    async def _revelar(self, apenas_se_aberta=False):
        payload = await self._revelar_resultado(apenas_se_aberta)
        if payload is None:
            return
        self._cancelar_timer()
        await self.channel_layer.group_send(
            self.grupo, {'type': 'resultado.rodada', 'payload': payload}
        )

    # ── Fim do tempo ────────────────────────────────────────────────────────
    # A rodada precisa fechar sozinha quando o cronometro zera, senao um jogador
    # que simplesmente nao responde trava a sala ate o host clicar.
    #
    # Cada conexao agenda o seu proprio temporizador — coordenar quem agenda
    # seria mais fragil, porque o dono poderia desconectar. O que impede a
    # rodada de ser revelada varias vezes NAO e a coordenacao, e a idempotencia:
    # o disparo so transmite se a rodada ainda estiver aberta, e quem chega
    # depois encontra o trabalho feito e desiste.

    def _agendar_fim_do_tempo(self, segundos):
        self._cancelar_timer()
        if segundos is None or segundos <= 0:
            return
        self._timer = asyncio.create_task(self._esperar_e_revelar(segundos))

    def _cancelar_timer(self):
        tarefa = getattr(self, '_timer', None)
        # Quando quem revela e o proprio temporizador, ele esta rodando agora e
        # NAO pode ser cancelado: o cancelamento estouraria no proximo await, que
        # e o group_send do resultado. Com o Redis (producao), esse envio espera
        # a rede antes de entregar, e o resultado se perdia com a rodada ja
        # marcada como revelada no banco (passo 13d, item 5a).
        if (
            tarefa is not None
            and not tarefa.done()
            and tarefa is not asyncio.current_task()
        ):
            tarefa.cancel()
        self._timer = None

    async def _esperar_e_revelar(self, segundos):
        try:
            # A folga evita uma corrida com quem responde no ultimo instante: o
            # servidor recusaria a resposta e revelaria no mesmo momento.
            await asyncio.sleep(segundos + 0.5)
        except asyncio.CancelledError:
            return
        await self._revelar(apenas_se_aberta=True)

    async def lobby_update(self, event):
        """Entrega a mensagem do grupo para o navegador.

        Este metodo parece nunca ser chamado, mas e: o Channels despacha pelo
        campo `type` da mensagem, trocando ponto por underscore. Um group_send
        com type='lobby.update' invoca lobby_update em cada consumer do grupo.
        """
        await self.send(text_data=json.dumps(event['payload']))

    async def partida_encerrada(self, event):
        """O host encerrou: avisa o navegador e fecha o socket.

        Fechar aqui e importante — sem isso a conexao ficaria aberta contra uma
        sala que nao existe mais.
        """
        await self.send(text_data=json.dumps(event['payload']))
        await self.close()

    async def _transmitir_lobby(self):
        jogadores = await self._listar_jogadores()
        await self.channel_layer.group_send(
            self.grupo,
            {
                'type': 'lobby.update',
                'payload': {'tipo': 'lobby', 'jogadores': jogadores},
            },
        )

    @database_sync_to_async
    def _partida_aberta(self):
        # Entre encerradas o PIN se repete, entao filtro pelas ABERTAS e pego a
        # mais recente — mesma regra das views.
        return (
            GameSession.objects.filter(pin=self.pin, status__in=GameSession.ABERTAS)
            .order_by('-created_at')
            .first()
        )

    async def _payload_contagem(self):
        respondidas, total = await self._contagem()
        return {'tipo': 'respostas', 'respondidas': respondidas, 'total': total}

    async def _transmitir_contagem(self):
        await self.channel_layer.group_send(
            self.grupo,
            {'type': 'respostas.contagem', 'payload': await self._payload_contagem()},
        )

    @database_sync_to_async
    def _identificar_jogador(self):
        """Le o id do participante na sessao do navegador.

        O scope['session'] e preguicoso: a leitura toca o banco, por isso isto
        precisa rodar aqui e nao direto no connect.
        """
        sessao = self.scope.get('session')
        if sessao is None:
            return None
        pk = sessao.get('participant_id')
        if not pk:
            return None
        # Confere que o participante e DESTA partida: um cookie de outra sala
        # nao pode virar identidade aqui.
        existe = Participant.objects.filter(pk=pk, session_id=self.partida_pk).exists()
        return pk if existe else None

    @database_sync_to_async
    def _ja_respondeu(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None or self.participante_pk is None:
            return False
        return Response.objects.filter(
            participant_id=self.participante_pk,
            question_index=partida.current_question_index,
        ).exists()

    @database_sync_to_async
    def _registrar_resposta(self, indice):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        participante = Participant.objects.filter(pk=self.participante_pk).first()
        if partida is None or participante is None:
            return None, 'partida_parada'
        return partida.registrar_resposta(participante, indice)

    @database_sync_to_async
    def _avancar(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None:
            return None
        # So avanca com a rodada fechada: pular sem revelar deixaria o jogador
        # sem saber se acertou a anterior.
        if partida.revealed_question_index != partida.current_question_index:
            return None
        return partida.avancar()

    @database_sync_to_async
    def _finalizar(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None or partida.status != GameSession.Status.ACTIVE:
            return None
        return partida.finalizar()

    @database_sync_to_async
    def _resultado_ja_revelado(self):
        """Monta o resultado so se ele JA tinha sido revelado.

        Diferente de _revelar_resultado, que fecha a rodada: aqui e so leitura,
        para quem chegou depois. Reaproveita revelar_resultado() porque ele e
        idempotente quando o indice ja esta marcado.
        """
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None:
            return None
        if partida.revealed_question_index != partida.current_question_index:
            return None
        return partida.revelar_resultado()

    @database_sync_to_async
    def _todos_responderam(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        return bool(partida and partida.todos_responderam())

    @database_sync_to_async
    def _revelar_resultado(self, apenas_se_aberta=False):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None or partida.status != GameSession.Status.ACTIVE:
            return None
        if (
            apenas_se_aberta
            and partida.revealed_question_index == partida.current_question_index
        ):
            # Alguem chegou antes (todos responderam, ou o host clicou).
            return None
        return partida.revelar_resultado()

    @database_sync_to_async
    def _resultado_pessoal(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        participante = Participant.objects.filter(pk=self.participante_pk).first()
        if partida is None or participante is None:
            return None
        return partida.resultado_pessoal(participante)

    @database_sync_to_async
    def _contagem(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        return partida.contagem_respostas() if partida else (0, 0)

    @database_sync_to_async
    def _iniciar_partida(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None or partida.status != GameSession.Status.WAITING:
            # Ja comecou (dois cliques, ou duas abas do host) — nao reinicia.
            return None
        if not partida.jogadores_conectados.exists():
            # Conectados, nao "ja passaram por aqui": comecar com a sala vazia
            # daria uma partida que ninguem pode responder.
            return None
        partida.iniciar()
        return partida.payload_pergunta()

    @database_sync_to_async
    def _payload_pergunta(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        return partida.payload_pergunta() if partida else None

    @database_sync_to_async
    def _listar_jogadores(self):
        # So os conectados. A sala de espera e uma foto de quem esta AQUI
        # agora; quem fechou o navegador viraria um nome fantasma que o host
        # ficaria esperando.
        return list(
            Participant.objects.filter(session_id=self.partida_pk, connected=True)
            .order_by('joined_at')
            .values_list('nickname', flat=True)
        )

    @database_sync_to_async
    def _marcar_conexao(self, presente):
        # update() e nao save(): grava so esta coluna, numa consulta, sem ler o
        # objeto antes. Duas conexoes mexendo no mesmo participante nao se
        # sobrescrevem em outros campos (o score, por exemplo).
        Participant.objects.filter(pk=self.participante_pk).update(
            connected=presente
        )

    @database_sync_to_async
    def _status_partida(self):
        return (
            GameSession.objects.filter(pk=self.partida_pk)
            .values_list('status', flat=True)
            .first()
        )
