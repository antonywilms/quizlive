import json

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer

from .models import GameSession, Participant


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

        # channel_name e o endereco unico desta conexao, gerado pelo Channels.
        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()

        if partida.status == GameSession.Status.ACTIVE:
            # Partida ja rolando: quem chega (ou recarrega a pagina) recebe a
            # pergunta atual so para si, sem incomodar os outros.
            payload = await self._payload_pergunta()
            if payload:
                await self.send(text_data=json.dumps(payload))
            return

        # Transmite para o GRUPO, nao so para quem acabou de chegar: e assim que
        # a tela do host descobre que entrou gente. O recem-chegado tambem
        # recebe, porque a essa altura ja esta no grupo.
        await self._transmitir_lobby()

    async def disconnect(self, code):
        # getattr porque connect() pode ter fechado antes de definir o grupo.
        grupo = getattr(self, 'grupo', None)
        if grupo:
            await self.channel_layer.group_discard(grupo, self.channel_name)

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

    async def pergunta_nova(self, event):
        await self.send(text_data=json.dumps(event['payload']))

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

    @database_sync_to_async
    def _iniciar_partida(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        if partida is None or partida.status != GameSession.Status.WAITING:
            # Ja comecou (dois cliques, ou duas abas do host) — nao reinicia.
            return None
        if not partida.participants.exists():
            return None
        partida.iniciar()
        return partida.payload_pergunta()

    @database_sync_to_async
    def _payload_pergunta(self):
        partida = GameSession.objects.filter(pk=self.partida_pk).first()
        return partida.payload_pergunta() if partida else None

    @database_sync_to_async
    def _listar_jogadores(self):
        return list(
            Participant.objects.filter(session_id=self.partida_pk)
            .order_by('joined_at')
            .values_list('nickname', flat=True)
        )
