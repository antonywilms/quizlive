"""Autoridade do servidor: so ele sabe qual alternativa e a certa.

O payload_pergunta viaja pelo WebSocket ate o navegador de cada jogador, e
qualquer um pode le-lo na aba de rede. Se ele carregasse a resposta, o quiz
estaria resolvido antes de comecar. Estes testes travam isso de tres jeitos:
lista fechada de chaves, varredura do JSON como ele sai na rede, e a prova mais
forte: trocar qual alternativa e a certa nao muda NADA no payload.
"""

import json

from django.test import TestCase

from games.tests.fabricas import aos, criar_host, partida_iniciada

#: Tudo o que a pergunta pode levar. Chave nova aqui tem que ser decidida
#: olhando para este teste, nao entrar por acaso.
CHAVES_DO_PAYLOAD = {
    'tipo',
    'indice',
    'total',
    'texto',
    'imagem',
    'tempo',
    'restante',
    'alternativas',
}


def percorrer_payload(partida, segundos=0):
    """Payload de cada pergunta da partida, avancando ate a ultima."""
    with aos(segundos):
        payloads = [partida.payload_pergunta()]
    while True:
        segundos += 60
        with aos(segundos):
            payload = partida.avancar()
        if payload is None:
            return payloads
        payloads.append(payload)


class PayloadPerguntaTests(TestCase):
    def test_chaves_sao_so_as_previstas(self):
        for payload in percorrer_payload(partida_iniciada()):
            with self.subTest(indice=payload['indice']):
                self.assertEqual(set(payload), CHAVES_DO_PAYLOAD)

    def test_alternativas_sao_so_texto(self):
        """Lista de strings, sem dicionario nem marcador junto do texto."""
        for payload in percorrer_payload(partida_iniciada()):
            numero = payload['indice'] + 1
            with self.subTest(indice=payload['indice']):
                self.assertEqual(
                    payload['alternativas'],
                    [f'Alternativa {numero}.{i}' for i in range(1, 5)],
                )

    def test_json_da_rede_nao_menciona_correcao(self):
        """O que de fato sai no socket: nenhuma palavra de correcao, nenhum booleano."""
        for payload in percorrer_payload(partida_iniciada()):
            texto = json.dumps(payload).lower()
            with self.subTest(indice=payload['indice']):
                for palavra in ('correct', 'corret', 'certa', 'true', 'false'):
                    self.assertNotIn(palavra, texto)

    def test_trocar_a_certa_nao_muda_o_payload(self):
        """Duas partidas iguais, menos qual alternativa e a certa: payloads identicos.

        Se qualquer pedaco do payload dependesse de is_correct, por mais
        indireto que fosse (ordem, contagem, um campo novo), as listas difeririam.
        """
        certas_na_primeira = partida_iniciada(
            host=criar_host('a'), perguntas=[(30, 0), (20, 0), (10, 0)]
        )
        certas_na_ultima = partida_iniciada(
            host=criar_host('b'), perguntas=[(30, 3), (20, 3), (10, 3)]
        )
        self.assertEqual(
            percorrer_payload(certas_na_primeira), percorrer_payload(certas_na_ultima)
        )


class RevelarResultadoTests(TestCase):
    def test_a_certa_so_aparece_no_resultado(self):
        partida = partida_iniciada()  # pergunta 0: certa = 1
        with aos(5):
            antes = partida.payload_pergunta()
        self.assertNotIn('correta', antes)

        resultado = partida.revelar_resultado()

        self.assertEqual(resultado['tipo'], 'resultado')
        self.assertEqual(resultado['correta'], 1)
        partida.refresh_from_db()
        self.assertEqual(partida.revealed_question_index, 0)

    def test_depois_de_revelar_o_payload_da_pergunta_continua_limpo(self):
        """Quem chega atrasado recebe a pergunta; a resposta vem so pelo resultado."""
        partida = partida_iniciada()
        partida.revelar_resultado()
        with aos(5):
            depois = partida.payload_pergunta()
        self.assertEqual(set(depois), CHAVES_DO_PAYLOAD)

    def test_cada_pergunta_revela_a_propria_certa(self):
        partida = partida_iniciada()  # certas: 1, 2, 0
        reveladas = [partida.revelar_resultado()['correta']]
        with aos(60):
            partida.avancar()
        reveladas.append(partida.revelar_resultado()['correta'])
        with aos(120):
            partida.avancar()
        reveladas.append(partida.revelar_resultado()['correta'])
        self.assertEqual(reveladas, [1, 2, 0])
