"""Testes do app games.

Pacote, e nao um tests.py unico, porque os proximos passos do plano de testes
(views, consumers) cairiam todos no mesmo arquivo. Um arquivo por assunto:

- fabricas.py        dados de teste e controle do relogio (nao e teste: o
                     runner so descobre arquivos que comecam com "test")
- test_pontuacao.py  a formula calcular_pontos, sem banco
- test_regras.py     ciclo da partida: PIN, cronometro, iniciar, avancar,
                     registrar resposta, finalizar, limpeza de salas
- test_autoridade.py o servidor e o unico que sabe qual alternativa e a certa
"""
