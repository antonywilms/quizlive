"""Dados de teste montados em codigo, e um relogio que o teste controla.

Funcoes pequenas em vez de fixtures JSON: o teste mostra na propria linha o que
importa para ele (quanto tempo tem a pergunta, qual alternativa e a certa), e
uma mudanca de modelo quebra aqui, num lugar so, em vez de num JSON esquecido.

O relogio: tudo que mede tempo em games/models.py chama timezone.now(). Os
testes trocam essa funcao por uma que devolve um instante fixo (T0 + N
segundos). Assim "responder aos 15 segundos" e exato, nenhum teste dorme e
nenhum resultado depende da velocidade da maquina.
"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from importlib import import_module
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from quizzes.models import AnswerOption, Question, Quiz

from games.models import GameSession, Participant
from games.views import CHAVE_JOGADOR

#: Instante de referencia dos testes. O valor em si nao importa; o que importa
#: e ser fixo, para que os tempos calculados sejam sempre os mesmos.
T0 = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)

#: Perguntas padrao: (time_limit em segundos, indice da alternativa correta).
#: Corretas em posicoes diferentes de proposito, para um teste nao passar por
#: acaso olhando sempre a primeira alternativa.
PERGUNTAS_PADRAO = [(30, 1), (20, 2), (10, 0)]

ALTERNATIVAS_POR_PERGUNTA = 4


def instante(segundos):
    """T0 deslocado de alguns segundos (aceita fracao)."""
    return T0 + timedelta(seconds=segundos)


@contextmanager
def aos(segundos):
    """Executa o bloco como se o relogio marcasse T0 + segundos.

    Troca django.utils.timezone.now, que e o que games/models.py chama (ele faz
    `from django.utils import timezone` e le `timezone.now` na hora da chamada,
    por isso o patch no modulo do Django alcanca o codigo da partida). Vale
    tambem para os auto_now_add criados dentro do bloco.
    """
    with mock.patch('django.utils.timezone.now', return_value=instante(segundos)):
        yield


def criar_host(username='host'):
    # password=None grava senha inutilizavel: o teste nao faz login, e evita
    # rodar o hasher de senha (lento de proposito) a cada teste.
    return get_user_model().objects.create_user(username=username, password=None)


def criar_quiz(host, perguntas=None):
    """Quiz com uma pergunta por item de `perguntas`, cada uma com 4 alternativas."""
    if perguntas is None:
        perguntas = PERGUNTAS_PADRAO
    quiz = Quiz.objects.create(title='Quiz de teste', created_by=host)
    for ordem, (limite, correta) in enumerate(perguntas):
        pergunta = Question.objects.create(
            quiz=quiz, text=f'Pergunta {ordem + 1}', order=ordem, time_limit=limite
        )
        for i in range(ALTERNATIVAS_POR_PERGUNTA):
            AnswerOption.objects.create(
                question=pergunta,
                text=f'Alternativa {ordem + 1}.{i + 1}',
                is_correct=(i == correta),
                order=i,
            )
    return quiz


def abrir_partida(host=None, perguntas=None):
    """Partida em sala de espera, aberta pelo mesmo caminho da view (abrir)."""
    if host is None:
        host = criar_host()
    return GameSession.abrir(criar_quiz(host, perguntas), host)


def partida_iniciada(host=None, perguntas=None):
    """Partida com a primeira pergunta no ar desde T0."""
    partida = abrir_partida(host, perguntas)
    with aos(0):
        partida.iniciar()
    return partida


def criar_jogador(partida, apelido, conectado=True):
    return Participant.objects.create(
        session=partida, nickname=apelido, connected=conectado
    )


def pontos_no_banco(participante):
    """Placar lido do banco, nao da instancia em memoria (que pode estar velha)."""
    return Participant.objects.get(pk=participante.pk).score


# ── Sessoes, para o WebSocket ───────────────────────────────────────────────
# O consumer nao recebe "quem e voce" pelo socket: ele le a sessao do navegador,
# que o AuthMiddlewareStack encontra pelo cookie. Para o teste passar pelo mesmo
# caminho, ele precisa de uma sessao de verdade gravada no banco, e estas duas
# funcoes a criam do mesmo jeito que o site cria.


def sessao_do_host(host):
    """Chave de sessao de um host logado.

    force_login usa o mesmo login() das telas, entao a sessao carrega tudo o
    que o AuthMiddleware confere (id, backend e o hash da senha), sem passar
    pelo hasher de senha.
    """
    cliente = Client()
    cliente.force_login(host)
    return cliente.cookies[settings.SESSION_COOKIE_NAME].value


def sessao_do_jogador(participante_pk):
    """Sessao como a EntrarView deixa: so o id do participante, na mesma chave.

    Recebe o id, e nao o objeto, para o teste poder montar o cookie de um
    participante que nao existe mais.
    """
    sessao = import_module(settings.SESSION_ENGINE).SessionStore()
    sessao[CHAVE_JOGADOR] = participante_pk
    sessao.save()
    return sessao.session_key
