"""A formula de pontos, isolada.

calcular_pontos e uma funcao pura (nao toca banco nem relogio), entao estes
testes usam SimpleTestCase: nenhum banco e montado e eles rodam em milissegundos.
"""

from django.test import SimpleTestCase

from games.models import PONTOS_BASE, calcular_pontos


class CalcularPontosTests(SimpleTestCase):
    def test_resposta_errada_vale_zero(self):
        self.assertEqual(calcular_pontos(False, 0, 30), 0)
        self.assertEqual(calcular_pontos(False, 15_000, 30), 0)

    def test_velocidade_so_conta_para_quem_acertou(self):
        """Errar rapido continua valendo zero: chutar depressa nao compensa."""
        for tempo_ms in (0, 1, 10_000, 29_999, 30_000, 90_000):
            with self.subTest(tempo_ms=tempo_ms):
                self.assertEqual(calcular_pontos(False, tempo_ms, 30), 0)
                self.assertGreaterEqual(
                    calcular_pontos(True, tempo_ms, 30), PONTOS_BASE // 2
                )

    def test_acerto_instantaneo_vale_pontos_base(self):
        self.assertEqual(calcular_pontos(True, 0, 30), PONTOS_BASE)

    def test_sem_limite_de_tempo_vale_pontos_base(self):
        """Limite 0 ou None: nao ha como medir demora, entao vale o maximo."""
        for limite in (0, None):
            with self.subTest(limite=limite):
                self.assertEqual(calcular_pontos(True, 999_999, limite), PONTOS_BASE)

    def test_sem_limite_de_tempo_errar_continua_zero(self):
        self.assertEqual(calcular_pontos(False, 0, 0), 0)

    def test_acerto_na_metade_do_tempo_vale_tres_quartos(self):
        self.assertEqual(calcular_pontos(True, 15_000, 30), 750)

    def test_acerto_no_limite_vale_metade(self):
        self.assertEqual(calcular_pontos(True, 30_000, 30), PONTOS_BASE // 2)

    def test_alem_do_limite_fica_preso_na_metade(self):
        """O piso e a metade: demora acima do limite nao desconta mais."""
        self.assertEqual(calcular_pontos(True, 90_000, 30), PONTOS_BASE // 2)

    def test_tempo_negativo_fica_preso_no_maximo(self):
        """Tempo negativo (relogio ajustado para tras) nao passa de PONTOS_BASE."""
        self.assertEqual(calcular_pontos(True, -5_000, 30), PONTOS_BASE)

    def test_resultado_e_inteiro_arredondado(self):
        # 1/3 do tempo: 1000 * (1 - 1/6) = 833,33...
        pontos = calcular_pontos(True, 1_000, 3)
        self.assertEqual(pontos, 833)
        self.assertIsInstance(pontos, int)

    def test_meio_ponto_arredonda_para_o_par(self):
        """Documenta o round() do Python: no empate em ,5 ele vai para o PAR.

        E o "arredondamento bancario", e nao o da escola (,5 sempre para cima).
        Na pratica e diferenca de 1 ponto e so em tempos exatos ao milissegundo,
        mas vale saber: 998,5 vira 998 e 997,5 vira 998.
        """
        self.assertEqual(calcular_pontos(True, 1, 1), 1000)  # 999,5
        self.assertEqual(calcular_pontos(True, 3, 1), 998)  # 998,5
        self.assertEqual(calcular_pontos(True, 5, 1), 998)  # 997,5

    def test_pontos_nunca_aumentam_com_a_demora(self):
        """Varre a pergunta inteira de 100 em 100 ms: a curva so desce."""
        anteriores = PONTOS_BASE
        for tempo_ms in range(0, 30_001, 100):
            pontos = calcular_pontos(True, tempo_ms, 30)
            self.assertLessEqual(pontos, anteriores, f'subiu em {tempo_ms} ms')
            anteriores = pontos
        self.assertEqual(anteriores, PONTOS_BASE // 2)
