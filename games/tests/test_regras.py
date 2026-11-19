"""Regras da partida em games/models.py: PIN, cronometro, rodada, placar.

Todo teste que depende de tempo usa `aos(segundos)` (ver fabricas.py): o relogio
fica parado num instante escolhido, entao nada aqui dorme nem oscila.
A partida padrao tem 3 perguntas de 4 alternativas:
    pergunta 0: 30 s, certa = 1 | pergunta 1: 20 s, certa = 2 | pergunta 2: 10 s, certa = 0
"""

from datetime import timedelta
from unittest import mock

from django.test import TestCase, TransactionTestCase

from games.models import GameSession, Response
from games.tests.fabricas import (
    T0,
    abrir_partida,
    aos,
    criar_host,
    criar_jogador,
    instante,
    partida_iniciada,
    pontos_no_banco,
)

RANDBELOW = 'games.models.secrets.randbelow'


class GerarPinTests(TestCase):
    def setUp(self):
        self.host = criar_host()

    def abrir_com_pin(self, pin, status=GameSession.Status.WAITING):
        return GameSession.objects.create(
            host=self.host, pin=pin, status=status, quiz_snapshot={}
        )

    def test_pin_tem_seis_digitos_com_zeros_a_esquerda(self):
        with mock.patch(RANDBELOW, return_value=42) as sorteio:
            self.assertEqual(GameSession.gerar_pin(), '000042')
        # O sorteio cobre de 000000 a 999999, nem mais nem menos.
        sorteio.assert_called_once_with(1_000_000)

    def test_pin_sorteado_de_verdade_sao_seis_algarismos(self):
        for _ in range(20):
            self.assertRegex(GameSession.gerar_pin(), r'^\d{6}$')

    def test_colisao_com_partida_aberta_sorteia_de_novo(self):
        self.abrir_com_pin('111111')
        with mock.patch(RANDBELOW, side_effect=[111111, 222222]) as sorteio:
            self.assertEqual(GameSession.gerar_pin(), '222222')
        self.assertEqual(sorteio.call_count, 2)

    def test_colisao_com_partida_em_andamento_tambem_conta(self):
        self.abrir_com_pin('111111', status=GameSession.Status.ACTIVE)
        with mock.patch(RANDBELOW, side_effect=[111111, 222222]):
            self.assertEqual(GameSession.gerar_pin(), '222222')

    def test_pin_de_partida_encerrada_volta_a_circular(self):
        self.abrir_com_pin('111111', status=GameSession.Status.FINISHED)
        with mock.patch(RANDBELOW, return_value=111111) as sorteio:
            self.assertEqual(GameSession.gerar_pin(), '111111')
        sorteio.assert_called_once()

    def test_desiste_depois_das_tentativas(self):
        """Todo sorteio colide: desiste com erro em vez de laco infinito."""
        self.abrir_com_pin('111111')
        with mock.patch(RANDBELOW, return_value=111111) as sorteio:
            with self.assertRaises(RuntimeError):
                GameSession.gerar_pin(tentativas=3)
        self.assertEqual(sorteio.call_count, 3)


class SegundosRestantesTests(TestCase):
    def test_sem_pergunta_no_ar_e_zero(self):
        self.assertEqual(abrir_partida().segundos_restantes, 0)

    def test_sem_marco_do_cronometro_devolve_o_tempo_cheio(self):
        partida = abrir_partida()
        partida.current_question_index = 0  # em memoria, sem iniciar
        self.assertEqual(partida.segundos_restantes, 30)

    def test_no_instante_zero_e_o_tempo_cheio(self):
        partida = partida_iniciada()
        with aos(0):
            self.assertEqual(partida.segundos_restantes, 30)

    def test_fracao_de_segundo_arredonda_para_cima(self):
        """19,8 s restantes aparecem como 20; 0,5 s ainda aparece como 1."""
        partida = partida_iniciada()
        with aos(10.2):
            self.assertEqual(partida.segundos_restantes, 20)
        with aos(29.5):
            self.assertEqual(partida.segundos_restantes, 1)

    def test_no_limite_e_depois_dele_e_zero(self):
        partida = partida_iniciada()
        for segundos in (30, 45, 3600):
            with self.subTest(segundos=segundos), aos(segundos):
                self.assertEqual(partida.segundos_restantes, 0)


class IniciarTests(TestCase):
    def test_coloca_a_primeira_pergunta_no_ar(self):
        partida = abrir_partida()
        with aos(0):
            partida.iniciar()

        partida.refresh_from_db()
        self.assertEqual(partida.status, GameSession.Status.ACTIVE)
        self.assertEqual(partida.current_question_index, 0)
        self.assertEqual(partida.started_at, T0)
        self.assertEqual(partida.question_started_at, T0)
        self.assertIsNone(partida.revealed_question_index)


class AvancarTests(TestCase):
    def test_vai_para_a_proxima_e_reinicia_cronometro_e_revelacao(self):
        partida = partida_iniciada()
        partida.revelar_resultado()
        with aos(40):
            payload = partida.avancar()

        partida.refresh_from_db()
        self.assertEqual(partida.current_question_index, 1)
        self.assertEqual(partida.question_started_at, instante(40))
        self.assertIsNone(partida.revealed_question_index)
        self.assertEqual(payload['indice'], 1)
        # Pergunta nova com relogio novo: os 20 s dela inteiros.
        self.assertEqual(payload['restante'], 20)

    def test_na_ultima_pergunta_devolve_none_e_nao_mexe_em_nada(self):
        partida = partida_iniciada()
        with aos(40):
            partida.avancar()
        with aos(80):
            partida.avancar()
        self.assertEqual(partida.current_question_index, 2)

        with aos(120):
            self.assertIsNone(partida.avancar())

        partida.refresh_from_db()
        self.assertEqual(partida.current_question_index, 2)
        self.assertEqual(partida.question_started_at, instante(80))

    def test_partida_que_nao_comecou_nao_avanca(self):
        partida = abrir_partida()
        self.assertIsNone(partida.avancar())
        partida.refresh_from_db()
        self.assertIsNone(partida.current_question_index)


class FinalizarTests(TestCase):
    def test_congela_o_ranking_e_encerra(self):
        partida = partida_iniciada()
        # joined_at em instantes diferentes: e o desempate do ranking.
        with aos(1):
            ana = criar_jogador(partida, 'Ana')
        with aos(2):
            bia = criar_jogador(partida, 'Bia')
        with aos(3):
            caio = criar_jogador(partida, 'Caio')
        for jogador, pontos in ((ana, 1000), (bia, 1500), (caio, 1000)):
            type(jogador).objects.filter(pk=jogador.pk).update(score=pontos)

        with aos(100):
            payload = partida.finalizar()

        partida.refresh_from_db()
        self.assertEqual(partida.status, GameSession.Status.FINISHED)
        self.assertEqual(partida.finished_at, instante(100))
        # Ana e Caio empatam em 1000: fica na frente quem chegou primeiro.
        posicoes = {j.nickname: j.final_position for j in partida.participants.all()}
        self.assertEqual(posicoes, {'Bia': 1, 'Ana': 2, 'Caio': 3})
        self.assertEqual(payload['tipo'], 'fim')
        self.assertEqual(payload['perguntas'], 3)
        self.assertEqual(
            payload['ranking'],
            [
                {'posicao': 1, 'apelido': 'Bia', 'pontos': 1500},
                {'posicao': 2, 'apelido': 'Ana', 'pontos': 1000},
                {'posicao': 3, 'apelido': 'Caio', 'pontos': 1000},
            ],
        )

    def test_partida_sem_jogadores_encerra_com_ranking_vazio(self):
        partida = partida_iniciada()
        payload = partida.finalizar()
        self.assertEqual(payload['ranking'], [])
        self.assertEqual(partida.status, GameSession.Status.FINISHED)


class TodosResponderamTests(TestCase):
    def setUp(self):
        self.partida = partida_iniciada()

    def responder(self, jogador):
        Response.objects.create(participant=jogador, question_index=0, selected_index=0)

    def test_antes_de_comecar_e_falso(self):
        partida = abrir_partida(host=criar_host('outro'))
        criar_jogador(partida, 'Ana')
        self.assertFalse(partida.todos_responderam())

    def test_sala_vazia_e_falso(self):
        """Ninguem conectado: quem decide e o host ou o cronometro."""
        criar_jogador(self.partida, 'Ana', conectado=False)
        self.assertFalse(self.partida.todos_responderam())

    def test_falta_alguem_conectado_e_falso(self):
        ana = criar_jogador(self.partida, 'Ana')
        criar_jogador(self.partida, 'Bia')
        self.responder(ana)
        self.assertFalse(self.partida.todos_responderam())

    def test_todos_os_conectados_responderam_e_verdadeiro(self):
        ana = criar_jogador(self.partida, 'Ana')
        bia = criar_jogador(self.partida, 'Bia')
        self.responder(ana)
        self.responder(bia)
        self.assertTrue(self.partida.todos_responderam())

    def test_desconectado_sem_resposta_nao_segura_a_rodada(self):
        ana = criar_jogador(self.partida, 'Ana')
        criar_jogador(self.partida, 'Bia', conectado=False)
        self.responder(ana)
        self.assertTrue(self.partida.todos_responderam())

    def test_quem_respondeu_e_saiu_nao_conta_no_lugar_de_quem_ficou(self):
        """O caso do docstring: A e B respondem, A sai, C ainda escolhe."""
        a = criar_jogador(self.partida, 'A')
        b = criar_jogador(self.partida, 'B')
        criar_jogador(self.partida, 'C')
        self.responder(a)
        self.responder(b)
        a.connected = False
        a.save(update_fields=['connected'])
        self.assertFalse(self.partida.todos_responderam())

    def test_resposta_da_pergunta_anterior_nao_vale_para_a_atual(self):
        ana = criar_jogador(self.partida, 'Ana')
        self.responder(ana)  # pergunta 0
        with aos(40):
            self.partida.avancar()
        self.assertFalse(self.partida.todos_responderam())


class EncerrarAbandonadasTests(TestCase):
    def setUp(self):
        self.host = criar_host()
        self.pins = iter(f'{n:06d}' for n in range(1, 100))

    def sala(self, horas_atras, host=None, status=GameSession.Status.WAITING):
        partida = GameSession.objects.create(
            host=host or self.host, pin=next(self.pins), status=status, quiz_snapshot={}
        )
        # created_at e auto_now_add: so da para envelhecer depois de criada.
        GameSession.objects.filter(pk=partida.pk).update(
            created_at=T0 - timedelta(hours=horas_atras)
        )
        return partida

    def test_fecha_so_a_sala_velha_nunca_iniciada_deste_host(self):
        velha = self.sala(13)
        recente = self.sala(1)
        de_outro_host = self.sala(13, host=criar_host('outro'))
        em_andamento = self.sala(13, status=GameSession.Status.ACTIVE)

        with aos(0):
            fechadas = GameSession.encerrar_abandonadas(self.host)

        self.assertEqual(fechadas, 1)
        for partida in (velha, recente, de_outro_host, em_andamento):
            partida.refresh_from_db()
        self.assertEqual(velha.status, GameSession.Status.FINISHED)
        self.assertEqual(velha.finished_at, T0)
        self.assertEqual(recente.status, GameSession.Status.WAITING)
        self.assertEqual(de_outro_host.status, GameSession.Status.WAITING)
        self.assertEqual(em_andamento.status, GameSession.Status.ACTIVE)

    def test_exatamente_no_limite_ainda_nao_fecha(self):
        """O corte e "mais velha que 12 h" (estritamente)."""
        no_limite = self.sala(12)
        with aos(0):
            self.assertEqual(GameSession.encerrar_abandonadas(self.host), 0)
        no_limite.refresh_from_db()
        self.assertEqual(no_limite.status, GameSession.Status.WAITING)


class RegistrarRespostaTests(TestCase):
    def setUp(self):
        self.partida = partida_iniciada()
        self.ana = criar_jogador(self.partida, 'Ana')

    def assertRecusada(self, resultado, motivo):
        self.assertEqual(resultado, (None, motivo))
        self.assertFalse(Response.objects.filter(participant=self.ana).exists())
        self.assertEqual(pontos_no_banco(self.ana), 0)

    def test_acerto_instantaneo_vale_pontos_cheios(self):
        with aos(0):
            resposta, motivo = self.partida.registrar_resposta(self.ana, 1)

        self.assertIsNone(motivo)
        self.assertEqual(resposta.question_index, 0)
        self.assertEqual(resposta.selected_index, 1)
        self.assertTrue(resposta.is_correct)
        self.assertEqual(resposta.response_time_ms, 0)
        self.assertEqual(resposta.points, 1000)
        self.assertEqual(pontos_no_banco(self.ana), 1000)

    def test_acerto_na_metade_do_tempo_mede_no_servidor(self):
        with aos(15):
            resposta, _ = self.partida.registrar_resposta(self.ana, 1)
        self.assertEqual(resposta.response_time_ms, 15_000)
        self.assertEqual(resposta.points, 750)
        self.assertEqual(pontos_no_banco(self.ana), 750)

    def test_erro_grava_a_resposta_com_zero_pontos(self):
        with aos(2):
            resposta, motivo = self.partida.registrar_resposta(self.ana, 0)
        self.assertIsNone(motivo)
        self.assertFalse(resposta.is_correct)
        self.assertEqual(resposta.points, 0)
        self.assertEqual(Response.objects.filter(participant=self.ana).count(), 1)
        self.assertEqual(pontos_no_banco(self.ana), 0)

    def test_ultimo_meio_segundo_ainda_vale(self):
        with aos(29.5):
            resposta, motivo = self.partida.registrar_resposta(self.ana, 1)
        self.assertIsNone(motivo)
        self.assertEqual(resposta.response_time_ms, 29_500)
        self.assertEqual(resposta.points, 508)  # 1000 * (1 - 29,5/60) = 508,3

    def test_tempo_esgotado_e_recusado(self):
        for segundos in (30, 31, 3600):
            with self.subTest(segundos=segundos), aos(segundos):
                self.assertRecusada(
                    self.partida.registrar_resposta(self.ana, 1), 'tempo_esgotado'
                )

    def test_depois_de_revelado_e_recusado(self):
        """Resultado na tela: responder agora seria copiar a resposta."""
        self.partida.revelar_resultado()
        with aos(1):
            self.assertRecusada(
                self.partida.registrar_resposta(self.ana, 1), 'rodada_encerrada'
            )

    def test_partida_que_nao_comecou_recusa(self):
        partida = abrir_partida(host=criar_host('outro'))
        jogador = criar_jogador(partida, 'Bia')
        self.assertEqual(
            partida.registrar_resposta(jogador, 1), (None, 'partida_parada')
        )

    def test_partida_encerrada_recusa(self):
        self.partida.finalizar()
        with aos(1):
            self.assertRecusada(
                self.partida.registrar_resposta(self.ana, 1), 'partida_parada'
            )

    def test_jogador_de_outra_partida_e_recusado(self):
        outra = partida_iniciada(host=criar_host('outro'))
        intruso = criar_jogador(outra, 'Intruso')
        with aos(1):
            self.assertEqual(
                self.partida.registrar_resposta(intruso, 1), (None, 'outro_jogo')
            )
        self.assertFalse(Response.objects.exists())

    def test_alternativa_invalida_e_recusada(self):
        """O socket aceita qualquer coisa: fora da faixa, bool, texto, fracao."""
        for valor in (-1, 4, 99, True, False, '1', None, 1.0):
            with self.subTest(valor=valor), aos(1):
                self.assertRecusada(
                    self.partida.registrar_resposta(self.ana, valor),
                    'alternativa_invalida',
                )

    def test_placar_soma_no_banco_mesmo_com_instancia_velha(self):
        """A prova do F(): a soma usa o valor do banco, nao o da memoria.

        A mesma instancia de Ana (carregada com 0 pontos) responde duas
        perguntas. Se o codigo fizesse "score = instancia.score + pontos", a
        segunda resposta gravaria 0 + 1000 e apagaria a primeira.
        """
        with aos(0):
            self.partida.registrar_resposta(self.ana, 1)  # pergunta 0: certa
        with aos(40):
            self.partida.avancar()
            self.partida.registrar_resposta(self.ana, 2)  # pergunta 1: certa

        self.assertEqual(pontos_no_banco(self.ana), 2000)
        # A instancia em memoria ficou como estava: a soma nao passou por ela.
        self.assertEqual(self.ana.score, 0)

    def test_cada_jogador_recebe_os_proprios_pontos(self):
        bia = criar_jogador(self.partida, 'Bia')
        with aos(0):
            self.partida.registrar_resposta(self.ana, 1)
        with aos(15):
            self.partida.registrar_resposta(bia, 1)

        self.assertEqual(pontos_no_banco(self.ana), 1000)
        self.assertEqual(pontos_no_banco(bia), 750)


class RespostaDuplicadaTests(TransactionTestCase):
    """Segunda resposta do mesmo jogador na mesma pergunta.

    TransactionTestCase, e nao TestCase, de proposito. A defesa contra resposta
    dupla e a constraint do banco, e o codigo trata o IntegrityError. O TestCase
    roda cada teste dentro de uma transacao, e no PostgreSQL um erro dentro de
    transacao deixa a transacao inteira inutilizavel ate o fim do bloco. O
    consumer chama registrar_resposta em autocommit (sem transacao aberta), e
    e esse cenario que este teste reproduz.
    """

    def setUp(self):
        self.partida = partida_iniciada()
        self.ana = criar_jogador(self.partida, 'Ana')

    def test_trocar_de_resposta_e_recusado(self):
        with aos(1):
            self.partida.registrar_resposta(self.ana, 0)  # errada
        with aos(2):
            resultado = self.partida.registrar_resposta(self.ana, 1)  # certa

        self.assertEqual(resultado, (None, 'ja_respondeu'))
        respostas = Response.objects.filter(participant=self.ana)
        self.assertEqual(respostas.count(), 1)
        self.assertEqual(respostas.get().selected_index, 0)
        self.assertEqual(pontos_no_banco(self.ana), 0)

    def test_acertar_duas_vezes_nao_pontua_em_dobro(self):
        with aos(1):
            self.partida.registrar_resposta(self.ana, 1)
        with aos(2):
            resultado = self.partida.registrar_resposta(self.ana, 1)

        self.assertEqual(resultado, (None, 'ja_respondeu'))
        # So os pontos da primeira: acerto em 1 s de 30 = 983,3 -> 983.
        self.assertEqual(pontos_no_banco(self.ana), 983)
