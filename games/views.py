from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import DetailView

from quizzes.models import Quiz

from .models import GameSession


class AbrirPartidaView(LoginRequiredMixin, View):
    """Cria a partida a partir de um quiz e manda o host para a sala.

    So aceita POST: criar partida muda o estado do sistema, entao nao pode ser um
    GET — um link visitado duas vezes, ou pre-carregado pelo navegador, criaria
    partidas fantasma.
    """

    def post(self, request, quiz_pk):
        quiz = get_object_or_404(Quiz, pk=quiz_pk, created_by=request.user)

        # Fecha salas velhas que este host abriu e nunca comecou. Cobre o caso
        # que a regra de "nao duplicar" abaixo nao pega: abrir a sala do quiz A,
        # desistir, e ir abrir a do quiz B — a do A ficaria aberta pra sempre.
        GameSession.encerrar_abandonadas(request.user)

        if not quiz.questions.exists():
            messages.error(
                request,
                f'"{quiz.title}" ainda não tem perguntas. Adicione pelo menos uma '
                'antes de iniciar uma partida.',
            )
            return redirect('quizzes:questions', pk=quiz.pk)

        # Se ja existe uma partida aberta deste quiz, volta para ela em vez de
        # criar outra. Sem isso, cada clique no botao deixaria uma sala orfa
        # ocupando um PIN.
        aberta = GameSession.objects.filter(
            quiz=quiz, host=request.user, status__in=GameSession.ABERTAS
        ).first()
        if aberta:
            messages.info(request, f'Você já tinha uma partida aberta (PIN {aberta.pin}).')
            return redirect('games:sala_host', pin=aberta.pin)

        partida = GameSession.abrir(quiz, request.user)
        return redirect('games:sala_host', pin=partida.pin)


class EncerrarPartidaView(LoginRequiredMixin, View):
    """Fecha a sala de propósito, devolvendo o PIN para circulação."""

    def post(self, request, pin):
        partida = (
            GameSession.objects.filter(
                host=request.user, pin=pin, status__in=GameSession.ABERTAS
            )
            .order_by('-created_at')
            .first()
        )
        if partida is None:
            raise Http404('Partida aberta não encontrada.')

        partida.encerrar()
        messages.success(request, f'Partida {partida.pin} encerrada.')
        return redirect('quizzes:list')


class SalaHostView(LoginRequiredMixin, DetailView):
    """A sala de espera vista pelo host: PIN grande e lista de quem entrou."""

    template_name = 'games/sala_host.html'
    context_object_name = 'partida'
    slug_field = 'pin'
    slug_url_kwarg = 'pin'

    def get_queryset(self):
        # Mesma defesa das outras telas: a partida so e alcancavel pelo host dela.
        return GameSession.objects.filter(host=self.request.user)

    def get_object(self, queryset=None):
        queryset = queryset if queryset is not None else self.get_queryset()
        # O PIN so e unico entre partidas ABERTAS; entre encerradas ele se repete.
        # Por isso filter().first() e nao get(): com get, um host que ja rodou
        # duas partidas com o mesmo PIN receberia MultipleObjectsReturned. O
        # Meta.ordering e -created_at, entao first() traz a mais recente.
        partida = queryset.filter(pin=self.kwargs['pin']).first()
        if partida is None:
            raise Http404('Partida não encontrada.')
        return partida
