"""O GameConsumer de ponta a ponta, com mensagens WebSocket de verdade.

Cada teste abre conexoes com o WebsocketCommunicator do Channels contra a
aplicacao ASGI do projeto (config.asgi.application), e nao contra o consumer
solto. Assim a conexao percorre o mesmo caminho da producao: o
AuthMiddlewareStack le o cookie de sessao e preenche scope['user'] e
scope['session'], e o URLRouter tira o PIN da URL.

Tres decisoes valem para o arquivo inteiro.

1. TransactionTestCase, e nao TestCase. O consumer toca o banco por
   database_sync_to_async, que chama close_old_connections() antes e depois de
   cada consulta. O TestCase roda o teste dentro de uma transacao aberta; nesse
   estado o Django ve a conexao fora do autocommit e a fecha por precaucao —
   levando junto a transacao com os dados do teste. Foi conferido: com
   TestCase, a primeira consulta do consumer ja falha com "the connection is
   closed". O TransactionTestCase grava de verdade, em autocommit como em
   producao, e esvazia as tabelas no fim de cada teste. Esse esvaziamento e
   o que mais pesa no tempo desta suite (~0,2 s por teste nesta maquina); e o
   preco de o consumer enxergar os dados que o teste criou.

2. O cronometro do consumer e do teste. _esperar_e_revelar dorme com
   asyncio.sleep(restante + 0.5). Aqui o `asyncio` que o modulo do consumer
   enxerga e trocado por um cujo sleep e o do CronometroFalso: o teste ve
   quantos segundos cada conexao pediu e decide quando "o tempo acabou".
   Nenhum teste espera 30 s; as unicas esperas reais sao as de "nao chegou
   nada", de 0,1 s.

3. Host e jogador entram como no navegador, por cookie de sessao (ver
   sessao_do_host e sessao_do_jogador em fabricas.py). Nada no socket diz quem
   e quem, e os testes de recusa conferem justamente isso.

O relogio da partida continua sendo o `aos(segundos)` das outras suites: o
patch de timezone.now vale para o processo inteiro, inclusive para a thread
onde database_sync_to_async roda as consultas.

A partida padrao tem 3 perguntas de 4 alternativas:
    pergunta 0: 30 s, certa = 1 | pergunta 1: 20 s, certa = 2 | pergunta 2: 10 s, certa = 0
"""

import asyncio
import functools
import json
from types import SimpleNamespace
from unittest import mock

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.db import connection
from django.test import TransactionTestCase

from config.asgi import application
from games.consumers import avisar_partida_encerrada
from games.models import GameSession, Participant, Response
from games.tests.fabricas import (
    abrir_partida,
    aos,
    criar_host,
    criar_jogador,
    sessao_do_host,
    sessao_do_jogador,
)
from games.tests.test_autoridade import CHAVES_DO_PAYLOAD

#: Palavras que denunciariam a resposta certa numa mensagem antes da revelacao.
#: As mesmas de test_autoridade.py, agora aplicadas ao texto que sai do socket.
PALAVRAS_DE_CORRECAO = ('correct', 'corret', 'certa', 'true', 'false')

#: Quanto tempo "nao chegou nada" espera. Curto, porque toda mensagem aqui anda
#: em memoria e o banco e local; longo o bastante para o consumer terminar uma
#: consulta antes de o teste concluir que ele ficou calado.
SILENCIO = 0.1


class CronometroFalso:
    """Faz o papel do asyncio.sleep dentro do consumer.

    Cada conexao que arma o temporizador entra aqui: o pedido fica anotado em
    `pedidos` e a espera dura ate o teste chamar estourar(). Se a rodada fecha
    antes, o consumer cancela a espera, e `cancelados` conta isso.
    """

    def __init__(self):
        self.pedidos = []
        self.cancelados = 0
        self._fim = asyncio.Event()

    async def sleep(self, segundos):
        self.pedidos.append(segundos)
        try:
            await self._fim.wait()
        except asyncio.CancelledError:
            self.cancelados += 1
            raise

    def estourar(self):
        """O tempo acabou para todo temporizador armado ate agora.

        Troca o Event por um novo logo depois: quem armar depois (a pergunta
        seguinte) volta a esperar, em vez de encontrar o tempo ja estourado.
        """
        self._fim.set()
        self._fim = asyncio.Event()


async def ate_que(condicao, limite=1.0):
    """Espera uma condicao que depende de outra tarefa do loop ficar verdadeira.

    Para o que nao produz mensagem (um temporizador que comecou a dormir, ou
    que foi cancelado). Devolve na primeira volta em que a condicao vale; o
    limite so existe para um teste quebrado falhar em vez de travar.
    """
    for _ in range(int(limite / 0.005)):
        if condicao():
            return True
        await asyncio.sleep(0.005)
    return condicao()


def fecha_conexoes(teste):
    """Fecha toda conexao aberta pelo teste, mesmo se uma assercao falhar no meio.

    Sem isto, uma falha no meio deixaria os consumers abertos ate o loop do
    teste ser desmontado, que os cancela sem rodar o disconnect() deles. Quando
    o teste passa, confere tambem que nao sobrou tarefa nenhuma no loop: um
    temporizador esquecido apareceria aqui.
    """

    @functools.wraps(teste)
    async def envolvido(self):
        try:
            await teste(self)
        finally:
            await self.fechar_conexoes()
        self.assertTrue(
            await ate_que(lambda: not tarefas_soltas()),
            f'tarefas que sobraram: {tarefas_soltas()}',
        )

    return envolvido


def tarefas_soltas():
    atual = asyncio.current_task()
    return [t for t in asyncio.all_tasks() if t is not atual]


async def sincrono(funcao, *args, **kwargs):
    """Roda codigo sincrono (fabricas, ORM, a view) de dentro do teste assincrono.

    Dentro do loop de eventos o Django recusa o ORM comum
    (SynchronousOnlyOperation), pelo mesmo motivo que o consumer embrulha as
    consultas: travaria o loop. sync_to_async leva a chamada para a thread do
    banco, a mesma que o consumer usa.
    """
    return await sync_to_async(funcao)(*args, **kwargs)


class ConsumerTestCase(TransactionTestCase):
    """Uma sala aberta com o host e duas jogadoras ainda fora dela.

    Ana e Bia nascem com connected=False, como a EntrarView as cria: quem as
    marca como presentes e o consumer, ao abrir o socket. joined_at em
    instantes diferentes porque e o desempate do ranking.
    """

    def setUp(self):
        self.cronometro = CronometroFalso()
        # `games.consumers.asyncio` e o NOME asyncio dentro do modulo do
        # consumer. Trocar so ele nao mexe no asyncio do resto do processo — o
        # proprio WebsocketCommunicator dorme com asyncio.sleep e continua
        # dormindo de verdade. Entram aqui as coisas que o consumer usa.
        asyncio_do_consumer = SimpleNamespace(
            sleep=self.cronometro.sleep,
            create_task=asyncio.create_task,
            current_task=asyncio.current_task,
            CancelledError=asyncio.CancelledError,
        )
        patcher = mock.patch('games.consumers.asyncio', asyncio_do_consumer)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.conexoes = []
        self.host = criar_host()
        self.partida = abrir_partida(self.host)
        self.pin = self.partida.pin
        with aos(1):
            self.ana = criar_jogador(self.partida, 'Ana', conectado=False)
        with aos(2):
            self.bia = criar_jogador(self.partida, 'Bia', conectado=False)
        # Sessoes criadas fora do `aos`, no relogio de verdade: elas vencem em
        # duas semanas a partir de agora, entao continuam validas quando o
        # teste congela o relogio em T0 (que fica antes).
        self.sessao_host = sessao_do_host(self.host)
        self.sessao_ana = sessao_do_jogador(self.ana.pk)
        self.sessao_bia = sessao_do_jogador(self.bia.pk)

    def tearDown(self):
        # O InMemoryChannelLayer e um objeto so para o processo inteiro. Grupo
        # ou mensagem que sobrasse de um teste vazaria para o seguinte.
        async_to_sync(get_channel_layer().flush)()

    @classmethod
    def setUpClass(cls):
        """Uma conexao com o PostgreSQL que dura a classe inteira, como em producao.

        database_sync_to_async fecha a conexao depois de cada consulta quando
        ela "venceu", e o development.py usa o padrao do Django, CONN_MAX_AGE=0:
        vence na hora. Cada consulta do consumer abriria uma conexao nova, e no
        Windows isso custa ~70 ms (o PostgreSQL cria um processo por conexao) —
        mais de 1 s por teste, so nisso. O production.py ja usa
        conn_max_age=600, entao manter a conexao aberta aproxima o teste da
        producao em vez de afasta-lo. Nenhum arquivo de settings muda: o ajuste
        vale so enquanto a classe roda e e desfeito no tearDownClass.
        """
        super().setUpClass()
        cls._conn_max_age_antes = connection.settings_dict['CONN_MAX_AGE']
        connection.settings_dict['CONN_MAX_AGE'] = None  # None = sem prazo
        connection.close()  # a proxima conexao ja nasce sem prazo

    @classmethod
    def tearDownClass(cls):
        connection.settings_dict['CONN_MAX_AGE'] = cls._conn_max_age_antes
        connection.close()
        super().tearDownClass()

    # ── Conexoes ────────────────────────────────────────────────────────────

    async def abrir(self, sessao=None, pin=None):
        """Abre o socket como o navegador abriria. Devolve (comunicador, aceitou)."""
        cabecalhos = []
        if sessao is not None:
            cookie = f'{settings.SESSION_COOKIE_NAME}={sessao}'
            cabecalhos.append((b'cookie', cookie.encode()))
        comunicador = WebsocketCommunicator(
            application, f'/ws/partida/{pin or self.pin}/', headers=cabecalhos
        )
        self.conexoes.append(comunicador)
        aceitou, _ = await comunicador.connect()
        return comunicador, aceitou

    async def entrar(self, sessao=None, pin=None):
        comunicador, aceitou = await self.abrir(sessao, pin)
        self.assertTrue(aceitou, 'a conexao deveria ter sido aceita')
        return comunicador

    async def sair(self, comunicador):
        """Fecha o socket e espera o disconnect() do consumer terminar."""
        await comunicador.disconnect()
        self.conexoes.remove(comunicador)

    async def fechar_conexoes(self):
        for comunicador in reversed(self.conexoes):
            await comunicador.disconnect()
        self.conexoes = []

    # ── Mensagens ───────────────────────────────────────────────────────────

    async def receber(self, comunicador, tipo):
        """Proxima mensagem da conexao, que tem que ser do tipo esperado."""
        mensagem = await comunicador.receive_json_from()
        self.assertEqual(mensagem.get('tipo'), tipo, mensagem)
        return mensagem

    async def nada_chega(self, *comunicadores):
        """Nenhuma das conexoes recebe nada (esperando todas ao mesmo tempo)."""
        calados = await asyncio.gather(
            *(c.receive_nothing(timeout=SILENCIO) for c in comunicadores)
        )
        self.assertEqual(list(calados), [True] * len(comunicadores))

    async def responder(self, jogador, indice, **extras):
        await jogador.send_json_to({'acao': 'responder', 'indice': indice, **extras})
        return await self.receber(jogador, 'resposta_registrada')

    async def sincronizar(self, jogador):
        """Garante que tudo o que o jogador mandou antes ja foi processado.

        O consumer trata as mensagens de uma conexao uma de cada vez, na ordem.
        Uma resposta com indice invalido sempre volta recusada e nao grava nada;
        quando a recusa chega, as mensagens anteriores ja passaram. Serve para
        afirmar "o servidor ignorou isto" sem depender de quanto tempo esperar.
        """
        recusa = await self.responder(jogador, None)
        self.assertFalse(recusa['aceita'])

    async def comandar(self, host, acao):
        await host.send_json_to({'acao': acao})

    # ── Cenarios ────────────────────────────────────────────────────────────

    async def sala_cheia(self):
        """Host, Ana e Bia na sala de espera, com as listas ja consumidas.

        Espera a lista de cada recem-chegado antes de abrir o proximo socket.
        Sem isso, a lista transmitida pela entrada da Ana poderia ja incluir a
        Bia, e a sequencia que o host ve mudaria de uma execucao para outra.
        """
        host = await self.entrar(self.sessao_host)
        self.assertEqual((await self.receber(host, 'lobby'))['jogadores'], [])
        ana = await self.entrar(self.sessao_ana)
        self.assertEqual((await self.receber(ana, 'lobby'))['jogadores'], ['Ana'])
        bia = await self.entrar(self.sessao_bia)
        self.assertEqual(
            (await self.receber(bia, 'lobby'))['jogadores'], ['Ana', 'Bia']
        )
        for comunicador, listas in (
            (host, [['Ana'], ['Ana', 'Bia']]),
            (ana, [['Ana', 'Bia']]),
        ):
            for jogadores in listas:
                lobby = await self.receber(comunicador, 'lobby')
                self.assertEqual(lobby['jogadores'], jogadores)
        return host, ana, bia

    async def pergunta_no_ar(self, segundos=0):
        """sala_cheia + o host inicia aos `segundos`; pergunta e contagem consumidas."""
        host, ana, bia = await self.sala_cheia()
        with aos(segundos):
            await self.comandar(host, 'iniciar')
            for comunicador in (host, ana, bia):
                await self.receber(comunicador, 'pergunta')
                await self.receber(comunicador, 'respostas')
        return host, ana, bia

    async def no_banco(self, modelo):
        await modelo.arefresh_from_db()
        return modelo


class ConexaoTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_host_entra_pelo_pin_e_ve_a_sala_vazia(self):
        host = await self.entrar(self.sessao_host)

        self.assertEqual(
            await host.receive_json_from(), {'tipo': 'lobby', 'jogadores': []}
        )
        # O host comanda a sala, mas nao ocupa vaga nela.
        self.assertFalse(await Participant.objects.filter(connected=True).aexists())

    @fecha_conexoes
    async def test_jogador_entra_pela_sessao_e_fica_marcado_como_presente(self):
        self.assertFalse(self.ana.connected)

        ana = await self.entrar(self.sessao_ana)

        self.assertEqual(
            await ana.receive_json_from(), {'tipo': 'lobby', 'jogadores': ['Ana']}
        )
        self.assertTrue((await self.no_banco(self.ana)).connected)

    @fecha_conexoes
    async def test_pin_sem_partida_aberta_e_recusado(self):
        livre = '000000' if self.pin != '000000' else '000001'

        _, aceitou = await self.abrir(self.sessao_ana, pin=livre)

        self.assertFalse(aceitou)
        self.assertFalse((await self.no_banco(self.ana)).connected)

    @fecha_conexoes
    async def test_partida_encerrada_recusa_a_conexao(self):
        await sincrono(self.partida.encerrar)

        for sessao in (self.sessao_host, self.sessao_ana):
            with self.subTest(sessao=sessao):
                _, aceitou = await self.abrir(sessao)
                self.assertFalse(aceitou)
        self.assertFalse((await self.no_banco(self.ana)).connected)

    async def test_rota_recusa_pin_que_nao_tem_seis_digitos(self):
        """A recusa vem do URLRouter, antes de existir consumer.

        Sem rota, o Channels levanta ValueError na aplicacao; no servidor de
        verdade isso vira o socket fechado. O teste espera a aplicacao terminar
        (wait) em vez de esperar uma resposta que nunca vem — o connect() so
        descobriria o erro depois de 1 s de timeout. Nao entra em self.conexoes
        porque a aplicacao ja terminou: nao ha o que desconectar.
        """
        for pin in ('12345', '1234567', 'abcdef'):
            with self.subTest(pin=pin):
                comunicador = WebsocketCommunicator(application, f'/ws/partida/{pin}/')
                await comunicador.send_input({'type': 'websocket.connect'})
                with self.assertRaisesRegex(ValueError, 'No route found'):
                    await comunicador.wait()

    @fecha_conexoes
    async def test_sessao_de_jogador_que_nao_existe_entra_so_como_espectador(self):
        """O consumer NAO recusa: aceita, mas a conexao nao joga nem conta.

        E o que o codigo faz hoje (comentario "Host ou visitante" no consumer).
        O cookie aponta para um participante apagado.
        """
        fantasma = await Participant.objects.acreate(
            session=self.partida, nickname='Fantasma'
        )
        sessao = await sincrono(sessao_do_jogador, fantasma.pk)
        await fantasma.adelete()

        visitante = await self.entrar(sessao)
        await self.receber(visitante, 'lobby')
        await self.responder_como_visitante(visitante)

    @fecha_conexoes
    async def test_jogador_de_outra_partida_nao_vira_jogador_desta(self):
        outra = await sincrono(abrir_partida, await sincrono(criar_host, 'outro'))
        intruso = await sincrono(criar_jogador, outra, 'Intruso', conectado=False)
        sessao = await sincrono(sessao_do_jogador, intruso.pk)

        visitante = await self.entrar(sessao)

        self.assertEqual((await self.receber(visitante, 'lobby'))['jogadores'], [])
        self.assertFalse((await self.no_banco(intruso)).connected)
        await self.responder_como_visitante(visitante)

    @fecha_conexoes
    async def test_sem_cookie_nenhum_tambem_e_espectador(self):
        visitante = await self.entrar()
        self.assertEqual((await self.receber(visitante, 'lobby'))['jogadores'], [])

    async def responder_como_visitante(self, visitante):
        """Visitante que tenta responder: o consumer nao devolve nada nem grava."""
        await visitante.send_json_to({'acao': 'responder', 'indice': 1})
        await self.nada_chega(visitante)
        self.assertFalse(await Response.objects.aexists())


class QuemComandaTests(ConsumerTestCase):
    """O host e quem tem a sessao do usuario dono da partida; ninguem mais."""

    @fecha_conexoes
    async def test_jogador_nao_inicia_a_partida(self):
        host, ana, _ = await self.sala_cheia()

        await self.comandar(ana, 'iniciar')
        await self.sincronizar(ana)

        self.assertEqual(
            (await self.no_banco(self.partida)).status, GameSession.Status.WAITING
        )
        await self.nada_chega(host)

    @fecha_conexoes
    async def test_outro_usuario_logado_nao_comanda(self):
        """Estar logado nao basta: o usuario tem que ser o host DESTA partida."""
        host, ana, bia = await self.sala_cheia()
        intrometido = await sincrono(criar_host, 'intrometido')
        outro = await self.entrar(await sincrono(sessao_do_host, intrometido))
        # Toda entrada na sala de espera retransmite a lista, para todos.
        for comunicador in (outro, host, ana, bia):
            await self.receber(comunicador, 'lobby')

        await self.comandar(outro, 'iniciar')

        await self.nada_chega(outro, host, ana, bia)
        self.assertEqual(
            (await self.no_banco(self.partida)).status, GameSession.Status.WAITING
        )

    @fecha_conexoes
    async def test_jogador_nao_revela_nao_avanca_nem_finaliza(self):
        host, ana, bia = await self.pergunta_no_ar()

        with aos(5):
            for acao in ('revelar', 'proxima', 'finalizar'):
                await self.comandar(ana, acao)
            await self.sincronizar(ana)

        partida = await self.no_banco(self.partida)
        self.assertEqual(partida.status, GameSession.Status.ACTIVE)
        self.assertEqual(partida.current_question_index, 0)
        self.assertIsNone(partida.revealed_question_index)
        await self.nada_chega(host, bia)

    @fecha_conexoes
    async def test_mensagem_que_nao_e_json_e_ignorada_sem_derrubar_a_conexao(self):
        host, ana, _ = await self.sala_cheia()

        await ana.send_to(text_data='isto nao e json')
        await self.sincronizar(ana)  # a conexao continua respondendo

        await self.nada_chega(host)


class SalaDeEsperaTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_host_ve_cada_jogador_entrar_na_ordem_de_chegada(self):
        # sala_cheia ja confere a sequencia: [] -> [Ana] -> [Ana, Bia].
        await self.sala_cheia()

    @fecha_conexoes
    async def test_host_ve_o_jogador_sair(self):
        host, ana, bia = await self.sala_cheia()

        await self.sair(bia)

        for comunicador in (host, ana):
            lobby = await self.receber(comunicador, 'lobby')
            self.assertEqual(lobby['jogadores'], ['Ana'])
        self.assertFalse((await self.no_banco(self.bia)).connected)

    @fecha_conexoes
    async def test_host_sair_nao_mexe_na_lista(self):
        """O host nao e participante: sair nao some com ninguem da sala."""
        host, ana, bia = await self.sala_cheia()

        await self.sair(host)

        await self.nada_chega(ana, bia)


class InicioTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_host_inicia_e_todos_recebem_a_pergunta_e_a_contagem(self):
        host, ana, bia = await self.sala_cheia()

        with aos(0):
            await self.comandar(host, 'iniciar')
            for comunicador in (host, ana, bia):
                pergunta = await self.receber(comunicador, 'pergunta')
                self.assertEqual(
                    pergunta,
                    {
                        'tipo': 'pergunta',
                        'indice': 0,
                        'total': 3,
                        'texto': 'Pergunta 1',
                        'imagem': None,
                        'tempo': 30,
                        'restante': 30,
                        'alternativas': [f'Alternativa 1.{i}' for i in range(1, 5)],
                    },
                )
                contagem = await self.receber(comunicador, 'respostas')
                self.assertEqual(contagem['respondidas'], 0)
                self.assertEqual(contagem['total'], 2)

        partida = await self.no_banco(self.partida)
        self.assertEqual(partida.status, GameSession.Status.ACTIVE)
        self.assertEqual(partida.current_question_index, 0)

    @fecha_conexoes
    async def test_pergunta_como_chega_no_socket_nao_entrega_a_certa(self):
        """O texto cru que sai do socket: chaves fechadas, nada que fale da certa."""
        host, ana, bia = await self.sala_cheia()

        with aos(0):
            await self.comandar(host, 'iniciar')
            for comunicador in (host, ana, bia):
                texto = await comunicador.receive_from()
                self.assertEqual(set(json.loads(texto)), CHAVES_DO_PAYLOAD)
                for palavra in PALAVRAS_DE_CORRECAO:
                    self.assertNotIn(palavra, texto.lower())
                await self.receber(comunicador, 'respostas')

    @fecha_conexoes
    async def test_trocar_a_certa_nao_muda_nada_do_que_o_jogador_recebe(self):
        """Duas partidas iguais, menos qual alternativa e a certa.

        Tudo o que o jogador recebe ate a revelacao de cada pergunta tem que
        ser identico, byte a byte. Se algo dependesse de is_correct, mesmo por
        um caminho indireto, os textos difeririam.
        """
        certas_na_primeira = await self.mensagens_ate_cada_revelacao(
            'a', [(30, 0), (20, 0), (10, 0)]
        )
        certas_na_ultima = await self.mensagens_ate_cada_revelacao(
            'b', [(30, 3), (20, 3), (10, 3)]
        )
        self.assertEqual(len(certas_na_primeira), 6)  # pergunta + contagem, x3
        self.assertEqual(certas_na_primeira, certas_na_ultima)

    async def mensagens_ate_cada_revelacao(self, nome, perguntas):
        """Texto cru de tudo o que um jogador recebe antes de cada resultado."""
        host_usuario = await sincrono(criar_host, nome)
        partida = await sincrono(abrir_partida, host_usuario, perguntas)
        jogador = await sincrono(criar_jogador, partida, 'Jo', conectado=False)
        host = await self.entrar(
            await sincrono(sessao_do_host, host_usuario), pin=partida.pin
        )
        jo = await self.entrar(
            await sincrono(sessao_do_jogador, jogador.pk), pin=partida.pin
        )
        await self.receber(jo, 'lobby')

        recebidas = []
        for numero, acao in enumerate(('iniciar', 'proxima', 'proxima')):
            with aos(numero * 60):
                await self.comandar(host, acao)
                recebidas += [await jo.receive_from(), await jo.receive_from()]
                await self.comandar(host, 'revelar')
                await self.receber(jo, 'resultado')
        await self.sair(host)
        await self.sair(jo)
        return recebidas

    @fecha_conexoes
    async def test_host_sozinho_nao_inicia(self):
        """Sala sem ninguem conectado: comecar daria uma partida sem jogador."""
        host = await self.entrar(self.sessao_host)
        await self.receber(host, 'lobby')

        await self.comandar(host, 'iniciar')

        await self.nada_chega(host)
        self.assertEqual(
            (await self.no_banco(self.partida)).status, GameSession.Status.WAITING
        )

    @fecha_conexoes
    async def test_segundo_iniciar_nao_reinicia(self):
        """Dois cliques, ou duas abas do host: a pergunta no ar nao recomeca."""
        host, ana, bia = await self.pergunta_no_ar(segundos=0)

        with aos(10):
            await self.comandar(host, 'iniciar')
            await self.nada_chega(host, ana, bia)

        partida = await self.no_banco(self.partida)
        self.assertEqual(partida.current_question_index, 0)
        self.assertEqual(partida.question_started_at, partida.started_at)


class RespostaTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_resposta_e_pontuada_no_servidor(self):
        """O cliente manda so o indice; pontos e acerto inventados sao ignorados."""
        _, ana, _ = await self.pergunta_no_ar()

        with aos(15):
            confirmacao = await self.responder(ana, 1, pontos=99999, acertou=True)

        # A confirmacao nao diz se acertou: isso so sai na revelacao.
        self.assertEqual(
            confirmacao,
            {'tipo': 'resposta_registrada', 'aceita': True, 'motivo': None, 'indice': 1},
        )
        resposta = await Response.objects.aget(participant=self.ana)
        self.assertTrue(resposta.is_correct)
        self.assertEqual(resposta.response_time_ms, 15_000)
        self.assertEqual(resposta.points, 750)
        self.assertEqual((await self.no_banco(self.ana)).score, 750)

    @fecha_conexoes
    async def test_contagem_chega_ao_host_e_a_todos(self):
        host, ana, bia = await self.pergunta_no_ar()

        with aos(3):
            await self.responder(ana, 0)

        for comunicador in (host, ana, bia):
            contagem = await self.receber(comunicador, 'respostas')
            self.assertEqual((contagem['respondidas'], contagem['total']), (1, 2))

    @fecha_conexoes
    async def test_segunda_resposta_e_recusada_e_nao_muda_o_placar(self):
        host, ana, bia = await self.pergunta_no_ar()
        with aos(2):
            await self.responder(ana, 0)  # errada
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')

        with aos(3):
            segunda = await self.responder(ana, 1)  # a certa, tarde demais

        self.assertFalse(segunda['aceita'])
        self.assertEqual(segunda['motivo'], 'ja_respondeu')
        await self.nada_chega(host, ana, bia)  # a contagem nao se mexe
        self.assertEqual(await Response.objects.acount(), 1)
        self.assertEqual((await self.no_banco(self.ana)).score, 0)

    @fecha_conexoes
    async def test_alternativa_invalida_e_recusada(self):
        host, ana, _ = await self.pergunta_no_ar()

        with aos(2):
            for indice in ('1', 4, -1, True):
                with self.subTest(indice=indice):
                    recusa = await self.responder(ana, indice)
                    self.assertFalse(recusa['aceita'])
                    self.assertEqual(recusa['motivo'], 'alternativa_invalida')

        await self.nada_chega(host)
        self.assertFalse(await Response.objects.aexists())

    @fecha_conexoes
    async def test_quando_todos_respondem_a_rodada_fecha_e_revela(self):
        host, ana, bia = await self.pergunta_no_ar()

        with aos(15):
            await self.responder(ana, 1)  # certa: 750
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')
        with aos(20):
            await self.responder(bia, 0)  # errada: 0

        comum = {
            'tipo': 'resultado',
            'indice': 0,
            'total': 3,
            'correta': 1,
            'contagem': [1, 1, 0, 0],
            'respondidas': 2,
            'jogadores': 2,
            'ranking': [
                {'apelido': 'Ana', 'pontos': 750},
                {'apelido': 'Bia', 'pontos': 0},
            ],
            'ultima': False,
        }
        pessoal = {
            ana: {
                'respondeu': True, 'acertou': True, 'pontos': 750, 'total': 750,
                'posicao': 1,
            },
            bia: {
                'respondeu': True, 'acertou': False, 'pontos': 0, 'total': 0,
                'posicao': 2,
            },
        }
        for comunicador in (host, ana, bia):
            contagem = await self.receber(comunicador, 'respostas')
            self.assertEqual((contagem['respondidas'], contagem['total']), (2, 2))
            resultado = await self.receber(comunicador, 'resultado')
            esperado = dict(comum)
            if comunicador in pessoal:
                # A parte de cada um so vai para a conexao dele; o host nao tem.
                esperado['seu'] = pessoal[comunicador]
            self.assertEqual(resultado, esperado)
        self.assertEqual((await self.no_banco(self.partida)).revealed_question_index, 0)

    @fecha_conexoes
    async def test_a_certa_e_o_ranking_so_chegam_na_revelacao(self):
        """Tudo o que a Bia recebe, em ordem: so a ultima mensagem fala da certa."""
        host, ana, bia = await self.sala_cheia()

        with aos(0):
            await self.comandar(host, 'iniciar')
            recebidas = [await bia.receive_from(), await bia.receive_from()]
            await self.receber(ana, 'pergunta')
            await self.receber(ana, 'respostas')
            await self.responder(ana, 1)
            recebidas.append(await bia.receive_from())  # contagem 1 de 2
            await bia.send_json_to({'acao': 'responder', 'indice': 2})
            for _ in range(3):  # confirmacao, contagem 2 de 2, resultado
                recebidas.append(await bia.receive_from())

        mensagens = [json.loads(texto) for texto in recebidas]
        self.assertEqual(
            [m['tipo'] for m in mensagens],
            ['pergunta', 'respostas', 'respostas', 'resposta_registrada', 'respostas',
             'resultado'],
        )
        for texto, mensagem in zip(recebidas[:-1], mensagens[:-1]):
            with self.subTest(tipo=mensagem['tipo']):
                self.assertNotIn('correta', mensagem)
                self.assertNotIn('ranking', mensagem)
                self.assertNotIn('certa', texto.lower())
        self.assertEqual(mensagens[-1]['correta'], 1)
        self.assertIn('ranking', mensagens[-1])

    @fecha_conexoes
    async def test_host_revela_antes_e_quem_nao_respondeu_perde_a_vez(self):
        host, ana, bia = await self.pergunta_no_ar()

        with aos(5):
            await self.comandar(host, 'revelar')
            for comunicador in (host, ana, bia):
                await self.receber(comunicador, 'resultado')
            atrasada = await self.responder(bia, 1)

        self.assertFalse(atrasada['aceita'])
        self.assertEqual(atrasada['motivo'], 'rodada_encerrada')
        self.assertFalse(await Response.objects.aexists())


class CronometroTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_cada_conexao_arma_o_proprio_temporizador_com_folga(self):
        """Pergunta de 30 s: host, Ana e Bia pedem 30,5 s cada (a folga de 0,5)."""
        await self.pergunta_no_ar()

        self.assertTrue(await ate_que(lambda: len(self.cronometro.pedidos) == 3))
        self.assertEqual(self.cronometro.pedidos, [30.5, 30.5, 30.5])

    @fecha_conexoes
    async def test_fim_do_tempo_revela_uma_vez_so_sem_esperar(self):
        """Tres temporizadores disparam juntos; o resultado sai uma vez por tela."""
        host, ana, bia = await self.pergunta_no_ar()
        self.assertTrue(await ate_que(lambda: len(self.cronometro.pedidos) == 3))
        with aos(5):
            await self.responder(ana, 1)
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')

        with aos(31):
            self.cronometro.estourar()
            resultados = [
                await self.receber(comunicador, 'resultado')
                for comunicador in (host, ana, bia)
            ]
            await self.nada_chega(host, ana, bia)  # sem resultado repetido

            atrasada = await self.responder(bia, 1)

        self.assertEqual([r['respondidas'] for r in resultados], [1, 1, 1])
        self.assertEqual(resultados[2]['seu']['respondeu'], False)
        self.assertEqual(atrasada['motivo'], 'rodada_encerrada')
        self.assertEqual((await self.no_banco(self.partida)).revealed_question_index, 0)

    @fecha_conexoes
    async def test_rodada_fechada_cancela_os_temporizadores(self):
        host, ana, bia = await self.pergunta_no_ar()
        self.assertTrue(await ate_que(lambda: len(self.cronometro.pedidos) == 3))

        with aos(5):
            await self.responder(ana, 1)
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')
        with aos(6):
            await self.responder(bia, 1)
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')
            await self.receber(comunicador, 'resultado')

        self.assertTrue(await ate_que(lambda: self.cronometro.cancelados == 3))
        self.cronometro.estourar()
        await self.nada_chega(host, ana, bia)

    @fecha_conexoes
    async def test_fim_do_tempo_entrega_o_resultado_quando_a_camada_cede_a_vez(self):
        """Regressao do item 5a: o temporizador nao pode cancelar a si mesmo.

        O RedisChannelLayer de producao espera o Redis ANTES de entregar a
        mensagem do grupo. Aqui o group_send ganha essa mesma espera. Antes da
        correcao, o _revelar disparado pelo temporizador cancelava a propria
        tarefa nessa espera: a rodada ficava revelada no banco e ninguem
        recebia o resultado.
        """
        camada = get_channel_layer()
        original = type(camada).group_send

        async def group_send_que_espera_a_rede(self_camada, grupo, mensagem):
            await asyncio.sleep(0)  # como o Redis: I/O antes de entregar
            await original(self_camada, grupo, mensagem)

        host, ana, bia = await self.pergunta_no_ar()
        self.assertTrue(await ate_que(lambda: len(self.cronometro.pedidos) == 3))

        with mock.patch.object(type(camada), 'group_send', group_send_que_espera_a_rede):
            with aos(31):
                self.cronometro.estourar()
                resultados = [
                    await self.receber(comunicador, 'resultado')
                    for comunicador in (host, ana, bia)
                ]

        self.assertEqual([r['correta'] for r in resultados], [1, 1, 1])
        self.assertEqual((await self.no_banco(self.partida)).revealed_question_index, 0)


class AvancoEFimTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_proxima_antes_de_revelar_e_ignorada(self):
        host, ana, bia = await self.pergunta_no_ar()

        with aos(5):
            await self.comandar(host, 'proxima')
            await self.nada_chega(host, ana, bia)

        self.assertEqual((await self.no_banco(self.partida)).current_question_index, 0)

    @fecha_conexoes
    async def test_proxima_depois_de_revelar_manda_a_pergunta_seguinte(self):
        host, ana, bia = await self.pergunta_no_ar()
        with aos(5):
            await self.comandar(host, 'revelar')
            for comunicador in (host, ana, bia):
                await self.receber(comunicador, 'resultado')

        with aos(40):
            await self.comandar(host, 'proxima')
            for comunicador in (host, ana, bia):
                pergunta = await self.receber(comunicador, 'pergunta')
                self.assertEqual(pergunta['indice'], 1)
                self.assertEqual(pergunta['restante'], 20)  # relogio novo
                contagem = await self.receber(comunicador, 'respostas')
                self.assertEqual((contagem['respondidas'], contagem['total']), (0, 2))

        # Cada conexao rearmou o temporizador para a pergunta nova.
        self.assertTrue(await ate_que(lambda: self.cronometro.pedidos[-3:] == [20.5] * 3))

    @fecha_conexoes
    async def test_partida_inteira_termina_com_o_placar_final(self):
        """Tres perguntas jogadas, a ultima sem "proxima", e o ranking congelado.

        Pontos: Ana 1000 + 750 + 0 = 1750; Bia 0 + 1000 + 950 = 1950.
        """
        host, ana, bia = await self.pergunta_no_ar(segundos=0)
        jogadas = [
            # (inicio da pergunta, [(jogador, segundos, indice)])
            (0, [(ana, 0, 1), (bia, 0, 0)]),
            (40, [(ana, 50, 2), (bia, 40, 2)]),
            (80, [(ana, 80, 3), (bia, 81, 0)]),
        ]
        for numero, (inicio, respostas) in enumerate(jogadas):
            if numero:
                with aos(inicio):
                    await self.comandar(host, 'proxima')
                    for comunicador in (host, ana, bia):
                        await self.receber(comunicador, 'pergunta')
                        await self.receber(comunicador, 'respostas')
            for jogador, segundos, indice in respostas:
                with aos(segundos):
                    self.assertTrue((await self.responder(jogador, indice))['aceita'])
                # Consome a contagem de todos antes da proxima resposta: senao
                # ela poderia chegar ao proximo jogador antes da confirmacao dele.
                for comunicador in (host, ana, bia):
                    await self.receber(comunicador, 'respostas')
            for comunicador in (host, ana, bia):
                resultado = await self.receber(comunicador, 'resultado')
            self.assertEqual(resultado['ultima'], numero == 2)

        with aos(100):
            await self.comandar(host, 'proxima')  # nao ha proxima
            await self.nada_chega(host, ana, bia)
            await self.comandar(host, 'finalizar')
            finais = [await self.receber(c, 'fim') for c in (host, ana, bia)]

        self.assertEqual(
            finais[0],
            {
                'tipo': 'fim',
                'titulo': 'Quiz de teste',
                'perguntas': 3,
                'ranking': [
                    {'posicao': 1, 'apelido': 'Bia', 'pontos': 1950},
                    {'posicao': 2, 'apelido': 'Ana', 'pontos': 1750},
                ],
            },
        )
        self.assertEqual(finais[1], finais[0])
        self.assertEqual(finais[2], finais[0])
        self.assertEqual(
            (await self.no_banco(self.partida)).status, GameSession.Status.FINISHED
        )
        self.assertEqual((await self.no_banco(self.bia)).final_position, 1)
        # O socket continua de pe para a sala ver o placar...
        await self.sincronizar(ana)
        # ...mas a partida nao aceita mais ninguem.
        _, aceitou = await self.abrir(self.sessao_bia)
        self.assertFalse(aceitou)

    @fecha_conexoes
    async def test_host_encerra_pela_tela_e_a_sala_e_fechada(self):
        """O caminho da EncerrarPartidaView: encerrar() e o aviso pelo grupo."""
        host, ana, bia = await self.sala_cheia()

        await sincrono(self.partida.encerrar)
        await sincrono(avisar_partida_encerrada, self.pin)

        for comunicador in (host, ana, bia):
            self.assertEqual(await comunicador.receive_json_from(), {'tipo': 'encerrada'})
            self.assertEqual(
                (await comunicador.receive_output())['type'], 'websocket.close'
            )


class DesconexaoTests(ConsumerTestCase):
    @fecha_conexoes
    async def test_quem_sai_no_meio_da_pergunta_sai_do_total(self):
        host, ana, bia = await self.pergunta_no_ar()

        await self.sair(bia)

        self.assertFalse((await self.no_banco(self.bia)).connected)
        for comunicador in (host, ana):
            contagem = await self.receber(comunicador, 'respostas')
            self.assertEqual((contagem['respondidas'], contagem['total']), (0, 1))
        await self.nada_chega(host, ana)  # a Ana ainda nao respondeu: segue aberta

    @fecha_conexoes
    async def test_rodada_fecha_quando_sai_quem_faltava_responder(self):
        host, ana, bia = await self.pergunta_no_ar()
        with aos(5):
            await self.responder(ana, 1)
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')

        with aos(6):
            await self.sair(bia)
            for comunicador in (host, ana):
                contagem = await self.receber(comunicador, 'respostas')
                self.assertEqual((contagem['respondidas'], contagem['total']), (1, 1))
                resultado = await self.receber(comunicador, 'resultado')
                self.assertEqual(resultado['jogadores'], 1)
                self.assertEqual(resultado['correta'], 1)

    @fecha_conexoes
    async def test_reconexao_no_meio_reencontra_a_pergunta_ja_respondida(self):
        """Recarregar a pagina nao vira segunda chance: volta com ja_respondeu."""
        host, ana, bia = await self.pergunta_no_ar()
        with aos(5):
            await self.responder(ana, 1)
        for comunicador in (host, ana, bia):
            await self.receber(comunicador, 'respostas')
        await self.sair(ana)
        for comunicador in (host, bia):
            await self.receber(comunicador, 'respostas')  # 1 de 1

        with aos(10):
            ana = await self.entrar(self.sessao_ana)
            pergunta = await self.receber(ana, 'pergunta')
            contagem = await self.receber(ana, 'respostas')

        self.assertEqual(pergunta['indice'], 0)
        self.assertEqual(pergunta['restante'], 20)  # o tempo do servidor, nao 30
        self.assertTrue(pergunta['ja_respondeu'])
        self.assertEqual(set(pergunta), CHAVES_DO_PAYLOAD | {'ja_respondeu'})
        self.assertEqual((contagem['respondidas'], contagem['total']), (1, 2))
        self.assertTrue((await self.no_banco(self.ana)).connected)
        with aos(11):
            self.assertEqual((await self.responder(ana, 2))['motivo'], 'ja_respondeu')

    @fecha_conexoes
    async def test_reconexao_depois_da_revelacao_recebe_o_resultado(self):
        host, ana, bia = await self.pergunta_no_ar()
        await self.sair(bia)
        for comunicador in (host, ana):
            await self.receber(comunicador, 'respostas')
        with aos(5):
            await self.responder(ana, 1)
        for comunicador in (host, ana):
            await self.receber(comunicador, 'respostas')
            await self.receber(comunicador, 'resultado')

        with aos(8):
            bia = await self.entrar(self.sessao_bia)
            pergunta = await self.receber(bia, 'pergunta')
            await self.receber(bia, 'respostas')
            resultado = await self.receber(bia, 'resultado')

        self.assertFalse(pergunta['ja_respondeu'])
        self.assertEqual(resultado['correta'], 1)
        self.assertEqual(
            resultado['seu'],
            {'respondeu': False, 'acertou': False, 'pontos': 0, 'total': 0, 'posicao': 2},
        )

    @fecha_conexoes
    async def test_host_que_recarrega_no_meio_rearma_o_temporizador(self):
        """Com o tempo que FALTA: aos 10 s de 30, o novo temporizador pede 20,5."""
        host, ana, bia = await self.pergunta_no_ar()
        await self.sair(host)

        with aos(10):
            host = await self.entrar(self.sessao_host)
            pergunta = await self.receber(host, 'pergunta')
            await self.receber(host, 'respostas')

        self.assertEqual(pergunta['restante'], 20)
        self.assertFalse(pergunta['ja_respondeu'])
        self.assertTrue(await ate_que(lambda: self.cronometro.pedidos[-1:] == [20.5]))
        await self.nada_chega(ana, bia)  # host nao e jogador: ninguem e avisado
